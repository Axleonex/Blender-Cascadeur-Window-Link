bl_info = {
    "name": "Cascadeur Blender Link",
    "author": "Aron Nemeth; LapArt workspace integration",
    "version": (2, 1, 4),
    # FBX operator availability is checked through registered RNA at runtime.
    "blender": (4, 0, 0),
    "location": "View3D > Panels > Cascadeur Blender Link",
    "description": "Edit in Cascadeur, preview poses and exchange animation with Blender or Bforartists.",
    "doc_url": "https://github.com/Axleonex/Cascadeur-Blender-Link/blob/main/docs/USER-MANUAL.md",
    "tracker_url": "https://github.com/Axleonex/Cascadeur-Blender-Link/issues",
    "category": "Animation",
}

if "bpy" not in locals():
    from . import operators
    from . import ui
else:
    import importlib

    importlib.reload(operators)
    importlib.reload(ui)

import bpy
import sys

from .utils import config_handling
from .utils.csc_handling import get_default_csc_exe_path


def update_all_tab_names(self, context) -> None:
    try:
        # Unregister everything
        for c in reversed(ui.classes):
            bpy.utils.unregister_class(c)
    except:
        pass

    # Set panel name for base class
    new_name = bpy.context.preferences.addons[__name__].preferences.csc_tab_name
    ui.main_panel.PanelBasics.bl_category = new_name
    # Save to file
    config_handling.set_config_parameter("Addon Settings", "panel_name", new_name)

    # Register everything
    for c in ui.classes:
        bpy.utils.register_class(c)


class CBB_preferences(bpy.types.AddonPreferences):
    bl_idname = __name__

    window_mode: bpy.props.EnumProperty(
        name="Cascadeur window",
        items=[
            ("DOCKED", "Docked", "Edit in Blender. Cascadeur follows the workspace size"),
            ("DESKTOP", "Desktop + Preview",
             "Edit in a resizable Cascadeur window and see the same scene live in Blender (read-only)"),
        ],
        default="DOCKED",
    )

    csc_exe_path: bpy.props.StringProperty(
        name="Cascadeur executable",
        subtype="FILE_PATH",
        default=get_default_csc_exe_path(),
    )

    csc_tab_name: bpy.props.StringProperty(
        name="N Panel Name",
        description="Name of the add-on on the N Panel",
        default=config_handling.get_panel_name(),
        update=update_all_tab_names,
    )

    transfer_timeout: bpy.props.IntProperty(
        name="Transfer timeout (seconds)", default=120, min=10, max=3600,
        description="Cancel stalled transfers while keeping Blender responsive",
    )

    csc_commands_path: bpy.props.StringProperty(
        name="Cascadeur commands folder (optional)", subtype="DIR_PATH",
        description="Override resources/scripts/python/commands if Cascadeur uses custom ScriptsDir",
    )

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=False)
        row = col.row()
        row.prop(self, "csc_tab_name")
        col.separator()
        row = col.row()
        row.prop(self, "csc_exe_path")
        col.prop(self, "csc_commands_path")
        if sys.platform == "win32" and not self.csc_commands_path:
            col.label(text="Installs for your Windows account. Restart Cascadeur once after setup.")
        col.prop(self, "transfer_timeout")
        if sys.platform == "win32":
            col.prop(self, "window_mode")
        row = col.row()
        row.operator(
            "cbb.install_required_files",
            text="Install Connector",
            icon="MODIFIER",
        )
        col.separator()
        col.operator("cbb.open_workspace", icon="WORKSPACE")
        col.label(text="Live workspace docking: Windows. Cascadeur runs as its own process.")


classes = [CBB_preferences] + operators.classes + ui.classes


def register():
    operators.addon_properties.register_props()
    for cls in classes:
        bpy.utils.register_class(cls)
    from .workspace import runtime
    runtime.register()


def unregister():
    from .workspace import runtime
    runtime.unregister()
    operators.addon_properties.unregister_props()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
