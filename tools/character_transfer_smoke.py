from pathlib import Path
import sys, tempfile
from types import SimpleNamespace
import bpy, addon_utils
ROOT = Path(__file__).resolve().parents[1]
import runpy
import zipfile
from unittest.mock import patch
from contextlib import contextmanager
package = tempfile.TemporaryDirectory()
with zipfile.ZipFile(runpy.run_path(str(ROOT / 'tools/build_release.py'))["ARCHIVE"]) as archive:
    archive.extractall(package.name)
sys.path.insert(0, package.name)
from cascadeur_bridge.workspace import templates
work = tempfile.TemporaryDirectory()
templates.template_directory = lambda: Path(work.name) / "legacy"
addon_utils.enable("cascadeur_bridge", default_set=True)
from cascadeur_bridge.operators import fbx_transfer as fbx
from cascadeur_bridge.utils import file_handling
ctx = bpy.context
scene = ctx.scene
p = scene.cbb_fbx_settings
print("DEFAULTS", p.cbb_import_ignore_leaf_bones, p.cbb_export_leaf_bones, p.cbb_import_automatic_bone_orientation)
bpy.ops.object.armature_add()
rig = ctx.object
bpy.ops.object.mode_set(mode='EDIT')
bones = rig.data.edit_bones
bones[0].name = "root"
bones[0].use_deform = False
for name, deform, x in (("hips", True, 0), ("display", False, 2)):
    bone = bones.new(name)
    bone.head, bone.tail = (x, 0, 1), (x, 0, 2)
    bone.parent = bones["root"]
    bone.use_deform = deform
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.mesh.primitive_cube_add()
mesh = ctx.object
mesh.parent = rig
mesh.modifiers.new("Rig", "ARMATURE").object = rig
mesh.vertex_groups.new(name="hips").add(list(range(8)), 1, 'REPLACE')
rig.select_set(True)
ctx.view_layer.objects.active = rig
scene.frame_end = 8
hips = rig.pose.bones["hips"]
for i in (1, 8):
    root = rig.pose.bones["root"]
    root.location.x = i / 20
    root.rotation_quaternion = (1, 0, 0, 0.015 * i)
    root.rotation_quaternion.normalize()
    root.keyframe_insert("location", frame=i)
    root.keyframe_insert("rotation_quaternion", frame=i)
    hips.location.x = i / 10
    hips.keyframe_insert("location", frame=i)
scene.frame_set(1)
p.cbb_export_leaf_bones = p.cbb_import_ignore_leaf_bones = False
p.cbb_export_use_selection = True
p.cbb_export_bake_anim = True
p.cbb_export_use_all_actions = p.cbb_export_use_nla_strips = False
p.cbb_export_deform_only = True
path = file_handling.get_export_path()
fbx.export_fbx(path)
from cascadeur_bridge.workspace import character_transfer as ct
snapshot = (set(bpy.data.objects), set(bpy.data.actions), set(bpy.data.meshes), set(bpy.data.armatures),
            set(bpy.data.scenes), set(ctx.selected_objects), ctx.active_object, scene.frame_current)
def unchanged():
    assert snapshot == (set(bpy.data.objects), set(bpy.data.actions), set(bpy.data.meshes),
                        set(bpy.data.armatures), set(bpy.data.scenes), set(ctx.selected_objects),
                        ctx.active_object, scene.frame_current), "inspection leaked data or changed selection"

def inspect():
    temporary = file_handling.get_export_path()
    try:
        return ct.inspect(ctx, temporary)
    finally:
        Path(temporary).unlink(missing_ok=True)

p.cbb_export_use_selection = False
p.cbb_import_ignore_leaf_bones = True
p.cbb_export_leaf_bones = True
check = inspect()
print("CHECK",check.problem, list(check.exported))
assert not check.problem and set(check.exported) == {"root","hips"}
unchanged()

@contextmanager
def rejected(reason):
    try:
        yield
    except ValueError as exc:
        assert reason in str(exc), (reason, str(exc))
    else:
        raise AssertionError("Expected rejection: " + reason)


# Model export must restore the user's pose even when the exporter fails.
before_pose = ct.matrix_values(hips.matrix)
def fail_export(*args, **kwargs):
    assert rig.data.pose_position == "REST"
    raise ValueError("test export failure")

with patch.object(fbx, "export_fbx", fail_export), rejected("test export failure"):
    inspect()
assert rig.data.pose_position == "POSE" and ct.close(ct.matrix_values(hips.matrix), before_pose)
unchanged()

# A static object track is common on imported characters. Motion still blocks a pull.
rig.keyframe_insert("location", index=0, frame=1)
rig.keyframe_insert("location", index=0, frame=8)
assert not ct.unsafe(rig, check.exported)
rig.location.x = 0.1
rig.keyframe_insert("location", index=0, frame=8)
assert "object is animated" in ct.unsafe(rig, check.exported)
rig.keyframe_delete("location", index=0, frame=8)
rig.keyframe_delete("location", index=0, frame=1)
rig.location.x = 0
scene.frame_set(1)

