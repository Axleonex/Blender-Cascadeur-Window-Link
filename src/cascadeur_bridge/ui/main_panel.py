import bpy
import sys
import textwrap
import time
from ..utils.csc_handling import CascadeurHandler
from ..utils.config_handling import DEFAULT_PANEL_NAME, get_panel_name
from .. import addon_info


_setup_cache = None


def _needs_setup(handler, port):
    # UI redraws can run at the animation frame rate. Transfers always do a
    # fresh check, but the sidebar only needs to refresh its prompt periodically.
    global _setup_cache
    now = time.monotonic()
    if _setup_cache is None or now >= _setup_cache[0] or port != _setup_cache[1]:
        try:
            handler.check_connector(port)
            needed = False
        except (OSError, ValueError):
            needed = True
        _setup_cache = (now + 2, port, needed)
    return _setup_cache[2]


class PanelBasics:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = get_panel_name()


def _lines(layout, context, message, icon="NONE"):
    scale = context.preferences.system.ui_scale
    width = max(14, int(context.region.width / (7.5 * scale)) - 6)
    lines = layout.column(align=True)
    for index, line in enumerate(textwrap.wrap(message, width)):
        lines.label(text=line, icon=icon if index == 0 else "NONE")


def _section(layout, wm, key, label):
    box = layout.box()
    expanded = getattr(wm, key)
    box.prop(wm, key, text=label, emboss=False,
             icon="TRIA_DOWN" if expanded else "TRIA_RIGHT")
    return box if expanded else None


def _character(layout, context):
    from ..workspace import character_transfer as character
    wm = context.window_manager
    box = layout.box()
    box.label(text="Character", icon="ARMATURE_DATA")
    check = character.active(context)
    ready = bool(check and check.token)
    if wm.cbb_sync_mode != "MANUAL":
        _lines(box, context, "Choose Manual in Animation Sync for character transfer.")
        return
    if not check and character.last and character.last.token:
        paired = character.last
        if paired.window == context.window and paired.scene == context.scene:
            try:
                _lines(box, context, f"Select {paired.rig.name} to pull its take.", "INFO")
            except ReferenceError:
                _lines(box, context, "The original rig was removed.", "ERROR")
    if ready:
        _lines(box, context, f"{check.destination} → {check.rig.name}")
    else:
        try:
            rig, meshes = character.selected(context)
        except ValueError as exc:
            _lines(box, context, str(exc), "INFO")
            if context.mode == "OBJECT" and sum(
                    o.type == "ARMATURE" for o in context.selectable_objects) == 1 and (
                    not context.active_object or context.active_object.type != "ARMATURE"
                    or not context.active_object.select_get()):
                box.operator("cbb.select_character")
            return
        _lines(box, context, f"{rig.name} · {len(meshes)} mesh" + ("es" if len(meshes) != 1 else ""))
        if check and (check.meshes != tuple(meshes) or check.options != character.settings(context)):
            check = None
        if not check or not check.recovery:
            _lines(box, context, "Use an empty scene in Cascadeur.")
    if check and check.notice:
        _lines(box, context, check.notice, "INFO")
    elif check and check.problem:
        _lines(box, context, check.problem + " No direct return.", "ERROR")
    elif check:
        _lines(box, context, "Ready to send", "CHECKMARK")
    else:
        _lines(box, context, "Send checks this character first.")
    action = box.column()
    action.scale_y = 1.25
    if check and check.recovery:
        action.operator("cbb.import_cascadeur_fbx", text="Import Scene", icon="IMPORT").full_scene = True
    elif ready:
        action.operator("cbb.pull_take", icon="IMPORT")
    elif check and check.problem:
        label = "Send One Way" if context.region.width / context.preferences.system.ui_scale < 240 else "Send for Cascadeur Only"
        action.operator("cbb.send_character", text=label, icon="EXPORT").one_way = True
    else:
        action.operator("cbb.send_character", icon="EXPORT")
    details = _section(box, wm, "cbb_show_details", "Details")
    if details is not None:
        details.operator("cbb.check_character", icon="CHECKMARK")
        if check:
            _lines(details, context, f"{len(check.exported)} of {len(check.original)} joints in FBX")
            omitted = sorted(check.original.keys() - check.exported.keys())
            if omitted:
                _lines(details, context, "Omitted: " + ", ".join(omitted))
            if ready or check.recovery:
                details.operator("cbb.send_character", text="Send Character Again")
            if ready and check.recovery:
                details.operator("cbb.pull_take", text="Retry Pull Take")
        for mesh in (check.meshes if ready else meshes):
            try:
                _lines(details, context, mesh.name, "MESH_DATA")
            except ReferenceError:
                _lines(details, context, "Mesh removed.")


class CBB_PT_parent_panel(PanelBasics, bpy.types.Panel):
    bl_idname = "CBB_PT_parent"
    bl_label = DEFAULT_PANEL_NAME

    def draw(self, context):
        from ..workspace import runtime, sync, takes, character_transfer
        from ..operators import glb_transfer
        from .settings_panel import transfer_options
        handler = CascadeurHandler()
        layout = self.layout
        wm = context.window_manager
        if not handler.is_csc_exe_path_valid:
            _lines(layout, context, "Set the Cascadeur executable in preferences.", "ERROR")
        elif _needs_setup(handler, context.scene.cbb_fbx_settings.cbb_port):
            layout.operator("cbb.install_required_files", icon="IMPORT")
        if not addon_info.operation_completed:
            layout.operator("cbb.cancel_transfer", icon="CANCEL")
        check = character_transfer.active(context)
        if addon_info.transfer_status != "Ready" and not (check and check.notice == addon_info.transfer_status):
            _lines(layout, context, addon_info.transfer_status)
        box = _section(layout, wm, "cbb_show_workspace", "Cascadeur Workspace")
        if box is not None:
            if sys.platform == "win32":
                box.prop(runtime.preferences(), "window_mode", text="")
            box.operator("cbb.open_workspace", text="Open Workspace", icon="WORKSPACE")
            box.operator("cbb.start_cascadeur",
                         text="Show Desktop Editor" if runtime.SESSION else "Start Cascadeur")
            if sys.platform == "win32":
                if runtime.SESSION:
                    box.operator("cbb.detach_workspace", text="Detach", icon="WINDOW")
                else:
                    box.operator("cbb.attach_workspace", text="Attach Window", icon="LINKED")
                if runtime.SESSION and runtime.is_workspace(context.workspace):
                    _lines(box, context, runtime.LAST_STATUS)
            box.operator("cbb.return_camera", text="Blender Camera", icon="CAMERA_DATA")
        _character(layout, context)
        if sys.platform == "win32":
            box = _section(layout, wm, "cbb_show_sync", "Animation Sync")
            if box is not None:
                sync.draw(box, context, runtime.SESSION)
        box = _section(layout, wm, "cbb_show_takes", "Compare Takes")
        if box is not None or takes.active():
            takes.draw(box if box is not None else layout, context)
        box = _section(layout, wm, "cbb_show_options", "Transfer Options")
        if box is not None:
            transfer_options(box, context)
            glb_transfer.draw(box, context)
