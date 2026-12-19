"""Per-dock sync. The workspace timer owns all Blender calls and socket polling."""
import math
import time

import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Vector

from .. import addon_info
from ..utils.csc_handling import CascadeurHandler
from ..utils.server_socket import ServerSocket


def target(context):
    rig = context.active_object
    if not rig or rig.type != "ARMATURE" or not rig.select_get() or rig.mode != "OBJECT":
        raise ValueError("Select the receiving armature in Object Mode.")
    if context.screen.is_animation_playing or context.screen.is_temporary:
        raise ValueError("Stop playback and close temporary editors first.")
    if not getattr(rig, "is_editable", rig.library is None or rig.override_library is not None):
        raise ValueError("Select an editable rig.")
    return rig


def pose_matrices(rig, pose, scale):
    """Convert Cascadeur Y-up, centimetre joint frames to Blender pose channels."""
    if not isinstance(pose, dict) or pose.keys() != set(rig.pose.bones.keys()):
        raise ValueError("Live pose does not match the selected rig.")
    world_to_rig = rig.matrix_world.inverted() @ Matrix.Rotation(math.pi / 2, 4, "X")
    matrices = {}
    for name, (position, rotation) in pose.items():
        rot = Matrix(rotation)
        pos = Vector(position)
        if (len(pos) != 3 or len(rot) != 3 or len(rot[0]) != 3
                or not all(math.isfinite(x) for row in rot for x in row)
                or not all(math.isfinite(x) for x in pos)
                or not rot.is_orthogonal or abs(rot.determinant() - 1) > 0.001):
            raise ValueError("Invalid joint transform for " + name)
        mat = rot.to_4x4()
        mat.translation = pos * scale
        matrices[name] = (world_to_rig @ mat).normalized()
    # Compute the entire pose before writing anything. Parent evaluation order
    # must not affect children, including rigs with non-default inheritance.
    result = {}
    for bone in rig.data.bones:
        parent = bone.parent
        kwargs = (dict(parent_matrix=matrices[parent.name],
                       parent_matrix_local=parent.matrix_local) if parent else {})
        result[bone.name] = bone.convert_local_to_pose(
            matrices[bone.name], bone.matrix_local, invert=True, **kwargs)
    return result


def check_rig_space(rig):
    """A captured pose action assumes a fixed world-to-armature transform."""
    from ..operators.fbx_transfer import action_curves
    obj = rig
    while obj:
        data = obj.animation_data
        if obj.constraints or obj.parent_type != "OBJECT" or (data and (
                data.use_tweak_mode or data.drivers or any(not t.mute for t in data.nla_tracks))):
            raise ValueError("Use a static rig and parents without constraints, drivers or active NLA.")
        if data and data.action:
            for curve in action_curves(data.action):
                if curve.data_path.startswith("pose.") or curve.mute:
                    continue
                # FBX often emits constant keys on the armature object.
                values = [sample.co.y for sample in curve.sampled_points]
                for key in curve.keyframe_points:
                    values.extend((key.co.y, key.handle_left.y, key.handle_right.y))
                if curve.modifiers or (values and max(values) - min(values) > 1e-6):
                    raise ValueError("Live Sync requires fixed armature and parent transforms.")
        obj = obj.parent


