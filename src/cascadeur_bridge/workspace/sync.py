"""Per-dock sync. The workspace timer owns all Blender calls and socket polling."""
import math
from pathlib import Path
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


class Preview:
    channels = ("location", "rotation_euler", "rotation_quaternion", "rotation_axis_angle", "scale")

    def __init__(self, context, rig):
        scene = context.scene
        settings = scene.cbb_fbx_settings
        if (settings.cbb_export_axis_forward, settings.cbb_export_axis_up,
                settings.cbb_export_primary_bone_axis, settings.cbb_export_secondary_bone_axis
                ) != ("-Z", "Y", "Y", "X") or settings.cbb_export_apply_transform:
            raise ValueError("Live Sync requires the default FBX axes and Apply Transform off.")
        if any(b.constraints for b in rig.pose.bones):
            raise ValueError("Use an unconstrained deform rig for Live Sync.")
        handler = CascadeurHandler()
        if not handler.is_csc_exe_path_valid or not (
                Path(handler.commands_path) / "cascadeur_bridge" / "live_sync.py").is_file():
            raise ValueError("Install Requirements and reload Cascadeur scripts for Live Sync.")
        self.rig = rig
        self.saved = {}
        self.scale = 0.01 / (settings.cbb_export_global_scale * scene.unit_settings.scale_length)
        self.server = ServerSocket(port=settings.cbb_port, timeout=15)
        try:
            self.server.send_message({"bones": list(rig.pose.bones.keys()),
                                      "frame": self.request_frame(context)})
            handler.execute_csc_command("commands.cascadeur_bridge.live_sync")
        except Exception:
            self.server.close()
            raise

    @staticmethod
    def request_frame(context):
        if context.window_manager.cbb_timeline_source == "BLENDER":
            return context.scene.frame_current - context.window_manager.cbb_frame_offset
        return None

    def restore(self):
        for name, (original, applied) in self.saved.items():
            bone = self.rig.pose.bones.get(name)
            if bone:
                for key in self.channels:
                    if tuple(getattr(bone, key)) == applied[key]:
                        setattr(bone, key, original[key])
        self.saved.clear()

    def close(self):
        self.server.close()
        try:
            self.restore()
        except ReferenceError:
            self.saved.clear()

    def poll(self, context):
        self.server.run()
        reply = self.server.receive_message()
        if reply is None:
            return
        if "error" in reply:
            raise ValueError(reply["error"])
        frame = reply["frame"]
        if type(frame) is not int or not 0 <= frame <= 1048574:
            raise ValueError("Invalid Cascadeur frame.")
        requested = self.request_frame(context)
        if requested is None or requested == frame:
            self.restore()
            dest = frame + context.window_manager.cbb_frame_offset
            if not -1048574 <= dest <= 1048574:
                raise ValueError("Frame offset is outside Blender's timeline.")
            if requested is None and context.scene.frame_current != dest:
                context.scene.frame_set(dest)
            matrices = pose_matrices(self.rig, reply["pose"], self.scale)
            for name, matrix in matrices.items():
                bone = self.rig.pose.bones[name]
                original = {k: tuple(getattr(bone, k)) for k in self.channels}
                bone.matrix_basis = matrix
                self.saved[name] = (original, {k: tuple(getattr(bone, k)) for k in self.channels})
            addon_info.transfer_status = f"Live preview · {self.rig.name} · frame {frame}"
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
            addon_info.transfer_status = "Preview stopped"
        wm = getattr(bpy.context, "window_manager", None)
        if wm and hasattr(wm, "cbb_sync_mode"):
            wm.cbb_sync_mode = "MANUAL"

    def before_transfer(self):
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
            self.live.poll(context)
        except Exception as exc:
            self.stop()
            addon_info.transfer_status = str(exc)


def draw(box, context, session):
    wm = context.window_manager
    col = box.column()
    col.enabled = bool(session and context.window.as_pointer() == session.window_pointer)
    col.prop(wm, "cbb_sync_mode")
    if not col.enabled:
        box.label(text="Attach Cascadeur to enable sync.")
    elif wm.cbb_sync_mode == "LIVE":
        col.prop(wm, "cbb_timeline_source")
        col.prop(wm, "cbb_frame_offset")
        col.label(text="Preview only. Pull to keep the take.")
    elif wm.cbb_sync_mode == "AUTO":
        col.label(text="Pull once when leaving Cascadeur.")


@persistent
def before_save(_):
    from . import runtime
    if runtime.SESSION and runtime.SESSION.sync.live:
        runtime.SESSION.sync.stop()


@persistent
def before_frame_change(scene, *_):
    # Restore non-keyed channels before Blender evaluates a different frame.
    from . import runtime
    if runtime.SESSION:
        live = runtime.SESSION.sync.live
        if live and live.saved and scene.as_pointer() == runtime.SESSION.sync.binding[0]:
            live.restore()


def register():
    wm = bpy.types.WindowManager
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
    del wm.cbb_sync_mode, wm.cbb_timeline_source, wm.cbb_frame_offset
