if "bpy" not in locals():
    from . import fbx_transfer
    from . import csc_ops
    from . import addon_properties
    from . import workspace_ops
else:
    import importlib

    importlib.reload(fbx_transfer)
    importlib.reload(csc_ops)
    importlib.reload(addon_properties)
    importlib.reload(workspace_ops)

classes = [
    fbx_transfer.CBB_OT_export_blender_fbx,
    fbx_transfer.CBB_OT_import_cascadeur_fbx,
    fbx_transfer.CBB_OT_import_action_to_selected,
    csc_ops.CBB_OT_start_cascadeur,
    csc_ops.CBB_OT_install_required_files,
    addon_properties.CBB_OT_save_fbx_settings,
    addon_properties.CBB_OT_reset_fbx_settings,
    addon_properties.CBB_OT_save_port_number,
    fbx_transfer.CBB_OT_select_character,
    fbx_transfer.CBB_OT_check_character,
    fbx_transfer.CBB_OT_send_character,
    fbx_transfer.CBB_OT_pull_take,
    fbx_transfer.CBB_OT_cancel_transfer,
] + workspace_ops.classes
