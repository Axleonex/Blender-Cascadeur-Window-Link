"""Keep Blender's native workspace list and add a direct Cascadeur launcher."""
from types import SimpleNamespace

import bpy

_original_draw_left = None


class CBB_MT_add_workspace(bpy.types.Menu):
    bl_label = "Add Workspace"
    bl_options = {"SEARCH_ON_KEY_PRESS"}

    def draw(self, context):
        # The compiled menu has no Python append hook. Draw its contents intact
        # so Blender still owns General, app templates, search and duplication.
        self.layout.menu_contents("WORKSPACE_MT_add")
        self.layout.separator()
        self.layout.operator_context = "INVOKE_DEFAULT"
        if context.scene and hasattr(context.scene, "cbb_fbx_settings"):
            from ..ui.main_panel import _needs_setup
            from ..utils.csc_handling import CascadeurHandler
            handler = CascadeurHandler()
            if handler.is_csc_exe_path_valid and _needs_setup(handler, context.scene.cbb_fbx_settings.cbb_port):
                self.layout.operator("cbb.install_required_files", text="Install Cascadeur Connector", icon="IMPORT")
        self.layout.operator("cbb.open_workspace", text="Cascadeur", icon="WORKSPACE")


class CBB_OT_add_workspace(bpy.types.Operator):
    """Add a Blender workspace or open Cascadeur"""
    bl_idname = "cbb.add_workspace"
    bl_label = "Add Workspace"

    def invoke(self, context, event):
        bpy.ops.wm.call_menu(name="CBB_MT_add_workspace")
        return {"FINISHED"}


class _WorkspaceLayout:
    def __init__(self, layout):
        self._layout = layout

    def __getattr__(self, name):
        return getattr(self._layout, name)

    def template_ID_tabs(self, *args, **kwargs):
        if kwargs.get("new") == "workspace.add":
            kwargs["new"] = "cbb.add_workspace"
        return self._layout.template_ID_tabs(*args, **kwargs)


def _draw_left(self, context):
    # Delegate every header control to Blender; redirect only the tabs' + action.
    proxy = SimpleNamespace(layout=_WorkspaceLayout(self.layout))
    _original_draw_left(proxy, context)


def register():
    global _original_draw_left
    if _original_draw_left is not None:
        return
    bpy.utils.register_class(CBB_MT_add_workspace)
    bpy.utils.register_class(CBB_OT_add_workspace)
    header = bpy.types.TOPBAR_HT_upper_bar
    _original_draw_left = header.draw_left
    header.draw_left = _draw_left


def unregister():
    global _original_draw_left
    if _original_draw_left is None:
        return
    header = bpy.types.TOPBAR_HT_upper_bar
    if header.draw_left is _draw_left:
        header.draw_left = _original_draw_left
    _original_draw_left = None
    bpy.utils.unregister_class(CBB_OT_add_workspace)
    bpy.utils.unregister_class(CBB_MT_add_workspace)
