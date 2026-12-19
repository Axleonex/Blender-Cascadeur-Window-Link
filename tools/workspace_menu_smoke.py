"""Run with --background --factory-startup; isolate add-on/template storage."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import importlib
import json
import runpy
import sys
import tempfile
import zipfile

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
release = runpy.run_path(str(ROOT / "tools" / "build_release.py"))
with tempfile.TemporaryDirectory(prefix="cbb-menu-check-") as temporary:
    with zipfile.ZipFile(release["ARCHIVE"]) as archive:
        archive.extractall(temporary)
    sys.path.insert(0, temporary)
    addon = importlib.import_module("cascadeur_bridge")
    from cascadeur_bridge.workspace import runtime, templates, workspace_menu
    from cascadeur_bridge.operators import workspace_ops

    directory = Path(temporary) / "legacy_template"
    templates.template_directory = lambda: directory
    directory.mkdir()
    data = b"owned template fixture"
    (directory / "startup.blend").write_bytes(data)
    (directory / templates.MARKER).write_text(json.dumps({
        "owner": templates.OWNER, "sha256": hashlib.sha256(data).hexdigest()}))
    original_header = bpy.types.TOPBAR_HT_upper_bar.draw_left
    original_scene = bpy.context.scene
    original_objects = set(bpy.data.objects.keys())
    original_workspace = bpy.context.window.workspace
    original_screen = bpy.context.window.screen
    initial_count = len(bpy.data.workspaces)
    assert "menu_contents" in bpy.types.UILayout.bl_rna.functions

    for cycle in range(2):
        addon_utils.enable("cascadeur_bridge", default_set=True)
        assert "cascadeur_bridge" in bpy.context.preferences.addons
        prefs = runtime.preferences()
        assert prefs.csc_tab_name == "BlendCas"
        assert addon.ui.main_panel.CBB_PT_parent_panel.bl_label == "BlendCas"
        assert all(cls.bl_category == "BlendCas" for cls in addon.ui.classes)
        for label in ("My Animation", "CSC Bridge", "Cascadeur Blender Link", "BC Link"):
            prefs.csc_tab_name = label
            expected = label if label == "My Animation" else "BlendCas"
            assert prefs.csc_tab_name == addon.config_handling.get_panel_name() == expected
            assert all(cls.bl_category == expected for cls in addon.ui.classes)
        for command, label in (("check_character", "Check Character"),
                               ("send_character", "Send Character"), ("pull_take", "Pull Take")):
            assert getattr(bpy.ops.cbb, command).get_rna_type().name == label
        assert hasattr(bpy.types, "CBB_PT_object_character") == hasattr(bpy.types.SpaceView3D, "show_toolshelf_tabs")
        assert addon.bl_info["name"] == "Blender Cascadeur Window Link"
        assert addon.bl_info["location"].endswith(" > BlendCas")
        assert addon.bl_info["blender"] == (4, 0, 0)
        assert ".".join(map(str, addon.bl_info["version"])) == release["VERSION"]
        assert not directory.exists(), "unchanged legacy submenu template remains"
        assert bpy.types.TOPBAR_HT_upper_bar.draw_left is workspace_menu._draw_left

        # Check the real menu draw routes to the intact compiled menu, then a
        # single operator at the bottom, with no extra Cascadeur menu level.
        calls = []
        class Layout:
            def menu_contents(self, name):
                calls.append(("native", name))
            def separator(self):
                calls.append(("separator",))
            def operator(self, name, **kwargs):
                calls.append(("operator", name, kwargs))
            def template_ID_tabs(self, *args, **kwargs):
                calls.append(("tabs", kwargs))

        layout = Layout()
        workspace_menu.CBB_MT_add_workspace.draw(SimpleNamespace(layout=layout), bpy.context)
        assert calls[0] == ("native", "WORKSPACE_MT_add")
        assert calls[-1][1:] == ("cbb.open_workspace", {"text": "Cascadeur", "icon": "WORKSPACE"})
        assert layout.operator_context == "INVOKE_DEFAULT"
        workspace_menu._WorkspaceLayout(layout).template_ID_tabs(
            bpy.context.window, "workspace", new="workspace.add", menu="TOPBAR_MT_workspace_menu")
        assert calls[-1][1]["new"] == "cbb.add_workspace"
        assert calls[-1][1]["menu"] == "TOPBAR_MT_workspace_menu"

        # Exercise the actual launch operator while preventing an external
        # application launch/attachment in this disposable background process.
        handler = workspace_ops.CascadeurHandler
        workspace_ops.CascadeurHandler = lambda: SimpleNamespace(is_csc_exe_path_valid=False)
        try:
            assert bpy.ops.cbb.open_workspace() == {"FINISHED"}
            ws = next(w for w in bpy.data.workspaces if runtime.is_workspace(w))
            assert ws != original_workspace and original_screen not in list(ws.screens)
            assert len(bpy.data.workspaces) == initial_count + 1
            assert "workspace tab" in bpy.ops.cbb.open_workspace.get_rna_type().description
            assert bpy.ops.cbb.open_workspace() == {"FINISHED"}
            assert len([w for w in bpy.data.workspaces if runtime.is_workspace(w)]) == 1
            assert bpy.context.scene == original_scene
            assert set(bpy.data.objects.keys()) == original_objects
            assert bpy.ops.cbb.return_camera() == {"FINISHED"}
            assert bpy.context.window.workspace == original_workspace
            assert bpy.context.window.screen == original_screen
        finally:
            workspace_ops.CascadeurHandler = handler

        addon_utils.disable("cascadeur_bridge", default_set=True)
        assert bpy.types.TOPBAR_HT_upper_bar.draw_left is original_header
        assert not hasattr(bpy.types, "CBB_MT_add_workspace")
        assert not hasattr(bpy.types.Scene, "cbb_fbx_settings")

    # Migration must preserve a customized legacy template and marker.
    directory.mkdir()
    (directory / "startup.blend").write_bytes(b"customized template")
    (directory / templates.MARKER).write_text(json.dumps({
        "owner": templates.OWNER, "sha256": hashlib.sha256(data).hexdigest()}))
    templates.uninstall()
    assert (directory / "startup.blend").read_bytes() == b"customized template"
    assert (directory / templates.MARKER).exists()

print("CBB_DIRECT_MENU_PASS", bpy.app.version_string)
