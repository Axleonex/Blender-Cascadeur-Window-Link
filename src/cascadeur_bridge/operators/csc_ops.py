import bpy
import sys

from ..utils import connector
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
    """Install or repair animation commands for this user and verify the scene port"""

    bl_idname = "cbb.install_required_files"
    bl_label = "Install Connector"

    @classmethod
    def poll(cls, context):
        return (context.scene is not None and addon_info.operation_completed
                and CascadeurHandler().is_csc_exe_path_valid)

    def execute(self, context):
        handler = CascadeurHandler()
        try:
            root, settings = handler.connector_location(installing=True)
            port = context.scene.cbb_fbx_settings.cbb_port
            restart = connector.install(root, port, settings)
            handler.check_connector(port)
        except (OSError, ValueError, RuntimeError) as exc:
            self.report({"ERROR"}, f"Connector setup failed: {exc}")
            return {"CANCELLED"}
        if restart:
            message = "Connector installed. Restart Cascadeur once to load it."
        elif settings:
            message = f"Connector files verified on port {port}. Restart Cascadeur if it was open."
        else:
            message = "Connector installed. Choose Commands > Reload scripts in Cascadeur."
        addon_info.transfer_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}
