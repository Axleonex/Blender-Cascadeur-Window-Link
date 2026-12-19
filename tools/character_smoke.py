"""Windows opt-in real editor test. Requires a disposable copy of Backflip_animation.casc.

Start only that copy as LinkBackflip.casc under tests/artifacts/workspace-VERSION.
Record the fresh Cascadeur PID in pid.txt there. Use a factory Blender UI process.
The script changes the in-memory test animation. It never saves a Cascadeur file.
"""
from pathlib import Path
import importlib
import os
import runpy
import sys
import tempfile
import traceback
import zipfile
import bpy
import addon_utils

assert not bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
project = Path(__file__).resolve().parents[1]
build = runpy.run_path(str(project / "tools/build_release.py"))
art = project / "tests/artifacts" / ("workspace-" + build["VERSION"])
work = tempfile.TemporaryDirectory(prefix="cbb-character-")
with zipfile.ZipFile(build["ARCHIVE"]) as z:
    z.extractall(work.name)
sys.path.insert(0, work.name)
addon = importlib.import_module("cascadeur_bridge")
from cascadeur_bridge import addon_info
from cascadeur_bridge.workspace import templates, runtime
from cascadeur_bridge.utils.csc_handling import CascadeurHandler
templates.template_directory = lambda: Path(work.name) / "template"
addon_utils.enable("cascadeur_bridge", default_set=True)
bpy.context.preferences.view.show_splash = False
bpy.context.preferences.use_preferences_save = False
bpy.context.preferences.view.use_save_prompt = False
if os.environ.get("CBB_SHARED_TEMP"):
    tempfile.tempdir = os.environ["CBB_SHARED_TEMP"]
    os.environ["TEMP"] = os.environ["TMP"] = tempfile.tempdir
win = bpy.context.window
scene = win.scene
wm = bpy.context.window_manager
native = runtime.NativeWindows()
prefs = runtime.preferences()
prefs.transfer_timeout = 35
pid = int((art / "pid.txt").read_text())
sample = art / ("LinkBackflip" + os.environ.get("CBB_SAMPLE_SUFFIX", "") + ".casc")
assert sample.resolve().parent == art.resolve()


def report(*args):
    print("CHARACTER", *args, flush=True)


def transfer(op, **props):
    assert runtime.SESSION and native.pid(runtime.SESSION.snapshot["hwnd"]) == pid
    assert sample.as_posix().lower() in native.text(runtime.SESSION.snapshot["hwnd"]).lower()
    with bpy.context.temp_override(window=win, area=runtime.host_area(win)):
        result = op("EXEC_DEFAULT", **props)
        assert "RUNNING_MODAL" in result, result
    for _ in range(500):
        yield 0.1
        if addon_info.operation_completed:
            break
    report(op.idname(), addon_info.transfer_status)
    assert addon_info.operation_completed and addon_info.transfer_status == "Transfer finished"
    yield 0.3


def positions(rig):
    return {name: rig.matrix_world @ rig.pose.bones[name].head.copy()
            for name in ("pelvis", "thigh_r", "calf_r", "foot_r")}


