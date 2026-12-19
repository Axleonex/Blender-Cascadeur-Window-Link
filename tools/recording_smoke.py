"""Run with --background --factory-startup --python-exit-code 1, using local source."""
from pathlib import Path
import sys
from unittest.mock import patch

import bpy
from mathutils import Matrix, Quaternion

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cascadeur_bridge.workspace import recording, takes
from cascadeur_bridge.operators.fbx_transfer import action_curves

takes.register()
ctx = bpy.context
scene = ctx.scene
scene.render.fps = 30
bpy.ops.object.armature_add(enter_editmode=True)
rig = ctx.active_object
rig.scale = (0.01, 0.01, 0.01)
names = ["Root", 'Arm"R', "Foot.L"]
rig.data.edit_bones[0].name = names[0]
for name in names[1:]:
    bone = rig.data.edit_bones.new(name)
    bone.parent = rig.data.edit_bones[0]
    bone.head, bone.tail = (0, 0, 1), (0, 0, 2)
bpy.ops.object.mode_set(mode="OBJECT")
for name, mode in zip(names, ("QUATERNION", "ZYX", "AXIS_ANGLE")):
    rig.pose.bones[name].rotation_mode = mode
root = rig.pose.bones[names[0]]
root.location.x = 2
root.keyframe_insert("location", frame=3)
data = rig.animation_data
old = data.action
old_slot = getattr(data, "action_slot", None)


def keys(action):
    return [(c.data_path, c.array_index, [tuple(p.co) for p in c.keyframe_points])
            for c in action_curves(action)]


def pose(i):
    return {name: Matrix.LocRotScale((i, 0, -i / 3), Quaternion((1, 0, 0), i / 25),
                                    (1, 1 + i / 1000, 1)) for name in names}


prior_keys = keys(old)
scene.frame_set(3)
capture = recording.Capture(rig, 1, 0, 123)
for i in range(124):
    capture.add(i, pose(i))
assert capture.next_frame is None and capture.count == 124
assert data.action == old and len(rig.cbb_takes) == 0
before = set(bpy.data.actions)
with patch.object(takes, "add", side_effect=RuntimeError("test rollback")):
    try:
        capture.commit(ctx)
    except RuntimeError as exc:
        assert str(exc) == "test rollback"
    else:
        raise AssertionError("failed registration did not abort save")
assert set(bpy.data.actions) == before and not old.use_fake_user
assert data.action == old and getattr(data, "action_slot", None) == old_slot
baked = capture.commit(ctx)
assert data.action == baked and baked != old and scene.frame_current == 3
assert rig.cbb_takes[0].action == baked and tuple(baked.frame_range) == (1, 124)
assert all(len(c.keyframe_points) == 124 for c in action_curves(baked))
for i in range(124):
    scene.frame_set(i + 1)
    for name, expected in pose(i).items():
        actual = rig.pose.bones[name].matrix_basis
        assert max(abs(x - y) for a, b in zip(actual, expected)
                   for x, y in zip(a, b)) < 0.0001, (name, i, actual, expected)

passed = recording.Capture(rig, 1)
for i in [3, 5, 3]:
    passed.add(i, pose(15 if passed.count == 2 else i))
recorded = passed.commit(ctx)
assert passed.repeats == 1 and passed.gaps == 1
assert len(rig.cbb_takes) == 2 and baked.use_fake_user
assert all([p.co[0] for p in c.keyframe_points] == [4, 6] for c in action_curves(recorded))
scene.frame_set(4)
assert abs(root.location.x - 15) < 0.00001
assert old.use_fake_user and keys(old) == prior_keys
assert scene.render.fps == 30
takes.unregister()
print("CBB_RECORDING_PASS", bpy.app.version_string)
