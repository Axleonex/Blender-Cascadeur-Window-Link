"""Opt-in Windows test using a disposable Cascadeur session and pairing_scene.py."""
from pathlib import Path
from math import atan2, hypot
import importlib
import json
import os
import runpy
import sys
import tempfile
import traceback
import uuid
import zipfile

import addon_utils
import bpy

assert not bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
project = Path(__file__).resolve().parents[1]
build = runpy.run_path(str(project / "tools/build_release.py"))
art = project / "tests/artifacts/pairing-252"
work = tempfile.TemporaryDirectory(prefix="blendcas-pairing-")
with zipfile.ZipFile(build["ARCHIVE"]) as archive:
    archive.extractall(work.name)
sys.path.insert(0, work.name)
addon = importlib.import_module("cascadeur_bridge")
from cascadeur_bridge import addon_info
from cascadeur_bridge.workspace import templates, runtime, character_transfer as ct
from cascadeur_bridge.utils.csc_handling import CascadeurHandler
from cascadeur_bridge.operators.fbx_transfer import action_curves
templates.template_directory = lambda: Path(work.name) / "template"
bpy.context.preferences.view.show_splash = False
bpy.context.preferences.use_preferences_save = False
bpy.context.preferences.view.use_save_prompt = False
addon_utils.enable("cascadeur_bridge", default_set=True)
win = bpy.context.window
scene = win.scene
native = runtime.NativeWindows()
prefs = runtime.preferences()
pid = int((art / "pid.txt").read_text())
sample = art / "LinkBackflip.casc"
handler = CascadeurHandler()


def report(*args):
    print("PAIRING", *args, flush=True)


def context():
    return bpy.context.temp_override(window=win, area=runtime.host_area(win))


def command(action, target=None):
    key = uuid.uuid4().hex
    (art / "request.json").write_text(json.dumps(dict(action=action, id=key, target=target)))
    launcher = None
    for tick in range(600):
        if tick % 30 == 0 and (launcher is None or launcher.poll() == 0):
            launcher = handler.execute_csc_command("commands.cascadeur_bridge.verify_blendcas_252")
        yield 0.1
        try:
            reply = json.loads((art / "result.json").read_text())
        except (FileNotFoundError, PermissionError):
            continue  # Windows can deny reads during an atomic rename.
        if reply.get("id") == key:
            assert not reply.get("error"), reply
            assert reply["pid"] == pid
            report(action, reply["scene"], len(reply["joints"]), reply["frames"])
            yield 0.5
            return reply
    raise RuntimeError("Test scene command timed out: " + action)


def transfer(operator, **kw):
    assert runtime.SESSION and native.pid(runtime.SESSION.snapshot["hwnd"]) == pid
    with context():
        result = operator("EXEC_DEFAULT", **kw)
        assert "RUNNING_MODAL" in result, (result, addon_info.transfer_status)
    for _ in range(10 * (prefs.transfer_timeout + 10)):
        yield 0.1
        if addon_info.operation_completed:
            break
    assert addon_info.operation_completed
    report(operator.idname(), addon_info.transfer_status)
    yield 1.2
    return addon_info.transfer_status


def select(rig, meshes=()):
    for obj in scene.objects:
        obj.select_set(obj == rig or obj in meshes)
    win.view_layer.objects.active = rig


def compare(rig, other):
    names = {"pelvis", "hand_l", "hand_r", "foot_l", "foot_r"}
    names.update(b.name for b in other.data.bones if not b.parent)
    maximum = 0
    angle = 0
    for frame in range(124):
        scene.frame_set(frame)
        for name in names:
            a = rig.matrix_world @ rig.pose.bones[name].matrix
            b = other.matrix_world @ other.pose.bones[name].matrix
            maximum = max(maximum, (a.translation - b.translation).length)
            rotation = a.to_quaternion().rotation_difference(b.to_quaternion())
            rotation.normalize()
            angle = max(angle, 2 * atan2(hypot(rotation.x, rotation.y, rotation.z), abs(rotation.w)))
    report("REFERENCE", sorted(names), "frames", 124, "metres", maximum, "radians", angle)
    assert maximum < 0.0001 and angle < 0.001