class Preview:
    channels_to_restore = ("location", "rotation_euler", "rotation_quaternion", "rotation_axis_angle", "scale")

    def __init__(self, context, rig, check_only=False):
        scene = context.scene
        settings = scene.cbb_fbx_settings
        if (settings.cbb_export_axis_forward, settings.cbb_export_axis_up,
                settings.cbb_export_primary_bone_axis, settings.cbb_export_secondary_bone_axis
                ) != ("-Z", "Y", "Y", "X") or settings.cbb_export_apply_transform:
            raise ValueError("Live Sync requires the default FBX axes and Apply Transform off.")
        if any(b.constraints for b in rig.pose.bones):
            raise ValueError("Use an unconstrained deform rig for Live Sync.")
        check_rig_space(rig)
        handler = CascadeurHandler()
        if not handler.is_csc_exe_path_valid:
            raise ValueError("Set the Cascadeur executable in add-on preferences.")
        handler.check_connector(settings.cbb_port)
        self.rig = rig
        self.scene = scene
        self.saved = {}
        self.scale = 0.01 / (settings.cbb_export_global_scale * scene.unit_settings.scale_length)
        from . import scene_sync
        self.channels = scene_sync.Preview(context)
        self.session = self.last_reply = self.frame = self.fps = self.length = None
        self.retries = 0
        self.confirmations = 0
        self.retry_at = None
        self.capture = None
        self.paused = False
        self.play = None
        self.leader = context.window_manager.cbb_timeline_source
        self.check_only = check_only
        self.pending = None
        self.port = settings.cbb_port
        self.start_frame = None
        self.connect(context, handler)

    def connect(self, context, handler):
        self.server = ServerSocket(port=self.port, timeout=15)
        try:
            self.pending = None if self.check_only or self.session else self.request_frame(context)
            self.server.send_message({"bones": list(self.rig.pose.bones.keys()),
                                      "frame": self.pending, "resume": self.session,
                                      "channels": self.channels.request})
            self.server.request_peer(
                lambda: handler.execute_csc_command("commands.cascadeur_bridge.live_sync"))
            self.retry_at = None
        except Exception:
            self.server.close()
            raise

    @staticmethod
    def request_frame(context):
        if context.window_manager.cbb_timeline_source == "BLENDER":
            return context.scene.frame_current - context.window_manager.cbb_frame_offset
        return None

    def check_timing(self, context):
        render = context.scene.render
        if not (self.fps and self.length and self.session):
            raise ValueError("Cannot confirm FPS. Update the connector and restart Cascadeur.")
        if not math.isclose(self.fps, render.fps / render.fps_base, abs_tol=0.0001):
            raise ValueError(f"Match Blender to the Cascadeur rate of {self.fps:g} fps.")
        if self.capture and context.window_manager.cbb_frame_offset != self.capture.offset:
            raise ValueError("Frame offset changed. Recording cancelled.")

    def begin(self, context, bake):
        from .recording import Capture
        self.check_timing(context)
        wm = context.window_manager
        start, end = (wm.cbb_bake_start, wm.cbb_bake_end) if bake else (None, None)
        if bake and end >= self.length:
            raise ValueError(f"Choose source frames 0 to {self.length - 1}.")
        check_rig_space(self.rig)
        self.capture = Capture(self.rig, wm.cbb_frame_offset, start, end)
        self.paused = False
        if bake:
            self.play = None
            self.start_frame = context.scene.frame_current
            # Drain the in-flight preview packet before accepting the first bake sample.
            self.pending = None

    @property
    def baking(self):
        return self.capture is not None and self.capture.start is not None

    def restore(self):
        for name, (original, applied) in self.saved.items():
            bone = self.rig.pose.bones.get(name)
            if bone:
                for key in self.channels_to_restore:
                    if tuple(getattr(bone, key)) == applied[key]:
                        setattr(bone, key, original[key])
        self.saved.clear()

    def close(self):
        self.server.close()
        try:
            self.restore()
        except ReferenceError:
            self.saved.clear()
        self.channels.close()

    def freeze(self):
        self.paused = True
        self.play = None
        self.close()
        addon_info.transfer_status = "Recording stopped. Save Take or Discard."

    def poll(self, context):
        try:
            if self.retry_at is not None:
                if time.monotonic() < self.retry_at:
                    return
                self.connect(context, CascadeurHandler())
            return self._sample(context)
        except (ConnectionError, TimeoutError, OSError):
            self.server.close()
            # A recording or an unconfirmed session must never resume automatically.
            if not self.session or self.capture or self.retries >= 3:
                raise
            self.restore()
            self.channels.close()
            self.confirmations = 0
            self.play = None
            self.retries += 1
            self.retry_at = time.monotonic() + self.retries
            addon_info.transfer_status = f"Reconnecting preview ({self.retries}/3)"

    def _sample(self, context):
        self.server.run()
        reply = self.server.receive_message()
        if reply is None:
            return
        if "error" in reply:
            raise ValueError(reply["error"])
        if self.session and self.session != reply.get("session"):
            raise ValueError("Cascadeur scene changed. Confirm the target and restart Live Sync.")
        self.session = reply.get("session")
        self.fps = reply.get("fps")
        self.length = reply.get("length")
        wm = context.window_manager
        self.last_reply = time.monotonic()
        self.confirmations += 1
        if self.confirmations >= 3:
            self.retries = 0
        if self.capture:
            self.check_timing(context)
        if self.baking:
            if self.pending is not None:
                samples = reply.get("samples", [])
                first, last = self.pending
                if [sample["frame"] for sample in samples] != list(range(first, last + 1)):
                    raise ValueError("Missing or out-of-order frames. No take saved.")
                for sample in samples:
                    matrices = pose_matrices(self.rig, sample["pose"], self.scale)
                    self.capture.add(sample["frame"], matrices)
                    self.frame = sample["frame"]
            first = self.capture.next_frame
            if first is None:
                return "COMMIT"
            self.pending = [first, min(first + 3, self.capture.end)]
            addon_info.transfer_status = f"Baking frames {first} to {self.pending[1]}"
            self.server.deadline = time.monotonic() + 15
            self.server.send_message(self.pending)
            self.server.run()
            return
        frame = reply["frame"]
        if type(frame) is not int or not 0 <= frame <= 1048574:
            raise ValueError("Invalid Cascadeur frame.")
        dest = frame + wm.cbb_frame_offset
        if not -1048574 <= dest <= 1048574:
            raise ValueError("Frame offset is outside Blender's timeline.")
        matrices = pose_matrices(self.rig, reply["pose"], self.scale)
        self.frame = frame
        requested = self.request_frame(context)
        if self.check_only:
            if requested is not None and self.length and not 0 <= requested < self.length:
                raise ValueError("Adjust frame offset or move inside the Cascadeur range.")
            return "CHECKED"
        if self.leader != wm.cbb_timeline_source:
            self.play = None
            self.leader = wm.cbb_timeline_source
        if (self.play and self.pending == frame) or requested is None or requested == frame:
            self.restore()
            if (self.play or requested is None) and context.scene.frame_current != dest:
                context.scene.frame_set(dest)
            for name, matrix in matrices.items():
                bone = self.rig.pose.bones[name]
                original = {k: tuple(getattr(bone, k)) for k in self.channels_to_restore}
                bone.matrix_basis = matrix
                self.saved[name] = (original, {k: tuple(getattr(bone, k)) for k in self.channels_to_restore})
            self.channels.apply(context, reply.get("channels"))
            if self.capture and not self.paused:
                self.capture.add(frame, matrices)
            addon_info.transfer_status = f"Live preview · {self.rig.name} · frame {frame}"
        if self.play:
            self.check_timing(context)
            started, first = self.play
            last = min(self.length - 1, context.scene.frame_end - wm.cbb_frame_offset)
            requested = min(last, first + int((time.monotonic() - started) * self.fps))
            if frame >= last:
                self.play = None
        self.pending = requested
        self.server.deadline = time.monotonic() + 15
        self.server.send_message(requested)
        self.server.run()


