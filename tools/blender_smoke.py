"""Run in factory-startup Blender. Never writes user preferences or user scenes."""
from pathlib import Path
import importlib
import runpy
import json
import shutil
import sys
import tempfile
import zipfile
from types import SimpleNamespace
from unittest.mock import patch
import bpy
import addon_utils

ROOT = Path(__file__).resolve().parents[1]
work = tempfile.TemporaryDirectory(prefix="cbb-blender-test-")
release = runpy.run_path(str(ROOT / "tools" / "build_release.py"))
with zipfile.ZipFile(release["ARCHIVE"]) as archive:
    archive.extractall(work.name)
sys.path.insert(0, work.name)
addon = importlib.import_module("cascadeur_bridge")
from cascadeur_bridge.workspace import runtime
from cascadeur_bridge.workspace import templates
# Never migrate the real user's older template during disposable checks.
templates.template_directory = lambda: Path(work.name) / "legacy_template"
addon_utils.enable("cascadeur_bridge", default_set=True)
from cascadeur_bridge.operators import fbx_transfer
from cascadeur_bridge.utils import file_handling

assert hasattr(bpy.types.Scene, "cbb_fbx_settings"), "add-on did not register"
prefs = bpy.context.preferences.addons["cascadeur_bridge"].preferences
assert prefs.transfer_timeout == 120
original = bpy.context.window.workspace
ws = runtime.create_workspace(bpy.context)
assert runtime.is_workspace(ws)
assert runtime.create_workspace(bpy.context) == ws
assert len([w for w in bpy.data.workspaces if runtime.is_workspace(w)]) == 1
assert bpy.ops.cbb.return_camera() == {"FINISHED"}
assert bpy.context.window.workspace == original
assert max([a for a in original.screens[0].areas if a.type == "VIEW_3D"],
           key=lambda a: a.width*a.height).spaces.active.region_3d.view_perspective == "CAMERA"

# Real animated FBX round trip, including layered action slots on Blender 5.x.
bpy.ops.object.select_all(action="DESELECT")
arm = bpy.data.armatures.new("CBB_fixture_rig")
target = bpy.data.objects.new("CBB_fixture_rig", arm)
bpy.context.collection.objects.link(target)
target.select_set(True)
bpy.context.view_layer.objects.active = target
bpy.ops.object.mode_set(mode="EDIT")
bone = arm.edit_bones.new("root")
bone.head, bone.tail = (0, 0, 0), (0, 0, 1)
bpy.ops.object.mode_set(mode="OBJECT")
target.pose.bones["root"].location = (0, 0, 0)
target.pose.bones["root"].keyframe_insert("location", frame=1)
target.pose.bones["root"].location = (2, 0, 0)
target.pose.bones["root"].keyframe_insert("location", frame=12)
previous = target.animation_data.action
original_slot = getattr(target.animation_data, "action_slot", None)
previous.name = "CBB_original_take"
assert list(fbx_transfer.action_curves(previous)), "animation curves were not discovered"
original_keys = [(curve.data_path, curve.array_index, tuple(tuple(key.co) for key in curve.keyframe_points))
                 for curve in fbx_transfer.action_curves(previous)]
def pose_at(frame):
    bpy.context.scene.frame_set(frame)
    bpy.context.view_layer.update()
    return target.pose.bones["root"].matrix.translation.copy()
original_pose = [pose_at(frame) for frame in (1, 12)]
# A skinned character carries FBX bind-pose data. A bare unskinned skeleton
# instead uses the current posed transforms as its FBX default/rest transforms.
bpy.ops.mesh.primitive_cube_add(size=0.5)
skin = bpy.context.object
skin.name = "CBB_fixture_skin"
group = skin.vertex_groups.new(name="root")
group.add(list(range(len(skin.data.vertices))), 1.0, "REPLACE")
modifier = skin.modifiers.new(name="CBB_fixture_armature", type="ARMATURE")
modifier.object = target
skin.parent = target
target.select_set(True)
bpy.context.view_layer.objects.active = target
bpy.context.scene.frame_end = 12
p = bpy.context.scene.cbb_fbx_settings
p.cbb_export_use_selection = True
p.cbb_export_use_all_actions = False
p.cbb_export_use_nla_strips = False
p.cbb_export_leaf_bones = False
paths = []
# Export two visibly different passes without touching the original curves.
alternate = previous.copy()
for curve in fbx_transfer.action_curves(alternate):
    if curve.data_path.endswith(".location") and curve.array_index == 0:
        for key in curve.keyframe_points:
            key.co.y += 1
        curve.update()
