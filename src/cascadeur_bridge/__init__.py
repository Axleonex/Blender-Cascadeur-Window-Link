bl_info = {
    "name": "Blender Cascadeur Window Link",
    "author": "Aron Nemeth; LapArt workspace integration",
    "version": (2, 5, 3),
    # FBX operator availability is checked through registered RNA at runtime.
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar > BlendCas",
    "description": "Edit in Cascadeur, preview poses and exchange animation with Blender or Bforartists.",
    "doc_url": "https://github.com/Axleonex/Blender-Cascadeur-Window-Link/blob/main/docs/USER-MANUAL.md",
    "tracker_url": "https://github.com/Axleonex/Blender-Cascadeur-Window-Link/issues",
    "category": "Animation",
}

import sys


def _forget_cached_submodules():
    # Blender disables the old add-on before reloading it, but child modules
    # can survive an upgrade, removal, or failed import. Load this version as
    # a unit so classes and registration code always come from the same ZIP.
    prefix = __name__ + "."
    for name, module in tuple(sys.modules.items()):
        if name.startswith(prefix):
            child = name[len(prefix):]
            if globals().get(child) is module:
                globals().pop(child, None)
            del sys.modules[name]


if globals().get("_loaded_version") != bl_info["version"]:
    _forget_cached_submodules()
    from . import operators, ui
elif "bpy" in locals():
    import importlib

    importlib.reload(operators)
    importlib.reload(ui)

import bpy

_loaded_version = bl_info["version"]

from .utils import config_handling
from .utils.csc_handling import get_default_csc_exe_path


def update_all_tab_names(self, context) -> None:
    new_name = config_handling.panel_name(self.csc_tab_name)
    if new_name != self.csc_tab_name:
        # Assigning the RNA property calls this callback again with the normalised label.
        self.csc_tab_name = new_name
        return
    config_handling.set_config_parameter("Addon Settings", "panel_name", new_name)
    if ui.main_panel.PanelBasics.bl_category == new_name:
        return
    for cls in reversed(ui.classes):
        bpy.utils.unregister_class(cls)
    ui.main_panel.PanelBasics.bl_category = new_name
    for cls in ui.classes:
        bpy.utils.register_class(cls)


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
    bpy.utils.register_class(CBB_preferences)
    addon = bpy.context.preferences.addons.get(__name__)
    category = config_handling.get_panel_name()
    if addon and addon.preferences.is_property_set("csc_tab_name"):
        prefs = addon.preferences
        if config_handling.panel_name(prefs.csc_tab_name) != prefs.csc_tab_name:
            prefs.property_unset("csc_tab_name")
        category = prefs.csc_tab_name
    ui.main_panel.PanelBasics.bl_category = category
    for cls in operators.classes + ui.classes:
        bpy.utils.register_class(cls)
    from .workspace import runtime
    runtime.register()


def unregister():
    from .workspace import runtime
    runtime.unregister()
    operators.addon_properties.unregister_props()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