assert p.cbb_export_leaf_bones and p.cbb_import_ignore_leaf_bones and not p.cbb_export_use_selection
assert bpy.ops.cbb.check_character() == {"FINISHED"}
assert bpy.ops.cbb.send_character.poll() and not bpy.ops.cbb.pull_take.poll()
assert not set(rig.data.bones.keys()).issubset(check.exported)
p.cbb_export_deform_only = False
assert "display" in inspect().exported
p.cbb_export_deform_only = True
mask = mesh.vertex_groups.new(name="mask")
mask.add([0], 1, "REPLACE")
assert not inspect().problem
weight = mesh.vertex_groups.new(name="display")
weight.add([0], 0.25, "REPLACE")
with rejected("display"):
    inspect()
mesh.vertex_groups.remove(weight)
constraint = hips.constraints.new("LIMIT_LOCATION")
assert "Constraints" in inspect().problem
with rejected("Constraints"):
    ct.apply_return(ctx, check, path)
hips.constraints.remove(constraint)
mesh.select_set(False)
with rejected("meshes"):
    inspect()
mesh.select_set(True)
ctx.view_layer.objects.active = mesh
with rejected("Target"):
    ct.apply_return(ctx, check, path)
ctx.view_layer.objects.active = rig
unchanged()
# Simulated connector replies exercise the actual Blender operators and real staged FBX.
send = SimpleNamespace(_check=check, one_way=False)
fbx.CBB_OT_send_character.consume(send, ctx, "SUCCESS")
assert not check.token and check.recovery
check = inspect()
send._check = check
reply = {"scene": "Character", "session": "a" * 32, "joints": sorted(check.exported)}
fbx.CBB_OT_send_character.consume(send, ctx, reply)
assert bpy.ops.cbb.pull_take.poll()
pull = SimpleNamespace(_check=check)
with rejected("changed"):
    fbx.CBB_OT_pull_take.consume(pull, ctx, dict(reply, session="different", files=[path]))
unchanged()
original = rig.animation_data.action
original_slot = getattr(rig.animation_data, "action_slot", None)
with patch.object(fbx.takes, "add", side_effect=ValueError("failed history")):
    with rejected("failed history"):
        ct.apply_return(ctx, check, path)
assert rig.animation_data.action == original and len(rig.cbb_takes) == 0
assert getattr(rig.animation_data, "action_slot", None) == original_slot
unchanged()
def sample():
    poses = []
    for frame in range(1, 9):
        scene.frame_set(frame)
        poses.extend(ct.matrix_values(rig.pose.bones[name].matrix) for name in ("hips", "root"))
    scene.frame_set(1)
    return poses

ref = sample()
for i in range(2):
    pull._binding = fbx.takes._binding(rig)
    with ctx.temp_override(window=ctx.window):
        fbx.CBB_OT_pull_take.consume(pull, ctx, dict(reply, files=[path]))
    assert len(rig.cbb_takes) == i + 1
    assert set(bpy.data.objects) == snapshot[0] and set(ctx.selected_objects) == snapshot[5]
    assert set(bpy.data.meshes) == snapshot[2] and set(bpy.data.armatures) == snapshot[3]
    assert rig.animation_data.action != original and original.use_fake_user
    actual = sample()
    err = max(abs(a - b) for m, n in zip(ref, actual) for a, b in zip(m, n))
    print("MAX_MATRIX_ERROR", err)
    assert err < ct.EPSILON
assert ctx.window_manager.cbb_show_takes
assert bpy.ops.cbb.compare_take(side="A") == {"FINISHED"}
assert bpy.ops.cbb.compare_take(side="CANCEL") == {"FINISHED"}
assert rig.animation_data.action == rig.cbb_takes[1].action
ct.clear()
assert not bpy.ops.cbb.pull_take.poll()

# Exercise operator dispatch without launching or modifying a running editor.
requests = []
def simulate(self, context, request, command):
    requests.append(command)
    try:
        if command == "temp_importer":
            assert request["import_method"] == "import_model"
            assert request["joints"] == reply["joints"]
            assert Path(request["file_path"]).is_file()
            self.consume(context, reply)
        else:
            assert request["session"] == reply["session"] and request["bake_animation"]
            assert request["export_method"] == "export_all_objects"
            self.consume(context, dict(reply, files=[path]))
        return {"FINISHED"}
    finally:
        self.finish(context)

with patch.object(fbx.OperatorBaseClass, "start_operator", lambda self, context: None), \
        patch.object(fbx.OperatorBaseClass, "begin", simulate):
    assert bpy.ops.cbb.send_character() == {"FINISHED"}
    assert bpy.ops.cbb.pull_take() == {"FINISHED"}
assert requests == ["temp_importer", "temp_exporter"] and len(rig.cbb_takes) == 3
assert not Path(path).exists()
from cascadeur_bridge.workspace import runtime
runtime.detach()
assert not bpy.ops.cbb.pull_take.poll()
print("CBB_CHARACTER_PASS", bpy.app.version_string)