for index in range(2):
    target.animation_data.action = previous if index else alternate
    if original_slot:
        target.animation_data.action_slot = target.animation_data.action.slots[0]
    path = file_handling.get_export_path()
    fbx_transfer.export_fbx(path)
    assert Path(path).is_file()
    paths.append(path)
bpy.data.actions.remove(alternate)
scene = bpy.context.scene
scene.frame_set(6)
timing = scene.frame_current, scene.render.fps, scene.render.fps_base
objects_before = set(bpy.data.objects)
assert target.animation_data.action == previous
assert getattr(target.animation_data, "action_slot", None) == original_slot
# Exercise the actual consume path used by the modal operator, including cleanup.
operation = SimpleNamespace(ao=target, _selection=[target],
    transfer_files=fbx_transfer.CBB_OT_import_cascadeur_fbx.transfer_files)
fbx_transfer.CBB_OT_import_action_to_selected.consume(operation, bpy.context, paths)
assert set(bpy.data.objects) == objects_before, "temporary imported objects leaked"
assert previous.use_fake_user, "previous take was not preserved"
assert len(target.cbb_takes) == 2
assert timing == (scene.frame_current, scene.render.fps, scene.render.fps_base)
new_actions = [a for a in bpy.data.actions if a != previous]
assert len(new_actions) >= 2 and all(a.use_fake_user for a in new_actions), "batch takes were lost"
assert target.animation_data.action is not None
assert abs(target.animation_data.action.frame_range[0] - 1) < 0.01
assert abs(target.animation_data.action.frame_range[1] - 12) < 0.01
assert bpy.context.active_object == target and target.select_get()
for frame, expected in zip((1, 12), original_pose):
    actual = pose_at(frame)
    assert (actual - expected).length < 0.001, (
        f"imported action pose mismatch at {frame}: expected {tuple(expected)}, got {tuple(actual)}; "
        f"target scale={tuple(target.scale)}; curves="
        f"{[(c.data_path, c.array_index, [(tuple(k.co)) for k in c.keyframe_points][:2]) for c in fbx_transfer.action_curves(target.animation_data.action) if 'location' in c.data_path]}")
assert original_keys == [(curve.data_path, curve.array_index, tuple(tuple(key.co) for key in curve.keyframe_points))
                         for curve in fbx_transfer.action_curves(previous)], "original take was modified"
assert all(not Path(path).exists() for path in paths)
# Compare at the same frame, preserving the old action slot even after renames.
from cascadeur_bridge.workspace import takes
first, second = target.cbb_takes
assert first.action != second.action == target.animation_data.action
assert first.source == "blender" and first.created
assert abs(first.start - 1) < 0.01 and abs(first.end - 12) < 0.01
target.name = "Renamed rig"
first.action.name = "Renamed take"
compare = bpy.ops.cbb.compare_take
scene.frame_set(6)
slot_b = getattr(target.animation_data, "action_slot", None)
assert compare(side="A") == {"FINISHED"} and takes.active()
assert target.animation_data.action == first.action
assert not bpy.ops.cbb.import_cascadeur_action.poll()
pose_a = pose_at(6)
assert compare(side="B") == {"FINISHED"}
assert (pose_a - pose_at(6)).length > 0.5
assert compare(side="A") == {"FINISHED"}
assert compare(side="CANCEL") == {"FINISHED"} and not takes.active()
assert target.animation_data.action == second.action
assert getattr(target.animation_data, "action_slot", None) == slot_b
assert compare(side="A") == {"FINISHED"}
bpy.context.view_layer.objects.active = skin
assert takes._watch() is None and not takes.active()
assert target.animation_data.action == second.action
bpy.context.view_layer.objects.active = target
if slot_b:
    # A multi-slot action must return to the exact original slot on cancel.
    extra = second.action.slots.new("OBJECT", "Other")
    target.animation_data.action_slot = extra
    assert compare(side="A") == {"FINISHED"}
    assert compare(side="B") == {"FINISHED"}
    assert target.animation_data.action_slot == slot_b
    assert compare(side="CANCEL") == {"FINISHED"}
    assert target.animation_data.action_slot == extra
    target.animation_data.action_slot = slot_b
    # A pre-slot take opened in a newer Blender has a generated single slot.
    first_handle = first.slot_handle
    first.slot_handle = 0
    assert compare(side="A") == {"FINISHED"}
    assert target.animation_data.action_slot.handle == first_handle
    first.slot_handle = first_handle
    assert compare(side="CANCEL") == {"FINISHED"}