class WorkspaceSync:
    def __init__(self):
        self.armed = None
        self.inside = False
        self.suppressed = False
        self.live = None
        self.binding = None

    def stop(self):
        self.armed = self.binding = None
        self.suppressed = False
        if self.live:
            live, self.live = self.live, None
            live.close()
            if live.start_frame is not None:
                live.scene.frame_set(live.start_frame)
            addon_info.transfer_status = "Recording discarded" if live.capture else "Preview stopped"
        wm = getattr(bpy.context, "window_manager", None)
        if wm and hasattr(wm, "cbb_sync_mode"):
            wm.cbb_sync_mode = "MANUAL"

    def finish_capture(self, context):
        capture = self.live.capture
        check_rig_space(self.live.rig)
        self.live.close()
        action = capture.commit(context)
        self.live.capture = None
        self.stop()
        context.scene.frame_set(context.scene.frame_current)
        addon_info.transfer_status = f"Saved {action.name} · {capture.count} samples"

    def control(self, context, command):
        from . import takes
        wm = context.window_manager
        if command == "DISCARD":
            self.stop()
            addon_info.transfer_status = "Recording discarded"
            return
        rig = target(context)
        if takes.active() or not addon_info.operation_completed:
            raise ValueError("Finish the current comparison or transfer first.")
        if command == "CHECK":
            if self.live or wm.cbb_sync_mode != "MANUAL":
                raise ValueError("Choose Manual before checking the rig.")
            self.binding = (context.scene.as_pointer(), rig.as_pointer())
            self.live = Preview(context, rig, check_only=True)
            addon_info.transfer_status = "Checking Cascadeur joints…"
            return
        live = self.live
        if not live or live.rig != rig or not live.last_reply or live.retry_at or live.check_only:
            raise ValueError("Connect Live Sync to this rig first.")
        if live.baking:
            raise ValueError("Wait for the bake or discard it.")
        if command == "STOP":
            if live.capture:
                live.freeze()
            return
        if command == "SAVE":
            if not live.capture or not live.capture.count or not live.paused:
                raise ValueError("Stop a recorded pass before saving it.")
            live.check_timing(context)
            self.finish_capture(context)
            return
        if command in {"RECORD", "BAKE"}:
            if live.capture:
                raise ValueError("Save or discard the current recording.")
            live.begin(context, command == "BAKE")
            return
        live.play = None
        if command == "PAUSE":
            return
        if wm.cbb_timeline_source != "BLENDER":
            raise ValueError("Choose Blender leads to control playback here.")
        live.check_timing(context)
        frame = live.request_frame(context)
        if command == "PLAY":
            if not 0 <= frame < live.length:
                raise ValueError("Move inside the Cascadeur frame range.")
            live.play = (time.monotonic(), frame)
        else:
            frame = max(0, min(live.length - 1, frame + (1 if command == "NEXT" else -1)))
            context.scene.frame_set(frame + wm.cbb_frame_offset)

    def before_transfer(self):
        if self.live and self.live.capture:
            raise ValueError("Save or discard the recording before transferring.")
        if self.live:
            self.stop()

    def suppress_return(self):
        self.suppressed = True

    def tick(self, context, inside):
        mode = context.window_manager.cbb_sync_mode
        leaving = self.inside and not inside
        self.inside = inside
        if not inside:
            skip, self.suppressed = self.suppressed, False
        else:
            skip = False
        try:
            from . import takes
            if mode != "MANUAL" and takes.active():
                takes.cancel()
            if self.live and self.live.check_only and mode == "MANUAL":
                if self.live.rig != target(context) or self.binding[0] != context.scene.as_pointer():
                    raise ValueError("Check cancelled. Target changed.")
                if self.live.poll(context) == "CHECKED":
                    self.stop()
                    addon_info.transfer_status = "Rig matches Cascadeur joints"
                return
            if self.live and self.live.check_only:
                self.stop()
                return
            if self.live and self.live.paused:
                return
            if self.live and self.live.capture and mode != "LIVE":
                self.stop()
                return
            if self.live and mode != "LIVE":
                live, self.live = self.live, None
                live.close()
                self.binding = None
                addon_info.transfer_status = "Preview stopped"
            if mode != "AUTO":
                self.armed = None
            if mode == "MANUAL":
                return
            if mode == "AUTO" and not inside and not leaving:
                return
            if leaving and mode == "AUTO" and skip:
                self.armed = None
                return
            rig = target(context)
            binding = (context.scene.as_pointer(), rig.as_pointer())
            if mode == "AUTO":
                if inside:
                    if self.armed is None:
                        self.armed = binding
                    if binding != self.armed:
                        raise ValueError("Receiving rig changed. Re-enable Auto Sync.")
                    return
                armed, self.armed = self.armed, None
                if binding != armed:
                    raise ValueError("Auto Sync skipped. The scene or rig changed.")
                if not addon_info.operation_completed:
                    raise ValueError("Auto Sync skipped. A transfer is already running.")
                bpy.ops.cbb.import_cascadeur_action(
                    "EXEC_DEFAULT", batch_export=False, show_camera_after=False, auto_return=True)
                return
            if not addon_info.operation_completed:
                raise ValueError("Wait for the current transfer before starting Live Sync.")
            if self.live is None:
                self.binding = binding
                self.live = Preview(context, rig)
                addon_info.transfer_status = "Connecting to Cascadeur…"
            if self.binding != binding:
                raise ValueError("Live Sync stopped. The scene or rig changed.")
            if self.live.poll(context) == "COMMIT":
                self.finish_capture(context)
        except Exception as exc:
            self.stop()
            addon_info.transfer_status = str(exc)


