import bpy
import os
import sys
import configparser

from ..utils import file_handling
from ..utils.csc_handling import CascadeurHandler
from .. import addon_info


class CBB_OT_start_cascadeur(bpy.types.Operator):
    """Show Cascadeur on the desktop. An attached session switches to a live preview"""

    bl_idname = "cbb.start_cascadeur"
    bl_label = "Start Cascadeur"

    @classmethod
    def poll(cls, context):
        from ..workspace import runtime
        return runtime.SESSION is not None or CascadeurHandler().is_csc_exe_path_valid

    def execute(self, context):
        from ..workspace import runtime
        if runtime.SESSION:
            runtime.preferences().window_mode = "DESKTOP"
            runtime.SESSION.focus_requested = True
            return {"FINISHED"}
        handler = CascadeurHandler()
        if sys.platform == "win32":
            native = runtime.NativeWindows()
            windows = native.cascadeur_windows(handler.csc_exe_path_addon_preference)
            if len(windows) == 1:
                native.show_editor(windows[0][0])
                return {"FINISHED"}
            if windows:
                self.report({"WARNING"}, "Use Attach Window to select a Cascadeur session.")
                return {"CANCELLED"}
        handler.start_cascadeur()
        return {"FINISHED"}


class CBB_OT_install_required_files(bpy.types.Operator):
    """Copy the necessary python script to Cascadeurs folder"""

    bl_idname = "cbb.install_required_files"
    bl_label = "Install Required Files"

    @classmethod
    def poll(cls, context):
        return CascadeurHandler().is_csc_exe_path_valid

    def execute(self, context):
        ch = CascadeurHandler()
        # Copy commands
        commands_source = os.path.join(addon_info.ADDON_PATH, "csc_files", "externals")
        commands_path = os.path.join(ch.commands_path, "cascadeur_bridge")
        result = file_handling.copy_files(
            commands_source, commands_path,
            [name for name in os.listdir(commands_source)
             if os.path.isfile(os.path.join(commands_source, name))]
        )
        if not result:
            self.report(
                {"ERROR"}, "You don't have permission to copy the files for Cascadeur"
            )
            self.report({"INFO"}, "Choose a writable custom Cascadeur commands folder, or install with appropriate permissions")
            return {"CANCELLED"}
        config = configparser.ConfigParser()
        config["Addon Settings"] = {"port": str(context.scene.cbb_fbx_settings.cbb_port)}
        try:
            with open(os.path.join(commands_path, "settings.cfg"), "w", encoding="utf-8") as stream:
                config.write(stream)
        except OSError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "Bridge scripts installed. Use Commands > Reload scripts in Cascadeur")
        return {"FINISHED"}
