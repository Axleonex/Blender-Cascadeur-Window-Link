import subprocess
import platform
import os

from . import file_handling, connector
from pathlib import Path
import bpy
from ..addon_info import PACKAGE_NAME


def get_default_csc_exe_path() -> str:
    """
    Returns the default Cascadeur executable path based on the operating system.

    :return str: Default Cascadeur executable path, or an empty string if not found.
    """
    csc_path = {
        "Windows": r"C:\Program Files\Cascadeur\cascadeur.exe",
        "Linux": r"/opt/cascadeur/cascadeur",
        "Darwin": r"/Applications/Cascadeur.app",
    }
    default = csc_path.get(platform.system(), "")
    return default if file_handling.file_exists(default) else ""


class CascadeurHandler:
    @property
    def csc_exe_path_addon_preference(self) -> str:
        """
        Get the set Cascadeur executable path from the addon's preferences.

        :return str: Cascadeur executable path stored in the addon's preferences.
        """
        preferences = bpy.context.preferences
        addon_prefs = preferences.addons[PACKAGE_NAME].preferences
        return addon_prefs.csc_exe_path

    @property
    def csc_dir(self) -> str:
        """
        Get the root directory of Cascadeur installation.

        :return str: Directory path as a string.
        """
        if self.is_csc_exe_path_valid:
            return (
                self.csc_exe_path_addon_preference
                if platform.system() == "Darwin"
                else os.path.dirname(self.csc_exe_path_addon_preference)
            )

    @property
    def is_csc_exe_path_valid(self) -> bool:
        """
        Check if the Cascadeur executable path is valid.

        :return bool: True if file exists, False otherwise.
        """
        csc_path = self.csc_exe_path_addon_preference
        return True if csc_path and file_handling.file_exists(csc_path) else False

    @property
    def commands_path(self) -> str:
        return str(self.connector_location()[0])

    def connector_location(self, installing=False):
        """Respect explicit custom command roots and working legacy installations."""
        prefs = bpy.context.preferences.addons[PACKAGE_NAME].preferences
        if prefs.csc_commands_path:
            return Path(bpy.path.abspath(prefs.csc_commands_path)), None
        root, settings = connector.user_paths()
        bundled = Path(self.csc_dir) / "resources" / "scripts" / "python" / "commands"
        if root is None or (not installing and not (root / connector.PACKAGE).exists()
                            and (bundled / connector.PACKAGE / "temp_exporter.py").is_file()):
            return bundled, None
        return root, settings

    def check_connector(self, port):
        root, settings = self.connector_location()
        connector.check(root, port, settings)

    def start_cascadeur(self) -> None:
        """
        Start Cascadeur using the specified executable path.

        :return: None
        """
        csc_path = self.csc_exe_path_addon_preference
        subprocess.Popen([csc_path])

    def execute_csc_command(self, command: str):
        """
        Execute a Cascadeur command using the specified executable path.

        :param command str: Cascadeur command to execute.
        Return the launcher so the bridge can distinguish a missed notification
        from an editor that is still starting.
        """
        if not self.is_csc_exe_path_valid:
            raise RuntimeError("Set a valid Cascadeur executable in add-on preferences.")
        if self.connector_location()[1] is not None:
            command = command.removeprefix("commands.")
        return subprocess.Popen([self.csc_exe_path_addon_preference, "--run-script", command],
                                cwd=self.csc_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
