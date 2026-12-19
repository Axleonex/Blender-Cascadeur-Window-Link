"""Factory Blender smoke test for read-only scene channels with a simulated Cascadeur viewer."""
from pathlib import Path
import importlib.util
import json
import math
import sys
from types import SimpleNamespace

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

assert bpy.app.background and "--factory-startup" in sys.argv
src = Path(__file__).resolve().parents[1] / "src" / "cascadeur_bridge"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, src / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sync = load("scene_sync", "workspace/scene_sync.py")
channels = load("scene_channels", "csc_files/externals/scene_channels.py")
sync.register()
ctx = bpy.context
scene = ctx.scene
if scene.camera is None:
    bpy.ops.object.camera_add()
    scene.camera = ctx.object
original = scene.camera
scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
size = scene.render.resolution_x, scene.render.resolution_y
bpy.ops.mesh.primitive_cube_add()
prop = ctx.object
parent = bpy.data.objects.new("Moving reference", None)
scene.collection.objects.link(parent)
prop.parent = parent
prop.location = (1, 2, 3)
basis = prop.matrix_basis.copy()
scene.cbb_camera_source = "Shot"
scene.cbb_prop_source = "Ball"
scene.cbb_prop_target = prop
count = len(bpy.data.objects)


class Viewer:
    duplicate = False
    missing_lens = False

    def model_viewer(self):
        return self

    data_viewer = behaviour_viewer = model_viewer

    def get_objects(self, name):
        return [name, name] if self.duplicate else [name]

    def get_behaviour_by_name(self, obj, kind):
        return SimpleNamespace(is_null=lambda: kind not in ("Camera", "Node3d"),
                               obj=obj, kind=kind)

    def get_behaviour_data(self, owner, key):
        return SimpleNamespace(is_null=lambda: self.missing_lens and key == "focal_length",
                               obj=owner.obj, key=key)

    def get_data_value(self, data, frame):
        if data.key == "global_matrix":
            if data.obj == "Shot":
                m = Matrix.Translation((100 * frame, 0, 0)) @ Matrix.Rotation(math.pi / 2, 4, "Y")
            else:
                m = Matrix.Translation((25, 10 * frame, 50)) @ Matrix.Rotation(frame / 4, 4, "X")
                m @= Matrix.Diagonal((1.5, 2, 0.75, 1))
            return [list(row) for row in m]
        return dict(sensor_width=36, focal_length=50, aspect_ratio_width=16, aspect_ratio_height=9,
                    rotation_offset=[0, math.pi / 2, 0]).get(data.key)


viewer = Viewer()
# Reuse a real SpaceView3D in a simulated three-pane screen for background tests.
review = next(area for area in ctx.screen.areas if area.type == 'VIEW_3D')
space = review.spaces.active
initial = (space.camera, space.use_local_camera, space.region_3d.view_perspective)
host = SimpleNamespace(workspace={"cascadeur_bridge_workspace": True},
                       window=SimpleNamespace(screen=SimpleNamespace(areas=[review] * 3)),
                       scene=scene, window_manager=ctx.window_manager)