assert timing == (scene.frame_current, scene.render.fps, scene.render.fps_base)
assert set(bpy.data.objects) == objects_before and not target.animation_data.nla_tracks
assert compare(side="A") == {"FINISHED"}
assert compare(side="KEEP") == {"FINISHED"} and not takes.active()
assert target.animation_data.action == first.action
assert compare(side="B") == {"FINISHED"}
assert compare(side="KEEP") == {"FINISHED"}
# Simulate a failure after the incoming FBX has been read and bound.
failed_path = file_handling.get_export_path()
fbx_transfer.export_fbx(failed_path)
before_actions = set(bpy.data.actions)
with patch.object(takes, "add", side_effect=RuntimeError("History unavailable")):
    try:
        fbx_transfer.CBB_OT_import_action_to_selected.consume(operation, bpy.context, [failed_path])
    except RuntimeError as error:
        assert "History unavailable" in str(error)
    else:
        raise AssertionError("A failed take was committed.")
Path(failed_path).unlink(missing_ok=True)
assert len(target.cbb_takes) == 2 and target.animation_data.action == second.action
assert getattr(target.animation_data, "action_slot", None) == slot_b
assert set(bpy.data.actions) == before_actions and set(bpy.data.objects) == objects_before
# Importing a 30 FPS take into a 24 FPS camera scene must preserve seconds
# without changing the scene's render settings or retiming its existing actions.
bpy.context.scene.render.fps = 30
mixed_path = file_handling.get_export_path()
fbx_transfer.export_fbx(mixed_path)
bpy.context.scene.render.fps = 24
mixed_objects = fbx_transfer.import_fbx(mixed_path)
assert bpy.context.scene.render.fps == 24
mixed_action = fbx_transfer.get_actions_from_armatures(mixed_objects)[0]
assert abs((mixed_action.frame_range[1] - mixed_action.frame_range[0]) / 24 - 11/30) < 0.002
fbx_transfer.delete_objects(mixed_objects)
Path(mixed_path).unlink()
saved = str(Path(work.name) / "takes.blend")
bpy.context.view_layer.objects.active = target
target.select_set(True)
assert compare(side="A") == {"FINISHED"}
assert bpy.ops.wm.save_as_mainfile(filepath=saved, copy=True) == {"FINISHED"}
assert not takes.active() and target.animation_data.action == second.action
assert bpy.ops.wm.open_mainfile(filepath=saved) == {"FINISHED"}
target = bpy.data.objects["Renamed rig"]
bpy.context.view_layer.objects.active = target
target.select_set(True)
assert len(target.cbb_takes) == 2
first, second = target.cbb_takes
assert first.action.name == "Renamed take" and second.action == target.animation_data.action
assert compare(side="A") == {"FINISHED"}
assert (pose_a - pose_at(6)).length < 0.001
assert compare(side="CANCEL") == {"FINISHED"}
bpy.data.actions.remove(first.action, do_unlink=True)
assert first.action is None and not takes.available(first)
addon_utils.disable("cascadeur_bridge", default_set=True)
assert not hasattr(bpy.types.Object, "cbb_takes")
assert not hasattr(bpy.types.Scene, "cbb_fbx_settings"), "unregister leaked scene properties"
# A second enable/disable catches leftover handlers, classes and keymaps.
addon_utils.enable("cascadeur_bridge", default_set=True)
addon_utils.disable("cascadeur_bridge", default_set=True)
print("CBB_SMOKE_PASS " + json.dumps({"version": bpy.app.version_string,
    "workspace": "create/reuse/camera", "fbx": "two real animated takes imported",
    "takes": "A/B, cancel, keep, failed pull rollback and save/reopen",
    "cleanup": "register/unregister twice, selection and actions preserved"}))
work.cleanup()