class CBB_OT_live_control(bpy.types.Operator):
    """Control preview, check the selected rig or store a new take"""
    bl_idname = "cbb.live_control"
    bl_label = "Cascadeur Live Controls"
    bl_options = {"INTERNAL"}
    command: bpy.props.EnumProperty(options={"SKIP_SAVE"}, items=[
        ("CHECK", "Check Rig", "Check live joint compatibility without changing the pose"),
        ("BAKE", "Bake Range", "Sample every source frame into a new take"),
        ("RECORD", "Record", "Collect confirmed poses without changing the current action"),
        ("STOP", "Stop", "Stop collecting samples and review any gaps"),
        ("SAVE", "Save Take", "Create an action from the recorded samples"),
        ("DISCARD", "Discard", "Cancel the recording or bake and restore the pose"),
        ("PLAY", "Play", "Advance the Blender playhead and request matching Cascadeur poses"),
        ("PAUSE", "Pause", "Stop linked playback at the current frame"),
        ("PREV", "Previous", "Move back one frame"),
        ("NEXT", "Next", "Advance one frame")])

    @classmethod
    def poll(cls, context):
        from . import runtime
        if not runtime.SESSION or context.window.as_pointer() != runtime.SESSION.window_pointer:
            cls.poll_message_set("Attach Cascadeur in this window first.")
            return False
        return True

    def execute(self, context):
        from . import runtime
        try:
            runtime.SESSION.sync.control(context, self.command)
        except Exception as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def _control(layout, command, label, icon="NONE"):
    layout.operator("cbb.live_control", text=label, icon=icon).command = command


