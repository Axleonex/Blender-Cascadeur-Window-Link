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


def window_modes(tab):
    """Exercise Windows DWM and the recovery monitor with our own editor window."""
    import ctypes as ct
    from ctypes import wintypes as W
    from cascadeur_bridge.workspace.window_dock import RECT
    from cascadeur_bridge import addon_info
    native = runtime.NativeWindows()
    u = native.u
    u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
        ct.c_int, ct.c_int, ct.c_int, ct.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
    u.CreateWindowExW.restype = W.HWND
    u.DestroyWindow.argtypes = [W.HWND]
    hwnd = native.check(u.CreateWindowExW(0x08000080, "STATIC", "Test editor",
        0x80CF0006, 32, 48, 580, 350, None, None, None, None))
    u.ShowWindow(hwnd, 4)
    prefs = runtime.preferences()
    def bounds():
        r = RECT()
        native.check(u.GetWindowRect(hwnd, ct.byref(r)))
        return r.left, r.top, r.right-r.left, r.bottom-r.top

    def dock():
        prefs.window_mode = "DOCKED"
        for _ in range(120):
            session.tick()
            yield 0.1
            if session.docked:
                break
        assert session.docked and not session.preview and session.state_path.is_file()
        assert not native.get_long(hwnd, -16) & 0x40000
        assert bounds() == session.last_rect, (bounds(), session.last_rect)

    try:
        initial = bounds()
        prefs.window_mode = "DESKTOP"
        with bpy.context.temp_override(window=window):
            session = runtime.SESSION = runtime.DockSession(bpy.context, hwnd)
        sync = session.sync
        session.tick()
        yield 0.3
        assert session.preview.thumbnail.value and u.IsWindowVisible(session.preview.hwnd)
        assert bounds() == initial and not session.guard
        preview = session.preview.hwnd
        yield from dock()
        assert not u.IsWindow(preview)
        record = session.state_path
        addon_info.operation_completed = False
        with bpy.context.temp_override(window=window):
            assert bpy.ops.cbb.start_cascadeur() == {"FINISHED"}
        assert not addon_info.operation_completed
        addon_info.operation_completed = True
        session.tick()
        yield 0.3
        assert session.sync is sync and session.preview and not record.exists()
        assert bounds() == initial and native.get_long(hwnd, -16) & 0x40000, bounds()
        native.check(u.SetWindowPos(hwnd, None, 70, 90, 495, 425, 0x14))
        changed = bounds()
        session.tick()
        yield 0.3
        assert changed != initial and bounds() == changed
        assert session.preview.last_size[2:] == native.client_rect(hwnd)[2:]
        with bpy.context.temp_override(window=window):
            runtime.return_to_camera(bpy.context)
        yield 0.4
        session.tick()
        assert window.workspace == original and not u.IsWindowVisible(session.preview.hwnd)
        assert u.IsWindowVisible(hwnd) and bounds() == changed
        window.workspace = tab
        yield 0.4
        session.tick()
        assert u.IsWindowVisible(session.preview.hwnd)
        yield from dock()
        prefs.window_mode = "DESKTOP"
        session.tick()
        yield 0.3
        assert bounds() == changed and session.sync is sync
        u.ShowWindow(hwnd, 3)
        maximized = bounds()
        assert maximized != changed
        yield from dock()
        prefs.window_mode = "DESKTOP"
        session.tick()
        yield 0.3
        assert bounds() == maximized, (bounds(), maximized)
        u.ShowWindow(hwnd, 9)
        assert bounds() == changed, (bounds(), changed)
        native.check(u.SetWindowPos(hwnd, None, 32, 50, 510, 370, 0x14))
        latest, preview = bounds(), session.preview.hwnd
        runtime.detach()
        assert not u.IsWindow(preview) and u.IsWindowVisible(hwnd) and bounds() == latest
        print("CBB_MODES_PASS", initial, changed, latest, flush=True)
    finally:
        if runtime.SESSION:
            runtime.detach()
        u.DestroyWindow(hwnd)


def character_panel(host):
    """Draw the real sidebar on a disposable character. No editor launch."""
    from cascadeur_bridge.workspace import character_transfer
    with bpy.context.temp_override(window=window, area=host):
        bpy.ops.object.armature_add()
        rig = bpy.context.object
        bpy.ops.mesh.primitive_cube_add()
        mesh = bpy.context.object
        mesh.modifiers.new("Skin", "ARMATURE").object = rig
        mesh.parent = rig
        mesh.vertex_groups.new(name="Bone").add(list(range(8)), 1, 'REPLACE')
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        assert bpy.ops.cbb.check_character() == {"FINISHED"}
        assert not character_transfer.last.problem
        host.spaces.active.show_region_ui = True
    yield 0.6
    region = next(r for r in host.regions if r.type == "UI")
    with bpy.context.temp_override(window=window, area=host, region=region):
        region.active_panel_category = "BlendCas"
    yield 0.6
    if "--large" in sys.argv:
        bpy.context.preferences.view.ui_scale = 1.5
        yield 0.8
    for state in ("ready", "blocked"):
        with bpy.context.temp_override(window=window, area=host, region=region):
            assert region.active_panel_category == "BlendCas"
            if state == "blocked":
                rig.pose.bones[0].constraints.new("LIMIT_LOCATION")
                assert bpy.ops.cbb.check_character() == {"FINISHED"}
                assert "Constraints" in character_transfer.last.problem
            region.tag_redraw()
        yield 0.5
        with bpy.context.temp_override(window=window):
            bpy.ops.screen.screenshot(filepath=str(output / ("character-" + state + ("-large" if "--large" in sys.argv else "") + ".png")))
        print("CBB_PANEL", state, region.width, bpy.context.preferences.system.ui_scale, flush=True)
    wm = bpy.context.window_manager
    wm.cbb_show_options = wm.cbb_show_sync = wm.cbb_show_takes = wm.cbb_show_details = True
    region.tag_redraw()
    yield 0.5
    print("CBB_PANEL_PASS", flush=True)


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
    session.mode, session.preview, session.focus_requested = "DOCKED", None, False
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
    if "--window-modes" in sys.argv:
        yield from window_modes(tab)
    if "--character-panel" in sys.argv:
        yield from character_panel(host)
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
