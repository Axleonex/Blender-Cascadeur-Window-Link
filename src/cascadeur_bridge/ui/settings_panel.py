import bpy
from .. import addon_info
from .main_panel import PanelBasics


class CBB_PT_csc_bridge_settings(PanelBasics, bpy.types.Panel):
    bl_idname = "CBB_PT_csc_bridge_settings"
    bl_label = "Settings"
    bl_options = {"DEFAULT_CLOSED"}
    bl_parent_id = "CBB_PT_parent"

    def draw_header(self, context):
        self.layout.label(text="", icon="SETTINGS")

    def draw(self, context):
        layout = self.layout
        row = layout.row()
        row.operator(
            "cbb.save_fbx_settings",
            text="Save Settings",
            icon="FAKE_USER_ON",
        )
        row.operator(
            "cbb.reset_fbx_settings",
            text="Reset Settings",
            icon="FILE_REFRESH",
        )
        row.separator()


class CBB_PT_csc_export_settings(PanelBasics, bpy.types.Panel):
    bl_idname = "CBB_PT_csc_export_settings"
    bl_label = "Cascadeur Export Settings"
    bl_parent_id = "CBB_PT_csc_bridge_settings"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        addon_props = context.scene.cbb_fbx_settings
        layout = self.layout
        box = layout.box()
        box.label(text="Cascadeur FBX export settings")
        col = box.column(align=True)
        col.prop(addon_props, "cbb_csc_apply_euler_filter")
        col.prop(addon_props, "cbb_csc_up_axis")
        col.prop(addon_props, "cbb_csc_bake_animation")


class CBB_PT_blender_export_settings(PanelBasics, bpy.types.Panel):
    bl_idname = "CBB_PT_blender_export_settings"
    bl_label = "Blender Export Settings"
    bl_parent_id = "CBB_PT_csc_bridge_settings"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        addon_props = context.scene.cbb_fbx_settings
        layout = self.layout
        box = layout.box()
        box.label(text="Include")
        col = box.column(align=True)
        col.prop(addon_props, "cbb_export_use_selection")
        col.prop(addon_props, "cbb_export_object_types")

        box = layout.box()
        box.label(text="Transform")
        col = box.column(align=True)
        col.prop(addon_props, "cbb_export_global_scale")
        col.prop(addon_props, "cbb_export_axis_forward")
        col.prop(addon_props, "cbb_export_axis_up")
        col.prop(addon_props, "cbb_export_apply_transform")

        box = layout.box()
        box.label(text="Armature")
        col = box.column(align=True)
        col.prop(addon_props, "cbb_export_primary_bone_axis")
        col.prop(addon_props, "cbb_export_secondary_bone_axis")
        col.prop(addon_props, "cbb_export_deform_only")
        col.prop(addon_props, "cbb_export_leaf_bones")

        box = layout.box()
        box.label(text="Animation")
        col = box.column(align=True)
        col.prop(addon_props, "cbb_export_bake_anim")
        col.prop(addon_props, "cbb_export_use_nla_strips")
        col.prop(addon_props, "cbb_export_use_all_actions")


class CBB_PT_blender_import_settings(PanelBasics, bpy.types.Panel):
    bl_idname = "CBB_PT_blender_import_settings"
    bl_label = "Blender Import Settings"
    bl_parent_id = "CBB_PT_csc_bridge_settings"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        addon_props = context.scene.cbb_fbx_settings
        layout = self.layout

        # Blender 5.0+ uses the new C++ FBX importer (bpy.ops.wm.fbx_import),
        # which intentionally drops the legacy axis / bone-axis / pre-post
        # rotation parameters. Hide them so users don't think they have effect.
        is_new_importer = bpy.app.version >= (5, 0, 0)

        if is_new_importer:
            box = layout.box()
            box.label(
                text="Using Blender 5.x C++ FBX importer",
                icon="INFO",
            )
            box.label(text="Orientation/bone axes are read from the file.")

        box = layout.box()
        box.label(text="Transform")
        col = box.column(align=True)
        col.prop(addon_props, "cbb_import_global_scale")
        if not is_new_importer:
            col.prop(addon_props, "cbb_import_apply_transform")
            col.prop(addon_props, "cbb_import_manual_orientation")
            col.prop(addon_props, "cbb_import_axis_forward")
            col.prop(addon_props, "cbb_import_axis_up")

        box = layout.box()
        box.label(text="Animation")
        col = box.column(align=True)
        col.prop(addon_props, "cbb_import_use_anim")
        col.prop(addon_props, "cbb_import_anim_offset")

        box = layout.box()
        box.label(text="Armature")
        col = box.column(align=True)
        col.prop(addon_props, "cbb_import_ignore_leaf_bones")
        if not is_new_importer:
            col.prop(addon_props, "cbb_import_force_connect_children")
            col.prop(addon_props, "cbb_import_automatic_bone_orientation")
            col.prop(addon_props, "cbb_import_primary_bone_axis")
            col.prop(addon_props, "cbb_import_secondary_bone_axis")
            col.prop(addon_props, "cbb_import_use_prepost_rot")


class CBB_PT_advanced_settings(PanelBasics, bpy.types.Panel):
    bl_idname = "CBB_PT_advanced_settings"
    bl_label = "Advanced"
    bl_parent_id = "CBB_PT_csc_bridge_settings"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        addon_props = context.scene.cbb_fbx_settings
        layout = self.layout
        box = layout.box()
        box.label(text="Port")
        row = box.row()
        row.prop(addon_props, "cbb_port")
        row.operator(
            "cbb.save_port_settings",
            text="Save",
            icon="FAKE_USER_ON",
        )


def transfer_options(layout, context):
    p = context.scene.cbb_fbx_settings
    layout.enabled = addon_info.operation_completed
    layout.prop(p, "cbb_import_methods", text="Send")
    layout.operator("cbb.export_blender_fbx", text="Send", icon="EXPORT")
    layout.prop(p, "cbb_export_methods", text="Pull")
    layout.operator("cbb.import_cascadeur_action", text="Import Action")
    layout.operator("cbb.import_cascadeur_action", text="Pull & Camera").show_camera_after = True
    layout.operator("cbb.import_cascadeur_fbx", text="Import Scene")
    layout.separator()
    layout.operator("cbb.import_cascadeur_action", text="Import All Actions").batch_export = True
    layout.operator("cbb.import_cascadeur_fbx", text="Import All Scenes").batch_export = True
