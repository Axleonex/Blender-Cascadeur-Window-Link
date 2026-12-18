"""Run only in a fresh --factory-startup UI process. Never opens a user scene."""
from pathlib import Path
import importlib
import runpy
import sys
import tempfile
import traceback
from types import SimpleNamespace
from unittest.mock import Mock
import zipfile

import addon_utils
import bpy

assert not bpy.app.background and not bpy.data.filepath and "--factory-startup" in sys.argv
root = Path(__file__).resolve().parents[1]
release = runpy.run_path(str(root / "tools/build_release.py"))
work = tempfile.TemporaryDirectory(prefix="cbb-tab-")
with zipfile.ZipFile(release["ARCHIVE"]) as archive:
    archive.extractall(work.name)
sys.path.insert(0, work.name)
addon = importlib.import_module("cascadeur_bridge")
from cascadeur_bridge.workspace import runtime, templates
from cascadeur_bridge.operators import workspace_ops
templates.template_directory = lambda: Path(work.name) / "template"
addon_utils.enable("cascadeur_bridge", default_set=True)
workspace_ops.CascadeurHandler = lambda: SimpleNamespace(is_csc_exe_path_valid=False)
bpy.context.preferences.view.show_splash = False
bpy.context.preferences.use_preferences_save = False
window = bpy.context.window
original = window.workspace
screen = window.screen
count = len(bpy.data.workspaces)
scene = window.scene
output = root / "tests/artifacts" / ("tab-" + original.name + "-" + release["VERSION"])
output.mkdir(parents=True, exist_ok=True)


def layout():
    return [(a.type, a.spaces.active.show_region_ui, a.spaces.active.show_region_toolbar)
            for a in screen.areas if a.type == "VIEW_3D"]


def checks():
    initial = layout()
    with bpy.context.temp_override(window=window):
        assert bpy.ops.cbb.open_workspace() == {"FINISHED"}
    yield 1.0
    tab = window.workspace
    assert runtime.is_workspace(tab) and tab != original
    assert window.screen != screen and tab.get(runtime.PLACED_KEY)
    assert len(bpy.data.workspaces) == count + 1
    assert scene == window.scene and initial == layout()
    # Use real Bforartists regions, with a simulated foreign process. No
    # external application or existing user window is touched by this test.
    session = runtime.DockSession.__new__(runtime.DockSession)
    session.native = Mock()
    session.host = 101
    session.snapshot = {"hwnd": 102, "identity": {"pid": 103}}
    session.window_pointer = window.as_pointer()
    session.guard = SimpleNamespace(poll=lambda: None)
    session.docked, session.last_rect = True, None
    session.sync = runtime.sync.WorkspaceSync()
    session.native.u.IsIconic.return_value = False
    session.native.u.GetForegroundWindow.return_value = 104
    session.native.client_rect.return_value = (0, 0, window.width, window.height)
    session.tick()
    session.native.hide.assert_not_called()
    session.native.place.assert_called_once()
    session.native.u.IsIconic.return_value = True
    session.tick()
    session.native.hide.assert_called_once_with(102)
    session.native.u.IsIconic.return_value = False
    with bpy.context.temp_override(window=window):
        bpy.ops.screen.screenshot(filepath=str(output / "workspace.png"))
    window.workspace = original
    yield 0.5
    assert window.screen == screen and initial == layout()
    session.native.hide.reset_mock()
    session.tick()
    session.native.hide.assert_called_once_with(102)
    runtime.SESSION = session
    workspace_ops.CascadeurHandler = Mock(side_effect=AssertionError("duplicate launch"))
    with bpy.context.temp_override(window=window):
        assert bpy.ops.cbb.open_workspace() == {"FINISHED"}
    runtime.SESSION = None
    yield 0.5
    assert window.workspace == tab and len(bpy.data.workspaces) == count + 1
    print("CBB_TAB_PASS", original.name, tab.name, scene.name, flush=True)


steps = checks()


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    runtime.SESSION = None
    addon_utils.disable("cascadeur_bridge", default_set=True)
    work.cleanup()
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(advance, first_interval=0.8)
