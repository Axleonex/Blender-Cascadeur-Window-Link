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
for index in range(2):
    path = file_handling.get_export_path()
    fbx_transfer.export_fbx(path)
    assert Path(path).is_file()
    paths.append(path)
count_before = len(bpy.data.objects)
# Exercise the actual consume path used by the modal operator, including cleanup.
operation = SimpleNamespace(ao=target, _selection=[target],
    transfer_files=fbx_transfer.CBB_OT_import_cascadeur_fbx.transfer_files)
fbx_transfer.CBB_OT_import_action_to_selected.consume(operation, bpy.context, paths)
assert len(bpy.data.objects) == count_before, "temporary imported objects leaked"
assert previous.use_fake_user, "previous take was not preserved"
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
addon_utils.disable("cascadeur_bridge", default_set=True)
assert not hasattr(bpy.types.Scene, "cbb_fbx_settings"), "unregister leaked scene properties"
# A second enable/disable catches leftover handlers, classes and keymaps.
addon_utils.enable("cascadeur_bridge", default_set=True)
addon_utils.disable("cascadeur_bridge", default_set=True)
print("CBB_SMOKE_PASS " + json.dumps({"version": bpy.app.version_string,
    "workspace": "create/reuse/camera", "fbx": "two real animated takes imported",
    "cleanup": "register/unregister twice, selection and actions preserved"}))
work.cleanup()
