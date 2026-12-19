"""FBX exchange with bounded socket work and deterministic resource cleanup."""
import os
import uuid
from pathlib import Path
import bpy

from .. import addon_info
from .addon_properties import get_csc_export_settings
from ..utils import file_handling
from ..utils.server_socket import ServerSocket
from ..utils.csc_handling import CascadeurHandler
from ..workspace import takes, character_transfer as character

_active = {}


def _operator_exists(operator):
    try:
        operator.get_rna_type()
        return True
    except (RuntimeError, AttributeError):
        return False


def _import_fbx(file_path, p=None, animation=None):
    if p is None:
        p = bpy.context.scene.cbb_fbx_settings
    before = set(bpy.data.objects)
    common = dict(filepath=file_path, global_scale=p.cbb_import_global_scale,
                  use_anim=p.cbb_import_use_anim if animation is None else animation, anim_offset=p.cbb_import_anim_offset,
                  ignore_leaf_bones=p.cbb_import_ignore_leaf_bones if animation is None else False)
    # Preserve the orientation settings supported by the original bridge. Probe
    # registered RNA rather than guessing importer availability from a version.
    if _operator_exists(bpy.ops.import_scene.fbx):
        result = bpy.ops.import_scene.fbx(
            **common, bake_space_transform=p.cbb_import_apply_transform,
            use_manual_orientation=p.cbb_import_manual_orientation,
            axis_forward=p.cbb_import_axis_forward, axis_up=p.cbb_import_axis_up,
            force_connect_children=p.cbb_import_force_connect_children,
            automatic_bone_orientation=p.cbb_import_automatic_bone_orientation,
            primary_bone_axis=p.cbb_import_primary_bone_axis,
            secondary_bone_axis=p.cbb_import_secondary_bone_axis,
            use_prepost_rot=p.cbb_import_use_prepost_rot)
    elif _operator_exists(bpy.ops.wm.fbx_import):
        result = bpy.ops.wm.fbx_import(**common)
    else:
        raise RuntimeError("This Blender installation has no registered FBX importer.")
    if result != {"FINISHED"}:
        raise RuntimeError("Blender did not finish importing the FBX file.")
    return [obj for obj in bpy.data.objects if obj not in before]


def action_curves(action):
    if getattr(action, "is_action_layered", False):
        for layer in action.layers:
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", ()):
                    yield from bag.fcurves
    else:
        yield from getattr(action, "fcurves", ())


def retime_action(action, ratio, offset):
    for curve in action_curves(action):
        for key in curve.keyframe_points:
            key.co.x = (key.co.x - offset) * ratio + offset
            key.handle_left.x = (key.handle_left.x - offset) * ratio + offset
            key.handle_right.x = (key.handle_right.x - offset) * ratio + offset
        for sample in curve.sampled_points:
            sample.co.x = (sample.co.x - offset) * ratio + offset
        curve.update()


def import_fbx(file_path):
    # Blender's FBX importer changes the entire scene's FPS to the file's FPS.
    # Restore the camera scene's rate and convert only newly imported curves,
    # retaining their duration in seconds (including fractional-rate scenes).
    scene = bpy.context.scene
    fps, base = scene.render.fps, scene.render.fps_base
    before_actions = set(bpy.data.actions)
    try:
        objects = _import_fbx(file_path)
        incoming_rate = scene.render.fps / scene.render.fps_base
        ratio = (fps / base) / incoming_rate
        if abs(ratio - 1.0) > 1e-7:
            offset = scene.cbb_fbx_settings.cbb_import_anim_offset
            for action in bpy.data.actions:
                if action not in before_actions:
                    retime_action(action, ratio, offset)
        return objects
    finally:
        scene.render.fps, scene.render.fps_base = fps, base