for connection in range(2):
    preview = sync.Preview(ctx)
    for f in (0, 1, 2):
        parent.location.x = f
        parent.rotation_euler[2] = f * .25
        ctx.view_layer.update()
        reply = channels.sample(viewer, f, preview.request)
        preview.apply(host, reply)
        ctx.view_layer.update()
        cam, = [ob for ob in scene.objects if ob.type == "CAMERA" and ob != original]
        assert space.camera == cam and space.use_local_camera
        assert cam.data.lens == 50 and cam.data.sensor_width == 36
        for x, z in [(0, 0), (.5, 0), (-.5, .5)]:
            q = world_to_camera_view(scene, cam, Vector((x, 10, z)))
            assert abs(q.x - (.5 + (x-f)*50/360)) < .0001, q
            assert abs(q.y - (.5 + z*50/360*16/9)) < .0001, q
        expected = (Matrix.Rotation(math.pi / 2, 4, "X") @
                    Matrix.Translation((.25, f*.1, .5)) @ Matrix.Rotation(f / 4, 4, "X") @
                    Matrix.Diagonal((1.5, 2, .75, 1)))
        assert max(abs(a-b) for u,v in zip(expected,prop.matrix_world) for a,b in zip(u,v)) < .0001
        assert scene.camera == original and size == (scene.render.resolution_x, scene.render.resolution_y)
    viewer.missing_lens = True
    preview.apply(ctx, channels.sample(viewer, f, preview.request))
    assert "lens" in ctx.window_manager.cbb_channels_status.lower()
    viewer.missing_lens = False
    packet = channels.sample(viewer, f, preview.request)
    packet["camera"].pop("sensor_width")
    preview.apply(ctx, packet)
    assert "lens" in ctx.window_manager.cbb_channels_status.lower()
    packet["camera"].update(offset=[0, 90, 0], focal_length=17.5,
                            aspect_ratio_width=35.0, aspect_ratio_height=19.6875)
    preview.apply(ctx, packet)
    assert cam.data.lens == 17.5 and cam.data.sensor_width == 35.0
    assert abs(cam.data.angle_x - math.pi / 2) < 1e-5
    assert abs(cam.data.angle_y - 1.024778962) < 1e-5
    viewer.duplicate = True
    preview.apply(ctx, channels.sample(viewer, f, preview.request))
    assert "ambiguous" in ctx.window_manager.cbb_channels_status.lower()
    viewer.duplicate = False
    preview.close()
    assert (space.camera, space.use_local_camera, space.region_3d.view_perspective) == initial
    assert prop.matrix_basis == basis and scene.camera == original
    assert len(bpy.data.objects) == count

# Re-pairing and scene changes must not erase an artist's edit.
preview = sync.Preview(ctx)
reply = channels.sample(viewer, 1, preview.request)
preview.apply(ctx, reply)
prop.location.x = 75
preview.close()
edited = basis.copy()
edited.translation.x = 75
assert prop.matrix_basis == edited, prop.matrix_basis
prop.matrix_basis = basis
scene.cbb_camera_source = ""
preview = sync.Preview(ctx)
preview.apply(ctx, reply)
reply["prop"]["id"] = "different_source"
preview.apply(ctx, reply)
assert "Re-pair" in ctx.window_manager.cbb_channels_status
preview.close()
assert prop.matrix_basis == basis
if "--real-sample" in sys.argv:
    # Optional JSON replies from a separate, disposable Cascadeur test session.
    fixture = json.loads((src.parents[1] / "tests/artifacts/camera_result.json").read_text(encoding="utf8"))
    assert "error" not in fixture, fixture.get("error")
    scene.cbb_camera_source = fixture["cameras"][0]
    scene.cbb_prop_source = "MeshObject(0)"
    preview = sync.Preview(ctx)
    for frame in ("0", "61", "123"):
        packet = fixture[frame]
        preview.apply(host, packet)
        ctx.view_layer.update()
        message = ctx.window_manager.cbb_channels_status
        assert message.startswith("Previewing") or message == "Camera aspect differs from render", message
        assert space.camera != original and space.use_local_camera and scene.camera == original
        assert space.camera.data.lens == 17.5 and space.camera.data.sensor_width == 35
        # Default Camera part specifies this vertical FOV and a +X line of sight.
        assert abs(space.camera.data.angle_y - 1.024778962) < 1e-5
        for y, z in ((0, 0), (.5, 0), (-.5, .5)):
            q = world_to_camera_view(scene, space.camera, Vector((10, y, z)))
            assert abs(q.x - (.5 - y / 20)) < 1e-5, q
            assert abs(q.y - (.5 + z / 20 * 16 / 9)) < 1e-5, q
        for kind, obj in (("camera", space.camera), ("prop", prop)):
            xs, ys, zs = [row[3] for row in packet[kind]["matrix"][:3]]
            assert (obj.matrix_world.translation - Vector((xs, -zs, ys)) * .01).length < .0001
    preview.close()
    assert len(bpy.data.objects) == count and prop.matrix_basis == basis
    print("CBB_REAL_CHANNELS_PASS")
sync.unregister()
print("CBB_SCENE_PASS")
