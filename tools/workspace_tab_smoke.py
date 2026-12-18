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
from mathutils import Vector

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
bpy.context.preferences.view.use_save_prompt = False
window = bpy.context.window
original = window.workspace
screen = window.screen
count = len(bpy.data.workspaces)
scene = window.scene
if "--no-camera" in sys.argv:
    scene.camera = None
original_camera = scene.camera
if "--with-rig" in sys.argv:
    bpy.ops.object.armature_add(location=(0, 5, 0))
    rig = bpy.context.active_object
    rig.show_in_front = True
    rig.data.display_type = "OCTAHEDRAL"
elif not any(obj.type == 'MESH' for obj in scene.objects):
    bpy.ops.mesh.primitive_cube_add(size=2)
    bpy.ops.object.select_all(action="DESELECT")
output = root / "tests/artifacts" / ("tab-" + original.name + "-" + release["VERSION"])
output.mkdir(parents=True, exist_ok=True)


def layout():
    return [(a.type, a.x, a.y, a.width, a.height,
             getattr(a.spaces.active, "show_region_ui", None),
             getattr(a.spaces.active, "show_region_asset_shelf", None))
            for a in screen.areas]


def checks():
    initial = layout()
    if "--existing-layout" in sys.argv:
        # Recreate the older tab with two manually split views and the timeline.
        with bpy.context.temp_override(window=window):
            assert bpy.ops.workspace.duplicate() == {"FINISHED"}
        yield 0.4
        assert window.workspace != original
        window.workspace.name = "Cascadeur"
        window.workspace[runtime.WORKSPACE_KEY] = True
        with bpy.context.temp_override(window=window, area=runtime.host_area(window)):
            bpy.ops.screen.area_split(direction="VERTICAL", factor=0.28)
        yield 0.3
        left = min((a for a in window.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.x)
        with bpy.context.temp_override(window=window, area=left):
            bpy.ops.screen.area_split(direction="HORIZONTAL", factor=0.43)
        yield 0.3
        assert any(a.type == 'DOPESHEET_EDITOR' for a in window.screen.areas)
        assert len([a for a in window.screen.areas if a.type == 'VIEW_3D']) == 3
        window.workspace = original
        yield 0.3
    with bpy.context.temp_override(window=window):
        assert bpy.ops.cbb.open_workspace() == {"FINISHED"}
    for _ in range(60):
        yield 0.1
        if window.workspace.get(runtime.review_layout.LAYOUT_KEY):
            break
    yield 0.55
    tab = window.workspace
    assert runtime.is_workspace(tab) and tab != original
    assert window.screen != screen and tab.get(runtime.PLACED_KEY)
    assert len(bpy.data.workspaces) == count + 1
    assert scene == window.scene and initial == layout()
    assert scene.camera == original_camera
    assert tab.get(runtime.review_layout.LAYOUT_KEY), runtime.LAST_STATUS
    areas = list(window.screen.areas)
    print("CBB_AREAS", [(a.type,a.x,a.y,a.width,a.height) for a in areas], flush=True)
    assert len(areas) == 3 and all(a.type == 'VIEW_3D' for a in areas)
    host = runtime.host_area(window)
    lower, upper = sorted((a for a in areas if a != host), key=lambda a: a.y)
    assert abs(lower.height - upper.height) <= 5 and lower.x == upper.x < host.x
    assert 0.68 < host.width / (host.width + lower.width) < 0.72
    assert abs(host.height - lower.height - upper.height) < 10
    for area in areas:
        space = area.spaces.active
        assert not getattr(space, "show_region_asset_shelf", False)
        assert not space.show_region_toolbar and not space.show_region_ui
    camera = upper.spaces.active.region_3d
    side = lower.spaces.active.region_3d
    assert camera.view_perspective == ("CAMERA" if scene.camera else "ORTHO")
    if not scene.camera:
        assert (camera.view_rotation @ Vector((0, 0, 1))).y < -0.999
    assert side.view_perspective == "ORTHO"
    assert (side.view_rotation @ Vector((0, 0, 1))).x > 0.999
    if "--with-rig" in sys.argv:
        assert window.view_layer.objects.active == rig and rig.select_get()
        assert abs(side.view_location.y - 5) < 0.1, side.view_location
    assert not upper.spaces.active.lock_camera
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
    dock = session.native.place.call_args.args[1]
    assert dock[0] >= host.x and dock[2] > host.width * 0.9
    assert dock[3] > host.height * 0.85
    # Retain an artist's navigation changes on the next workspace switch.
    side.view_distance = 7.25
    session.native.u.IsIconic.return_value = True
    session.tick()
    session.native.hide.assert_called_once_with(102)
    session.native.u.IsIconic.return_value = False
    with bpy.context.temp_override(window=window):
        name = "migrated.png" if "--existing-layout" in sys.argv else "workspace.png"
        if "--with-rig" in sys.argv:
            name = "rig.png"
        bpy.ops.screen.screenshot(filepath=str(output / name))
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
    assert len(window.screen.areas) == 3 and runtime.host_area(window) == host
    assert abs(lower.spaces.active.region_3d.view_distance - 7.25) < 0.001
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