def export_fbx(file_path, character=False):
    p = bpy.context.scene.cbb_fbx_settings
    result = bpy.ops.export_scene.fbx(
        filepath=file_path, use_selection=True if character else p.cbb_export_use_selection,
        object_types={"ARMATURE", "MESH"} if character else p.cbb_export_object_types, global_scale=p.cbb_export_global_scale,
        axis_forward=p.cbb_export_axis_forward, axis_up=p.cbb_export_axis_up,
        bake_space_transform=p.cbb_export_apply_transform,
        primary_bone_axis=p.cbb_export_primary_bone_axis,
        secondary_bone_axis=p.cbb_export_secondary_bone_axis,
        use_armature_deform_only=p.cbb_export_deform_only,
        add_leaf_bones=False if character else p.cbb_export_leaf_bones, bake_anim=False if character else p.cbb_export_bake_anim,
        bake_anim_use_nla_strips=False if character else p.cbb_export_use_nla_strips,
        bake_anim_use_all_actions=False if character else p.cbb_export_use_all_actions)
    if result != {"FINISHED"}:
        raise RuntimeError("Blender did not finish exporting the FBX file.")


def get_actions_from_armatures(objects):
    return [obj.animation_data.action for obj in objects if obj.type == "ARMATURE"
            and obj.animation_data and obj.animation_data.action]


def delete_objects(objects):
    for obj in list(objects):
        if obj.name in bpy.data.objects:
            data, kind = obj.data, obj.type
            bpy.data.objects.remove(obj, do_unlink=True)
            if data and data.users == 0:
                collection = {"ARMATURE": bpy.data.armatures, "MESH": bpy.data.meshes,
                              "CAMERA": bpy.data.cameras}.get(kind)
                if collection is not None:
                    collection.remove(data)
    objects.clear()


def apply_action(armature, action, action_name="cascadeur_action", slot=None):
    if armature.type != "ARMATURE":
        raise ValueError("Select a Blender armature object to receive the action.")
    data = armature.animation_data_create()
    if data.action and not data.action.library:
        data.action.use_fake_user = True
    action.name = action_name
    action.use_fake_user = True
    data.action = action
    if slot is not None and hasattr(data, "action_slot"):
        data.action_slot = slot


def action_name_from_file(file):
    # New commands append a collision-safe UUID; keep it out of action names.
    stem = Path(file).stem
    prefix, sep, suffix = stem.rpartition("-")
    if sep and len(suffix) == 32 and all(c in "0123456789abcdef" for c in suffix):
        return prefix
    return stem


def cancel_all():
    for operator in list(_active.values()):
        operator.finish(bpy.context)


