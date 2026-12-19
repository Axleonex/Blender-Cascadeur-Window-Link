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


class CBB_PT_parent_panel(PanelBasics, bpy.types.Panel):
    bl_idname = "CBB_PT_parent"
    bl_label = DEFAULT_PANEL_NAME

    def draw_header(self, context):
        self.layout.label(text="", icon="MODIFIER_DATA")

    def draw(self, context):
        _ch = CascadeurHandler()
        addon_props = context.scene.cbb_fbx_settings
        layout = self.layout
        col = layout.column(align=False)
        from ..workspace import runtime
        box = layout.box()
        box.label(text="Cascadeur Workspace", icon="WORKSPACE")
        if sys.platform == "win32":
            box.prop(runtime.preferences(), "window_mode", expand=True)
        if _ch.is_csc_exe_path_valid and _needs_setup(_ch, addon_props.cbb_port):
            box.operator("cbb.install_required_files", icon="IMPORT")
        box.operator("cbb.open_workspace", text="Open Cascadeur Workspace", icon="WORKSPACE")
        row = box.row(align=True)
        row.enabled = sys.platform == "win32"
        if runtime.SESSION:
            row.operator("cbb.detach_workspace", text="Detach", icon="WINDOW")
        else:
            row.operator("cbb.attach_workspace", text="Attach Window", icon="LINKED")
        box.operator("cbb.return_camera", text="Back to Blender Camera", icon="CAMERA_DATA")
        if sys.platform == "win32":
            from ..workspace import sync
            sync.draw(box, context, runtime.SESSION)
        if sys.platform != "win32":
            box.label(text="Live window docking requires Windows.", icon="INFO")
        elif runtime.is_workspace(context.workspace):
            for line in textwrap.wrap(runtime.LAST_STATUS, width=38):
                box.label(text=line)
        from ..workspace import takes
        from ..operators import glb_transfer
        takes.draw(col, context)
        glb_transfer.draw(col, context)
        if not _ch.is_csc_exe_path_valid:
            col.label(
                icon="ERROR", text="Set a valid Cascadeur exe path in preferences!"
            )
            col.separator()

        row = col.row()

        row.operator(
            "cbb.start_cascadeur",
            text="Show Desktop Editor" if runtime.SESSION else "Start Cascadeur",
            icon="MESH_UVSPHERE",
        )
        row.scale_y = 1.5
        col.separator()

        if not addon_info.operation_completed:
            col.label(icon="LOCKED", text="Operation in progress!")
            col.separator()
            col.operator("cbb.cancel_transfer", icon="CANCEL")
        elif addon_info.transfer_status != "Ready":
            for line in textwrap.wrap(addon_info.transfer_status, width=38):
                layout.label(text=line)

        # Blender to Cascadeur
        box = layout.box()
        box.enabled = addon_info.operation_completed
        col = box.column()
        row = col.row()
        row.label(text="Blender > Cascadeur")
        row.scale_y = 1.2
        row = col.row()
        row.prop(addon_props, "cbb_import_methods")
        row.scale_y = 1.2
        row = col.row()
        row.operator(
            "cbb.export_blender_fbx", text="Export To Cascadeur", icon="EXPORT"
        )
        # Cascadeur to Blender
        box = layout.box()
        box.enabled = addon_info.operation_completed
        col = box.column(align=True)
        row = col.row()
        row.label(text="Cascadeur > Blender")
        row.scale_y = 1.2
        row = col.row()
        row.prop(addon_props, "cbb_export_methods")
        props = col.operator(
            "cbb.import_cascadeur_action",
            text="Import Action",
            icon="ARMATURE_DATA",
        )
        props.batch_export = False
        props = col.operator(
            "cbb.import_cascadeur_action", text="Pull Action & View Camera", icon="CAMERA_DATA")
        props.show_camera_after = True
        props = col.operator(
            "cbb.import_cascadeur_fbx",
            text="Import Scene",
            icon="IMPORT",
        )
        props.batch_export = False
        # Batch
        col = box.column(align=True)
        col.label(text="Batch Import")
        props = col.operator(
            "cbb.import_cascadeur_action",
            text="Import All Actions",
            icon="CON_ARMATURE",
        )
        props.batch_export = True
        props = col.operator(
            "cbb.import_cascadeur_fbx",
            text="Import All Scenes",
            icon="DOCUMENTS",
        )
        props.batch_export = True