def checks():
    candidates = native.cascadeur_windows(prefs.csc_exe_path)
    assert len(candidates) == 1 and native.pid(candidates[0][0]) == pid
    assert sample.is_file() and sample.as_posix().lower() in candidates[0][1].lower()
    handler = CascadeurHandler()
    handler.check_connector(scene.cbb_fbx_settings.cbb_port)
    report("HOST", bpy.app.version_string, handler.commands_path)
    prefs.window_mode = "DOCKED"
    with bpy.context.temp_override(window=win):
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete()
        runtime.create_workspace(bpy.context)
    yield 1.6
    with bpy.context.temp_override(window=win):
        runtime.attach(bpy.context, candidates[0][0])
    yield 2.0
    session = runtime.SESSION
    assert session and session.docked
    scene.render.fps = 30
    scene.render.fps_base = 1
    p = scene.cbb_fbx_settings
    p.cbb_import_ignore_leaf_bones = False
    p.cbb_import_anim_offset = 0
    p.cbb_export_use_selection = True
    p.cbb_export_use_nla_strips = p.cbb_export_use_all_actions = False
    p.cbb_export_leaf_bones = False
    p.cbb_csc_bake_animation = True
    yield from transfer(bpy.ops.cbb.import_cascadeur_fbx)
    rig, = [o for o in scene.objects if o.type == "ARMATURE"]
    for obj in scene.objects:
        obj.select_set(obj == rig or obj.type == "MESH")
    win.view_layer.objects.active = rig
    original = rig.animation_data.action
    assert len(rig.data.bones) >= 40 and any(o.type == "MESH" for o in scene.objects)
    assert original and original.frame_range[1] >= 60
    scene.frame_start, scene.frame_end = 0, int(original.frame_range[1])
    if "--scene-channels" in sys.argv:
        # Add the standard Camera(0) in Cascadeur before running this test.
        scene.cbb_camera_source = "Camera(0)"
        scene.cbb_prop_source = "MeshObject(0)"
        prop = bpy.data.objects.new("Disposable prop", None)
        scene.collection.objects.link(prop)
        prop.location.x = 100
        scene.cbb_prop_target = prop
        original_camera = scene.camera
        original_objects = set(scene.objects)
        wm.cbb_timeline_source = "CASCADEUR"
        wm.cbb_sync_mode = "LIVE"
        for _ in range(250):
            yield 0.1
            if session.sync.live and session.sync.live.last_reply:
                break
        assert session.sync.live and session.sync.live.last_reply, addon_info.transfer_status
        preview = session.sync.live.channels
        assert preview.view and preview.camera and preview.view[0].camera == preview.camera, wm.cbb_channels_status
        assert preview.camera.data.lens == 17.5 and scene.camera == original_camera
        assert prop.location.x != 100 and len(scene.objects) == len(original_objects) + 1, wm.cbb_channels_status
        report("SCENE", wm.cbb_channels_status, tuple(prop.location))
        wm.cbb_sync_mode = "MANUAL"
        yield 0.6
        assert set(scene.objects) == original_objects and scene.camera == original_camera
        assert tuple(prop.location) == (100, 0, 0)
        report("CHANNELS PASS")
        return
    objects = set(scene.objects)
    report("RIG", len(rig.data.bones), len(objects), tuple(original.frame_range))
    for mode in ("DOCKED", "DESKTOP"):
        prefs.window_mode = mode
        yield 1.0
        assert runtime.SESSION is session and session.mode == mode
        assert bool(session.preview) == (mode == "DESKTOP")
        report("MODE", mode)
        before = rig.animation_data.action
        before_slot = rig.animation_data.action_slot if hasattr(rig.animation_data, "action_slot") else None
        reference = {}
        for frame in (10, 20, 40):
            scene.frame_set(frame)
            reference[frame] = positions(rig)
        assert (reference[10]["pelvis"] - reference[40]["pelvis"]).length > 0.05
        # Verify the connector before modifying the disposable animation.
        def command(action):
            with bpy.context.temp_override(window=win, area=runtime.host_area(win)):
                assert bpy.ops.cbb.live_control(command=action) == {"FINISHED"}, action

        def wait_for(condition, limit=250):
            for _ in range(limit):
                yield 0.1
                if condition():
                    return
            raise AssertionError(addon_info.transfer_status)

        wm.cbb_timeline_source = "BLENDER"
        scene.frame_set(10)
        command("CHECK")
        yield from wait_for(lambda: session.sync.live is None)
        assert "Rig matches" in addon_info.transfer_status, addon_info.transfer_status
        wm.cbb_sync_mode = "LIVE"
        yield from wait_for(lambda: session.sync.live and session.sync.live.last_reply)
        live = session.sync.live
        report("CAPABILITIES", live.fps, live.length, bool(live.session))
        assert live.fps == 30 and live.length == 124 and live.session
        # Simulate a network interruption while the original target remains attached.
        live.server.close()
        yield from wait_for(lambda: live.retries or not session.sync.live)
        yield from wait_for(lambda: live.retries == 0 or not session.sync.live)
        assert session.sync.live is live, addon_info.transfer_status
        report("RECONNECTED")
        command("RECORD")
        command("PLAY")
        yield from wait_for(lambda: scene.frame_current >= 23)
        command("PAUSE")
        command("STOP")
        report("RECORDED", live.capture.count, live.capture.gaps)
        assert live.capture.count >= 2
        command("SAVE")
        recorded = rig.animation_data.action
        assert recorded != before and rig.cbb_takes[-1].action == recorded
        rig.animation_data.action = before
        if before_slot:
            rig.animation_data.action_slot = before_slot
        wm.cbb_frame_offset = 1
        scene.frame_set(11)
        wm.cbb_sync_mode = "LIVE"
        yield from wait_for(lambda: session.sync.live and session.sync.live.last_reply)
        wm.cbb_bake_start, wm.cbb_bake_end = 0, 123
        command("BAKE")
        yield from wait_for(lambda: session.sync.live.capture.count >= 2)
        command("DISCARD")
        assert rig.animation_data.action == before and scene.frame_current == 11
        wm.cbb_sync_mode = "LIVE"
        yield from wait_for(lambda: session.sync.live and session.sync.live.last_reply)
        command("BAKE")
        yield from wait_for(lambda: session.sync.live is None, 800)
        report("BAKE", addon_info.transfer_status)
        baked = rig.animation_data.action
        assert baked != before and tuple(baked.frame_range) == (1, 124)
        assert rig.cbb_takes[-1].action == baked
        for frame in reference:
            scene.frame_set(frame + 1)
            actual = positions(rig)
            error = max((actual[k] - val).length for k, val in reference[frame].items())
            report("BAKE_ERROR_METRES", frame, error)
            assert error < 0.01, error
        rig.animation_data.action = before
        if before_slot:
            rig.animation_data.action_slot = before_slot
        wm.cbb_frame_offset = 0
        # Live Sync should reproduce this exported take at the same timestamps.
        wm.cbb_timeline_source = "BLENDER"
        wm.cbb_sync_mode = "LIVE"
        for frame in (10, 20, 40):
            scene.frame_set(frame)
            for _ in range(180):
                yield 0.1
                if wm.cbb_sync_mode != "LIVE" or addon_info.transfer_status.endswith("frame " + str(frame)):
                    break
            report("SYNC", frame, addon_info.transfer_status)
            assert session.sync.live and session.sync.live.saved
            assert addon_info.transfer_status.endswith("frame " + str(frame))
            actual = positions(rig)
            error = max((actual[k] - val).length for k, val in reference[frame].items())
            report("LIVE_ERROR_METRES", frame, error)
            assert error < 0.01, error
        wm.cbb_sync_mode = "MANUAL"
        yield 0.6
        assert rig.animation_data.action == before and session.sync.live is None
        # Send a deliberately different take so a stale re-export cannot pass.
        action = before.copy()
        rig.animation_data.action = action
        if before_slot:
            rig.animation_data.action_slot = action.slots[0]
        from cascadeur_bridge.operators.fbx_transfer import action_curves
        curve, = [f for f in action_curves(action)
                  if f.data_path == 'pose.bones["pelvis"].location' and f.array_index == 0]
        shift = 0.2 / rig.matrix_world.to_scale().x
        for key in curve.keyframe_points:
            key.co.y += shift
        curve.update()
        scene.frame_set(20)
        expected = positions(rig)
        delta = (expected["pelvis"] - reference[20]["pelvis"]).length
        report("SENT_DELTA_METRES", delta)
        assert delta > 0.05
        p.cbb_import_methods = "import_animation"
        p.cbb_export_object_types = {"ARMATURE"}
        yield from transfer(bpy.ops.cbb.export_blender_fbx)
        yield from transfer(bpy.ops.cbb.import_cascadeur_action)
        assert rig.animation_data.action != action and action.use_fake_user
        assert set(scene.objects) == objects and scene.render.fps == 30
        scene.frame_set(20)
        actual = positions(rig)
        error = max((actual[k] - val).length for k, val in expected.items())
        report("ROUNDTRIP_ERROR_METRES", error, tuple(rig.animation_data.action.frame_range))
        assert tuple(rig.animation_data.action.frame_range) == tuple(before.frame_range)
        assert error < 0.01, error
    report("PASS")


steps = checks()


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
        report("FAIL", runtime.LAST_STATUS, addon_info.transfer_status)
    runtime.detach()
    addon_utils.disable("cascadeur_bridge", default_set=True)
    work.cleanup()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=1.0)