class OperatorBaseClass(bpy.types.Operator):
    server_socket = None
    _timer = None
    _cancel_requested = False
    _request = None
    _scene = None
    _window = None
    _temporary_objects = None
    _poll_callback = None
    _in_tick = False
    _final_result = None

    @classmethod
    def poll(cls, context):
        from ..workspace.runtime import SESSION
        if SESSION and SESSION.sync.live and SESSION.sync.live.capture:
            cls.poll_message_set("Save or discard the recording first.")
            return False
        if takes.active():
            cls.poll_message_set("Keep or cancel the take comparison first.")
            return False
        return bool(context.window and addon_info.operation_completed)

    def start_operator(self, context):
        if takes.active():
            raise RuntimeError("Keep or cancel the take comparison first.")
        if not addon_info.operation_completed:
            raise RuntimeError("A Cascadeur transfer is already running.")
        handler = CascadeurHandler()
        if not handler.is_csc_exe_path_valid:
            raise RuntimeError("Set a valid Cascadeur executable in add-on preferences.")
        handler.check_connector(context.scene.cbb_fbx_settings.cbb_port)
        from ..workspace.runtime import preferences, SESSION
        if SESSION:
            SESSION.sync.before_transfer()
        self.server_socket = ServerSocket(port=context.scene.cbb_fbx_settings.cbb_port,
                                          timeout=preferences().transfer_timeout)
        self._scene, self._window = context.scene, context.window
        self._temporary_objects = []
        self._cancel_requested = False
        self._final_result = None
        self._request = None
        self._timer = context.window_manager.event_timer_add(0.05, window=context.window)
        # Blender can expose different Python wrappers for one running operator.
        # Keep a session token on the operator instead of keying by id(self).
        self._operation_key = uuid.uuid4().hex
        _active[self._operation_key] = self
        addon_info.operation_completed = False
        addon_info.transfer_status = "Waiting for Cascadeur..."

    def begin(self, context, request, command):
        self._request = request
        self.server_socket.send_message(request)
        self.server_socket.request_peer(
            lambda: CascadeurHandler().execute_csc_command(f"commands.cascadeur_bridge.{command}"))
        context.window_manager.modal_handler_add(self)
        # Keep transport polling independent of mouse/key modal events and
        # the foreign application's keyboard focus.
        self._poll_callback = self.poll_transfer
        bpy.app.timers.register(self._poll_callback, first_interval=0.05)
        return {"RUNNING_MODAL"}

    def finish(self, context):
        if self._poll_callback and not self._in_tick:
            if bpy.app.timers.is_registered(self._poll_callback):
                bpy.app.timers.unregister(self._poll_callback)
        if self._final_result is None:
            self._final_result = {"CANCELLED"}
        if self.server_socket:
            self.server_socket.close()
            self.server_socket = None
        if self._timer:
            try:
                context.window_manager.event_timer_remove(self._timer)
            except (ReferenceError, RuntimeError):
                pass
            self._timer = None
        if self._temporary_objects:
            delete_objects(self._temporary_objects)
        _active.pop(getattr(self, "_operation_key", None), None)
        addon_info.operation_completed = not bool(_active)

    def cancel(self, context):
        self.finish(context)

    def modal(self, context, event):
        if self._final_result is not None:
            return self._final_result
        if self._cancel_requested or event.type == "ESC":
            self.finish(context)
            self.report({"INFO"}, "Cascadeur transfer cancelled.")
            addon_info.transfer_status = "Transfer cancelled"
            return {"CANCELLED"}
        return {"PASS_THROUGH"}

    def poll_transfer(self):
        self._in_tick = True
        try:
            if self._cancel_requested:
                self.finish(bpy.context)
                addon_info.transfer_status = "Transfer cancelled"
                return None
            if self._window.scene != self._scene:
                raise RuntimeError("The Blender scene changed. Transfer cancelled to protect its target.")
            self.server_socket.run()
            response = self.server_socket.receive_message()
            if response is None:
                return 0.05
            if isinstance(response, dict) and "error" in response:
                raise RuntimeError(f"Cascadeur: {response['error']}")
            with bpy.context.temp_override(window=self._window):
                if getattr(self, "auto_return", False):
                    from ..workspace import runtime
                    if (not runtime.SESSION or runtime.is_workspace(self._window.workspace)
                            or bpy.context.window_manager.cbb_sync_mode != "AUTO"
                            or bpy.context.active_object != self.ao or not self.ao.select_get()
                            or self.ao.mode != "OBJECT" or self._window.screen.is_animation_playing):
                        raise RuntimeError("Auto Sync cancelled because the target or workspace changed.")
                self.consume(bpy.context, response)
                if getattr(self, "show_camera_after", False):
                    from ..workspace.runtime import return_to_camera, SESSION
                    if SESSION and SESSION.window_pointer == self._window.as_pointer():
                        SESSION.sync.suppress_return()
                    return_to_camera(bpy.context)
            self._final_result = {"FINISHED"}
            self.finish(bpy.context)
            self.report({"INFO"}, "Cascadeur transfer finished.")
            addon_info.transfer_status = getattr(self, "_message", None) or "Transfer finished"
            return None
        except Exception as exc:
            message = str(exc)
            if self._request and "import_method" in self._request and isinstance(exc, (ConnectionError, TimeoutError)):
                message += " Check Cascadeur before sending again."
            if hasattr(self, "failed"):
                self.failed(message)
            self.finish(bpy.context)
            self.report({"ERROR"}, message)
            addon_info.transfer_status = message
            return None
        finally:
            self._in_tick = False
            for window in bpy.context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()