def checks():
    candidates = native.cascadeur_windows(prefs.csc_exe_path)
    assert len(candidates) == 1 and native.pid(candidates[0][0]) == pid
    assert sample.is_file() and sample.as_posix().lower() in candidates[0][1].lower(), candidates
    handler.check_connector(scene.cbb_fbx_settings.cbb_port)
    report("HOST", bpy.app.binary_path, build["VERSION"], pid)
    if "--bonecraft" in sys.argv:
        path = Path(os.environ["APPDATA"]) / "Bforartists/Bforartists/5.3/scripts/addons"
        sys.path.append(str(path))
        bonecraft = addon_utils.enable("boneforge", default_set=True)
        assert bonecraft and addon_utils.check("boneforge")[1]
        report("BONECRAFT", bonecraft.bl_info["version"])
    prefs.window_mode = "DOCKED"
    with bpy.context.temp_override(window=win):
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete()
        runtime.create_workspace(bpy.context)
    yield 1.6
    with bpy.context.temp_override(window=win):
        runtime.attach(bpy.context, candidates[0][0])
    yield 1.5
    session = runtime.SESSION
    assert session and session.docked
    scene.render.fps, scene.render.fps_base = 30, 1
    p = scene.cbb_fbx_settings
    p.cbb_import_ignore_leaf_bones = False
    p.cbb_import_anim_offset = 0
    p.cbb_export_use_selection = True
    p.cbb_export_use_nla_strips = p.cbb_export_use_all_actions = False
    p.cbb_export_leaf_bones = False
    p.cbb_export_deform_only = p.cbb_csc_bake_animation = p.cbb_export_bake_anim = True
    source = yield from command("sample")
    assert source["original"] and len(source["joints"]) == 58 and source["frames"] == 124
    status = yield from transfer(bpy.ops.cbb.import_cascadeur_fbx)
    assert status == "Transfer finished"
    rig, = [o for o in scene.objects if o.type == "ARMATURE"]
    meshes = [o for o in scene.objects if o.type == "MESH" and o.find_armature() == rig]
    original = rig.animation_data.action
    assert len(rig.data.bones) == 58 and meshes and tuple(original.frame_range) == (0, 123)
    scene.frame_start, scene.frame_end = 0, 123
    report("RIG", len(meshes), rig.name, len(rig.data.bones), tuple(original.frame_range))
    for index, mode in enumerate(("DOCKED", "DESKTOP")):
        prefs.window_mode = mode
        yield 1.2
        assert session.mode == mode and bool(session.preview) == (mode == "DESKTOP")
        report("MODE", mode)
        select(rig, meshes)
        if index:
            with context():
                bpy.ops.object.mode_set(mode="EDIT")
                control = rig.data.edit_bones.new("BlendCasDisplay")
                control.head, control.tail = (2, 0, 0), (2, 1, 0)
                control.use_deform = False
                bpy.ops.object.mode_set(mode="OBJECT")
        scene.frame_set(20)
        shoulder = rig.pose.bones["scapular_r"].matrix.copy()
        with context():
            assert bpy.ops.cbb.check_character() == {"FINISHED"}, addon_info.transfer_status
        assert rig.data.pose_position == "POSE" and scene.frame_current == 20
        assert ct.close(ct.matrix_values(shoulder), ct.matrix_values(rig.pose.bones["scapular_r"].matrix))
        checked = ct.last
        report("CHECK", checked.problem, len(checked.exported), sorted(checked.original.keys()-checked.exported.keys()))
        assert not checked.problem and sorted(checked.exported) == source["joints"]
        assert set(checked.original) - set(checked.exported) == ({"BlendCasDisplay"} if index else set())
        blank = yield from command("new")
        assert not blank["joints"] and not blank["original"]
        yield from transfer(bpy.ops.cbb.send_character)
        assert ct.last and ct.last.token and ct.last.destination == blank["scene"]
        select(rig)
        previous = rig.animation_data.action
        previous.use_fake_user = True
        action = original.copy()
        rig.animation_data.action = action
        if hasattr(rig.animation_data, "action_slot"):
            rig.animation_data.action_slot = action.slots[0]
        curve, = [c for c in action_curves(action) if c.data_path == 'pose.bones["pelvis"].location'
                  and c.array_index == 0]
        scene.frame_set(20)
        base = (rig.matrix_world @ rig.pose.bones["pelvis"].matrix).translation
        for key in curve.keyframe_points:
            key.co.y += (index + 1) * 0.2 / rig.matrix_world.to_scale().x
        curve.update()
        scene.frame_set(20)
        p.cbb_import_methods = "import_animation"
        p.cbb_export_object_types = {"ARMATURE"}
        status = yield from transfer(bpy.ops.cbb.export_blender_fbx)
        assert status == "Transfer finished"
        result = yield from command("inspect")
        assert result["frames"] == 124 and result["joints"] == source["joints"]
        objects = set(scene.objects)
        count = len(rig.cbb_takes)
        yield from transfer(bpy.ops.cbb.pull_take)
        assert len(rig.cbb_takes) == count + 1 and rig.cbb_takes[-1].action == rig.animation_data.action
        assert rig.animation_data.action != action and action.use_fake_user and set(scene.objects) == objects
        assert tuple(rig.animation_data.action.frame_range) == (0, 123) and scene.render.fps == 30
        bound = rig.animation_data.action
        status = yield from transfer(bpy.ops.cbb.import_cascadeur_fbx)
        assert status == "Transfer finished"
        reference, = [o for o in scene.objects if o not in objects and o.type == "ARMATURE"]
        scene.frame_set(20)
        delta = ((rig.matrix_world @ rig.pose.bones["pelvis"].matrix).translation - base).length
        report("PELVIS DISPLACEMENT", delta)
        assert abs(delta - (index + 1) * 0.2) < 0.001
        compare(rig, reference)
        select(rig)
        wrong = yield from command("sample")
        assert wrong["original"] and wrong["joints"] == result["joints"]
        status = yield from transfer(bpy.ops.cbb.pull_take)
        assert "scene or joints changed" in status and rig.animation_data.action == bound
        assert len(rig.cbb_takes) == count + 1
        assert ct.last.recovery
        report("BLOCKED WRONG SCENE", mode)
        restored = yield from command("return", blank["id"])
        assert not restored["original"] and restored["scene"] == result["scene"]
        yield from transfer(bpy.ops.cbb.pull_take)
        assert len(rig.cbb_takes) == count + 2 and not ct.last.recovery
        assert rig.animation_data.action != bound and bound.use_fake_user
        report("RECOVERED", mode)
        yield from command("sample")
    runtime.detach()
    assert ct.last is None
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
    if runtime.SESSION:
        runtime.detach()
    addon_utils.disable("cascadeur_bridge", default_set=True)
    if addon_utils.check("boneforge")[1]:
        addon_utils.disable("boneforge", default_set=True)
    work.cleanup()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=1.0)