def controls(layout, context, live, menu=False):
    wm = context.window_manager
    if wm.cbb_sync_mode == "MANUAL" and not live:
        _control(layout, "CHECK", "Check Live Rig")
    if not live or live.check_only or not live.last_reply or live.retry_at:
        return
    try:
        live.check_timing(context)
    except ValueError as exc:
        layout.label(text=str(exc), icon="INFO")
        if live.capture:
            _control(layout, "DISCARD", "Discard")
        return
    if not live.paused and not live.baking and wm.cbb_timeline_source == "BLENDER":
        row = layout if menu else layout.row(align=True)
        _control(row, "PREV", "Previous" if menu else "", "TRIA_LEFT")
        if live.play:
            _control(row, "PAUSE", "Pause", "PAUSE")
        else:
            _control(row, "PLAY", "Play", "PLAY")
        _control(row, "NEXT", "Next" if menu else "", "TRIA_RIGHT")
    if live.capture:
        cap = live.capture
        layout.label(text=f"{cap.count} samples · {cap.gaps} gaps")
        row = layout if menu else layout.row(align=True)
        if not live.baking:
            layout.label(text=f"{cap.repeats} repeated samples")
            if live.paused:
                _control(row, "SAVE", "Save Take")
            else:
                _control(row, "STOP", "Stop", "PAUSE")
        _control(row, "DISCARD", "Discard")
    else:
        row = layout if menu else layout.row(align=True)
        _control(row, "RECORD", "Record", "REC")
        _control(row, "BAKE", "Bake Range")
        if not menu:
            layout.label(text="Cascadeur frames (inclusive)")
            row = layout.row(align=True)
            row.prop(wm, "cbb_bake_start")
            row.prop(wm, "cbb_bake_end")


class CBB_MT_live_tools(bpy.types.Menu):
    bl_label = "BlendCas"
    bl_idname = "CBB_MT_live_tools"

    def draw(self, context):
        from . import runtime, takes
        from ..operators import glb_transfer
        layout = self.layout
        layout.operator("cbb.select_character")
        layout.operator("cbb.check_character")
        from . import character_transfer
        check = character_transfer.active(context)
        if check and check.problem:
            layout.operator("cbb.send_character", text="Send for Cascadeur Only").one_way = True
        else:
            layout.operator("cbb.send_character")
        layout.operator("cbb.pull_take")
        layout.separator()
        modes = layout.column()
        modes.enabled = bool(runtime.SESSION and not (
            runtime.SESSION.sync.live and runtime.SESSION.sync.live.capture))
        modes.prop(context.window_manager, "cbb_sync_mode", expand=True)
        controls(layout, context, runtime.SESSION.sync.live if runtime.SESSION else None, True)
        layout.separator()
        takes.menu(layout, context)
        layout.separator()
        glb_transfer.menu(layout, context)


def draw(box, context, session):
    from . import scene_sync
    wm = context.window_manager
    col = box.column()
    col.enabled = bool(session and context.window.as_pointer() == session.window_pointer)
    live = session.sync.live if col.enabled else None
    if live and live.paused:
        col.label(text="Stopped · unsaved recording")
    elif live and live.retry_at:
        col.label(text=f"Reconnecting ({live.retries}/3)")
    elif live and live.last_reply:
        age = time.monotonic() - live.last_reply
        col.label(text=f"{'Stalled' if age > 3 else 'Live'} · {live.frame} · {age:.1f}s ago")
        col.label(text=live.rig.name, icon="ARMATURE_DATA")
    elif col.enabled:
        col.label(text="Connecting…" if live else "Window attached · idle")
    else:
        box.label(text="Attach Cascadeur to enable sync.")
    row = col.row()
    row.enabled = not (live and live.capture)
    row.prop(wm, "cbb_sync_mode")
    if wm.cbb_sync_mode == "LIVE":
        settings = col.column()
        settings.enabled = not (live and live.capture)
        settings.prop(wm, "cbb_timeline_source")
        settings.prop(wm, "cbb_frame_offset")
        if wm.cbb_timeline_source == "CASCADEUR":
            col.label(text="Play or scrub in Cascadeur.")
    elif wm.cbb_sync_mode == "AUTO":
        col.label(text="Pull once when leaving Cascadeur.")
    controls(col, context, live)
    scene_sync.draw(box, context)