class CBB_OT_export_blender_fbx(OperatorBaseClass):
    """Send the selected Blender objects/animation to the open Cascadeur scene"""
    bl_idname = "cbb.export_blender_fbx"
    bl_label = "Send to Cascadeur"
    file_path = None

    def execute(self, context):
        try:
            self.start_operator(context)
            self.file_path = file_handling.get_export_path()
            export_fbx(self.file_path)
            return self.begin(context, {
                "file_path": self.file_path,
                "import_method": context.scene.cbb_fbx_settings.cbb_import_methods,
            }, "temp_importer")
        except Exception as exc:
            self.finish(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

    def consume(self, context, response):
        if response != "SUCCESS":
            raise RuntimeError(f"Cascadeur could not import the scene: {response}")
        file_handling.delete_file(self.file_path)


class CBB_OT_import_cascadeur_fbx(OperatorBaseClass):
    """Pull Cascadeur's scene as FBX into Blender"""
    bl_idname = "cbb.import_cascadeur_fbx"
    bl_label = "Pull Cascadeur Scene"
    bl_options = {"UNDO"}
    batch_export: bpy.props.BoolProperty(name="All open scenes", default=False)

    full_scene: bpy.props.BoolProperty(name="Import full scene", default=False, options={"SKIP_SAVE"},
                                       description="Import a separate scene copy with all objects")

    def execute(self, context):
        try:
            self.start_operator(context)
            command = "temp_batch_exporter" if self.batch_export else "temp_exporter"
            settings = get_csc_export_settings()
            if getattr(self, "full_scene", False):
                settings.update(export_method="export_all_objects", selected_interval=False)
            return self.begin(context, settings, command)
        except Exception as exc:
            self.finish(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

    @staticmethod
    def transfer_files(response):
        if not isinstance(response, list) or not response or len(response) > 256:
            raise RuntimeError("Cascadeur returned no FBX files or an invalid response.")
        if not all(isinstance(path, str) for path in response):
            raise RuntimeError("Cascadeur returned invalid file paths.")
        return [file_handling.validate_transfer_file(file) for file in response]

    def consume(self, context, response):
        for file in self.transfer_files(response):
            import_fbx(file)
            file_handling.delete_file(file)


class CBB_OT_import_action_to_selected(OperatorBaseClass):
    """Pull animation onto a matching armature, retaining previous and batch takes"""
    bl_idname = "cbb.import_cascadeur_action"
    bl_label = "Pull Cascadeur Action"
    bl_options = {"UNDO"}
    batch_export: bpy.props.BoolProperty(name="All open scenes", default=False)
    show_camera_after: bpy.props.BoolProperty(name="Return to Blender camera", default=False)
    auto_return: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    ao = None
    transfer_files = staticmethod(CBB_OT_import_cascadeur_fbx.transfer_files)

    @classmethod
    def poll(cls, context):
        return (super().poll(context) and context.active_object is not None
                and context.active_object.type == "ARMATURE")

    def execute(self, context):
        self.ao = context.active_object
        self._selection = list(context.selected_objects)
        return CBB_OT_import_cascadeur_fbx.execute(self, context)

    def consume(self, context, response):
        if self.ao is None or self.ao.name not in context.scene.objects:
            raise RuntimeError("The destination armature was removed.")
        bones = set(self.ao.data.bones.keys())
        mode = self.ao.mode
        if mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            for file in self.transfer_files(response):
                before = set(bpy.data.objects)
                before_actions = set(bpy.data.actions)
                chosen = None
                try:
                    imported = import_fbx(file)
                    matches = [obj for obj in imported if obj.type == "ARMATURE"
                               and bones.issubset(set(obj.data.bones.keys()))
                               and obj.animation_data and obj.animation_data.action]
                    if len(matches) != 1:
                        raise RuntimeError("No unique animated armature matches the selected Blender rig. "
                                           "Send the same rig to Cascadeur first; retargeting is not automatic.")
                    source = matches[0]
                    incoming = source.animation_data.action
                    slot = getattr(source.animation_data, "action_slot", None)
                    label = action_name_from_file(file)
                    created = self.ao.animation_data is None
                    data = self.ao.animation_data_create()
                    old, old_slot = data.action, getattr(data, "action_slot", None)
                    old_fake = old.use_fake_user if old else False
                    try:
                        apply_action(self.ao, incoming, label, slot=slot)
                        takes.add(self.ao, incoming, label)
                        chosen = incoming
                    except Exception:
                        if created:
                            self.ao.animation_data_clear()
                        else:
                            data.action = old
                            if old and hasattr(data, "action_slot"):
                                data.action_slot = old_slot
                            if old and not old.library:
                                old.use_fake_user = old_fake
                        raise
                    file_handling.delete_file(file)
                finally:
                    # Also remove objects from a partially failed importer.
                    temporary = [obj for obj in bpy.data.objects if obj not in before]
                    delete_objects(temporary)
                    for action in list(bpy.data.actions):
                        if action not in before_actions and action != chosen:
                            action.use_fake_user = False
                            if action.users == 0:
                                bpy.data.actions.remove(action)
        finally:
            for obj in context.selected_objects:
                obj.select_set(False)
            for obj in self._selection:
                if obj.name in context.view_layer.objects:
                    obj.select_set(True)
            context.view_layer.objects.active = self.ao
            if mode != "OBJECT":
                bpy.ops.object.mode_set(mode=mode)


def _manual(context):
    if context.window_manager.cbb_sync_mode != "MANUAL":
        raise ValueError("Choose Manual in Animation Sync first.")
    if context.screen and context.screen.is_animation_playing:
        raise ValueError("Pause playback first.")


def _remove_stage(path):
    if path:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError as exc:
            print("BlendCas temporary FBX cleanup:", exc)


class CBB_OT_select_character(bpy.types.Operator):
    """Make the only visible armature active, keeping selected meshes"""
    bl_idname = "cbb.select_character"
    bl_label = "Select Rig"

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and addon_info.operation_completed and not takes.active()

    def execute(self, context):
        rigs = [obj for obj in context.selectable_objects if obj.type == "ARMATURE"]
        if len(rigs) != 1 or context.mode != "OBJECT":
            self.report({"WARNING"}, "Select the desired armature last in Object Mode.")
            return {"CANCELLED"}
        rigs[0].select_set(True)
        context.view_layer.objects.active = rigs[0]
        return {"FINISHED"}


class CharacterOperator(OperatorBaseClass):
    _path = None
    _check = None
    _message = None

    @classmethod
    def poll(cls, context):
        if not super().poll(context):
            return False
        try:
            _manual(context)
        except ValueError as exc:
            cls.poll_message_set(str(exc))
            return False
        return True

    def finish(self, context):
        _remove_stage(self._path)
        self._path = None
        super().finish(context)


class CBB_OT_check_character(CharacterOperator):
    """Check the selected rig and meshes using a temporary FBX without contacting Cascadeur"""
    bl_idname = "cbb.check_character"
    bl_label = "Check Character"

    def execute(self, context):
        path = file_handling.get_export_path()
        try:
            check = character.inspect(context, path)
            previous = character.active(context)
            if (previous and previous.token and previous.original == check.original
                    and previous.exported == check.exported and previous.options == check.options
                    and previous.world == check.world and not check.problem):
                check.token, check.destination = previous.token, previous.destination
            character.last = check
            addon_info.transfer_status = "Ready"
            self.report({"WARNING"} if check.problem else {"INFO"}, check.problem or "Character checked.")
            return {"FINISHED"}
        except Exception as exc:
            character.clear()
            addon_info.transfer_status = str(exc)
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        finally:
            _remove_stage(path)


class CBB_OT_send_character(CharacterOperator):
    """Check and send only the selected rig and bound meshes as a model to the active Cascadeur scene"""
    bl_idname = "cbb.send_character"
    bl_label = "Send Character"
    one_way: bpy.props.BoolProperty(name="Send for Cascadeur Only", default=False,
                                    options={"SKIP_SAVE"}, description="Send without direct return")

    @classmethod
    def description(cls, context, properties):
        if properties.one_way:
            return "Send the model without direct animation return. Use Import Scene for a separate copy"
        return cls.__doc__

    def execute(self, context):
        try:
            self._path = file_handling.get_export_path()
            check = self._check = character.inspect(context, self._path)
            if self.one_way and not check.problem:
                raise ValueError("Rig now supports direct return. Check Character again.")
            if check.problem and not self.one_way:
                character.last = check
                raise ValueError(check.problem + " Direct return unavailable.")
            self.start_operator(context)
            character.clear()
            request = {"file_path": self._path, "import_method": "import_model",
                       "joints": sorted(check.exported), "one_way": self.one_way}
            return self.begin(context, request, "temp_importer")
        except Exception as exc:
            self.finish(context)
            addon_info.transfer_status = str(exc)
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}

    def consume(self, context, response):
        check = self._check
        if not check.current(context):
            raise ValueError("Target changed. Check Cascadeur before sending again.")
        check.validate(context)
        character.last = check
        if self.one_way and response == "SUCCESS":
            check.notice = "Sent for Cascadeur only."
            check.recovery = True
        elif (not self.one_way and isinstance(response, dict) and
              isinstance(response.get("session"), str) and response["session"] and
              response.get("joints") == sorted(check.exported)):
            check.token = response["session"]
            check.destination = str(response.get("scene") or "Verified scene")
            check.notice = "Sent. Ready to pull a take."
        else:
            check.notice = "Unverified transfer. Check Cascadeur before sending again."
            check.recovery = True
        self._message = check.notice


class CBB_OT_pull_take(CharacterOperator):
    """Apply a new take to the original rig only after verifying the sent character"""
    bl_idname = "cbb.pull_take"
    bl_label = "Pull Take"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        if not super().poll(context):
            return False
        check = character.active(context)
        if not check or not check.token:
            cls.poll_message_set("Send Character and select the original rig first.")
            return False
        return True

    def execute(self, context):
        try:
            check = self._check = character.active(context)
            check.validate(context)
            self._binding = takes._binding(check.rig)
            issue = character.unsafe(check.rig, check.exported)
            if issue:
                raise ValueError(issue)
            request = dict(get_csc_export_settings(), session=check.token,
                           joints=sorted(check.exported), export_method="export_all_objects",
                           bake_animation=True, selected_interval=False)
            self.start_operator(context)
            return self.begin(context, request, "temp_exporter")
        except Exception as exc:
            self.finish(context)
            self.failed(str(exc))
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}

    def failed(self, message):
        if self._check:
            self._check.notice = message
            self._check.recovery = True

    def consume(self, context, response):
        check = self._check
        if not isinstance(response, dict):
            raise ValueError("Unverified reply. Update the Cascadeur connector.")
        files = CBB_OT_import_cascadeur_fbx.transfer_files(response.get("files"))
        if len(files) != 1:
            raise ValueError("Expected one scene.")
        self._path = files[0]
        _manual(context)
        if character.active(context) is not check or not character.same_transfer_target(
                (check.token, sorted(check.exported)), (response.get("session"), response.get("joints"))):
            raise ValueError("The scene, rig or joints changed. No take applied.")
        if takes._binding(check.rig) != self._binding:
            raise ValueError("The active action changed. Pull again to confirm the target.")
        character.apply_return(context, check, self._path)
        check.destination = str(response.get("scene") or check.destination)
        self._message = check.notice
        if len(check.rig.cbb_takes) > 1:
            context.window_manager.cbb_show_takes = True


class CBB_OT_cancel_transfer(bpy.types.Operator):
    """Cancel the current bridge transfer without blocking Blender"""
    bl_idname = "cbb.cancel_transfer"
    bl_label = "Cancel Transfer"

    def execute(self, context):
        for operator in _active.values():
            operator._cancel_requested = True
        return {"FINISHED"}