@persistent
def before_save(_):
    from . import runtime
    if runtime.SESSION and runtime.SESSION.sync.live:
        live = runtime.SESSION.sync.live
        if live.capture and not live.baking:
            live.freeze()
        else:
            runtime.SESSION.sync.stop()


@persistent
def before_frame_change(scene, *_):
    # Restore non-keyed channels before Blender evaluates a different frame.
    from . import runtime
    if runtime.SESSION:
        live = runtime.SESSION.sync.live
        if live and live.saved and scene.as_pointer() == runtime.SESSION.sync.binding[0]:
            live.restore()


class CBB_PT_object_character(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "TOOLS"
    bl_category = "Object"
    bl_label = "BlendCas"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.space_data.show_toolshelf_tabs

    def draw(self, context):
        self.layout.operator("cbb.send_character", icon="EXPORT")
        self.layout.operator("cbb.pull_take", icon="IMPORT")


_sections = ("workspace", "details", "sync", "takes", "options")


def register():
    from . import takes, scene_sync
    from ..operators import glb_transfer
    takes.register()
    scene_sync.register()
    glb_transfer.register()
    bpy.utils.register_class(CBB_OT_live_control)
    bpy.utils.register_class(CBB_MT_live_tools)
    wm = bpy.types.WindowManager
    if hasattr(bpy.types.SpaceView3D, "show_toolshelf_tabs"):
        bpy.utils.register_class(CBB_PT_object_character)
    for key in _sections:
        setattr(wm, "cbb_show_" + key, bpy.props.BoolProperty(
            name=key.title(), description="Show or hide these controls",
            default=key == "workspace", options={"SKIP_SAVE"}))
    wm.cbb_bake_start = bpy.props.IntProperty(name="Start", default=0, min=0, max=1048574, options={"SKIP_SAVE"})
    wm.cbb_bake_end = bpy.props.IntProperty(name="End", default=30, min=0, max=1048574, options={"SKIP_SAVE"})
    wm.cbb_sync_mode = bpy.props.EnumProperty(
        name="Sync", options={"SKIP_SAVE"}, default="MANUAL", items=[
            ("MANUAL", "Manual", "Click Send or Pull to transfer animation"),
            ("AUTO", "Auto Sync", "Pull the action once on leaving the docked workspace"),
            ("LIVE", "Live Sync (Preview)", "Preview Cascadeur poses without writing keyframes")])
    wm.cbb_timeline_source = bpy.props.EnumProperty(
        name="Timeline", options={"SKIP_SAVE"}, default="CASCADEUR", items=[
            ("CASCADEUR", "Cascadeur leads", "Follow the Cascadeur playhead"),
            ("BLENDER", "Blender leads", "Scrub in Blender to request a Cascadeur frame")])
    wm.cbb_frame_offset = bpy.props.IntProperty(
        name="Frame offset", default=0, options={"SKIP_SAVE"}, min=-10000, max=10000,
        description="Blender frame corresponding to Cascadeur frame zero. Use matching FPS")
    bpy.app.handlers.save_pre.append(before_save)
    bpy.app.handlers.frame_change_pre.append(before_frame_change)


def unregister():
    if before_save in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(before_save)
    if before_frame_change in bpy.app.handlers.frame_change_pre:
        bpy.app.handlers.frame_change_pre.remove(before_frame_change)
    wm = bpy.types.WindowManager
    from . import takes, scene_sync
    from ..operators import glb_transfer
    bpy.utils.unregister_class(CBB_MT_live_tools)
    bpy.utils.unregister_class(CBB_OT_live_control)
    glb_transfer.unregister()
    scene_sync.unregister()
    takes.unregister()
    if hasattr(bpy.types.SpaceView3D, "show_toolshelf_tabs"):
        bpy.utils.unregister_class(CBB_PT_object_character)
    for key in _sections:
        delattr(wm, "cbb_show_" + key)
    del wm.cbb_bake_start, wm.cbb_bake_end
    del wm.cbb_sync_mode, wm.cbb_timeline_source, wm.cbb_frame_offset
