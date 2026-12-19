"""Local viewport camera and temporary world-space prop preview during Live Sync."""
import math

import bpy
from mathutils import Matrix, Vector


def _world(packet, scale):
    mat = Matrix(packet["matrix"])
    if (len(mat) != 4 or len(mat[0]) != 4 or
            not all(math.isfinite(v) for row in mat for v in row) or
            (mat[3] - Vector((0, 0, 0, 1))).length > 1e-5):
        raise ValueError("Invalid world transform")
    mat.translation *= scale
    return Matrix.Rotation(math.pi / 2, 4, "X") @ mat


def _prop_target(_, obj):
    return obj.type in {"MESH", "EMPTY"} and obj.library is None


def _prop_basis(obj, world):
    if (not _prop_target(None, obj) or obj.mode != 'OBJECT' or obj.constraints or
            obj.animation_data or obj.rigid_body or obj.parent_type != "OBJECT"):
        raise ValueError("Pair a static local mesh or empty")
    if (obj.delta_location.length or any(obj.delta_rotation_euler) or
            tuple(obj.delta_rotation_quaternion) != (1, 0, 0, 0) or tuple(obj.delta_scale) != (1, 1, 1)):
        raise ValueError("Use a prop without delta transforms")
    if obj.parent:
        world = (obj.parent.matrix_world @ obj.matrix_parent_inverse).inverted() @ world
    if not world.to_3x3().normalized().is_orthogonal or world.determinant() <= 0:
        raise ValueError("Unsupported prop shear or reflection")
    return world


class Preview:
    def __init__(self, context):
        scene = context.scene
        self.request = {}
        self.ids = {}
        self.camera = self.view = self.original = self.applied = None
        self.prop = getattr(scene, "cbb_prop_target", None)
        if getattr(scene, "cbb_camera_source", "").strip():
            self.request["camera"] = scene.cbb_camera_source.strip()
        if self.prop and scene.cbb_prop_source.strip():
            self.request["prop"] = scene.cbb_prop_source.strip()
        self.wm = context.window_manager
        if self.request:
            scale = scene.cbb_fbx_settings.cbb_export_global_scale if hasattr(scene, "cbb_fbx_settings") else 1
            self.scale = 0.01 / (scale * scene.unit_settings.scale_length)
            self.wm.cbb_channels_status = "Waiting for scene channels"

    def apply(self, context, response):
        if not self.request:
            return
        if isinstance(response, dict) and "error" in response:
            self.wm.cbb_channels_status = str(response["error"])
            return
        errors = []
        for kind in self.request:
            try:
                packet = (response or {}).get(kind)
                if not packet:
                    raise ValueError("Update connector for " + kind)
                if "error" in packet:
                    raise ValueError(packet["error"])
                if self.ids.setdefault(kind, packet["id"]) != packet["id"]:
                    raise ValueError("Re-pair the changed " + kind)
                world = _world(packet, self.scale)
                if kind == "camera":
                    self._camera(context, packet, world)
                else:
                    self._prop(context, world)
            except (AttributeError, ReferenceError, ValueError, TypeError, KeyError, RuntimeError,
                    ArithmeticError) as exc:
                errors.append(str(exc))
        self.wm.cbb_channels_status = " / ".join(errors) or "Previewing " + " and ".join(self.request)

    def _prop(self, context, world):
        obj = self.prop
        if context.scene.objects.get(obj.name) != obj or obj != context.scene.cbb_prop_target:
            raise ValueError("Prop target changed")
        if self.applied and any(tuple(getattr(obj, k)) != v for k, v in self.applied.items()):
            raise ValueError("Prop edited. Stop preview to re-pair")
        basis = _prop_basis(obj, world)
        if self.original is None:
            # A matrix decomposition alone loses Euler windings and signed scales.
            self.original = {k: tuple(getattr(obj, k)) for k in
                             ("location", "rotation_euler", "rotation_quaternion", "rotation_axis_angle", "scale")}
        obj.matrix_basis = basis
        self.applied = {k: tuple(getattr(obj, k)) for k in self.original}

    def _camera(self, context, packet, world):
        # Cascadeur's standard camera points along local +X with +Y up.
        offset = Vector(packet.get("offset", (0, math.pi / 2, 0)))
        standard_degrees = (offset - Vector((0, 90, 0))).length <= 0.002
        if not standard_degrees and (offset - Vector((0, math.pi / 2, 0))).length > 0.002:
            raise ValueError("Unsupported camera rotation offset")
        world = world.normalized() @ Matrix.Rotation(-math.pi / 2, 4, "Y")
        if not world.to_3x3().is_orthogonal or world.determinant() <= 0:
            raise ValueError("Unsupported camera shear or reflection")
        if self.camera is None:
            data = bpy.data.cameras.new("Cascadeur Preview")
            self.camera = bpy.data.objects.new("Cascadeur Preview", data)
            self.camera.hide_render = self.camera.hide_select = True
            context.scene.collection.objects.link(self.camera)
        self.camera.matrix_world = world
        data = self.camera.data
        lens = packet.get("focal_length")
        sensor = packet.get("sensor_width")
        width, height = packet.get("aspect_ratio_width"), packet.get("aspect_ratio_height")
        # The stock Cascadeur 2026.2.2 Camera part leaves sensor_width unbound.
        # Its two aspect fields directly reference the 35 x 19.6875 mm sensor
        # nodes. Never interpret arbitrary ratios like 16:9 as millimetres.
        if not sensor and standard_degrees and (width, height) == (35, 19.6875):
            sensor = width
        if not lens or not sensor:
            raise ValueError("Camera lens unavailable")
        data.sensor_fit = 'HORIZONTAL'
        data.sensor_width = sensor
        if width and height:
            data.sensor_height = sensor * height / width
        data.lens = lens
        self._use_review_view(context)
        render = context.scene.render
        ratio = render.resolution_x * render.pixel_aspect_x / (render.resolution_y * render.pixel_aspect_y)
        if width and height and abs(width / height - ratio) > 0.001:
            raise ValueError("Camera aspect differs from render")

    def _use_review_view(self, context):
        if self.view or not context.workspace or not context.workspace.get("cascadeur_bridge_workspace"):
            return
        areas = [a for a in context.window.screen.areas if a.type == 'VIEW_3D']
        if len(areas) != 3:
            return
        space = max(areas, key=lambda a: a.y).spaces.active
        r = space.region_3d
        self.view = (space, space.use_local_camera, space.camera, r.view_perspective,
                     space.lock_camera, r.view_location.copy(), r.view_rotation.copy(), r.view_distance)
        space.use_local_camera = True
        space.lock_camera = False
        space.camera = self.camera
        r.view_perspective = 'CAMERA'

    def close(self):
        if self.view:
            space, local, camera, perspective, lock, location, rotation, distance = self.view
            self.view = None
            try:
                if space.camera == self.camera:
                    space.camera = camera
                    space.use_local_camera = local
                    space.lock_camera = lock
                    r = space.region_3d
                    r.view_perspective = perspective
                    r.view_location, r.view_rotation, r.view_distance = location, rotation, distance
            except ReferenceError:
                pass
        if self.camera is not None:
            try:
                data = self.camera.data
                bpy.data.objects.remove(self.camera, do_unlink=True)
                if data.users == 0:
                    bpy.data.cameras.remove(data)
            except ReferenceError:
                pass
            self.camera = None
        if self.original is not None:
            try:
                if self.applied:
                    for key, original in self.original.items():
                        current = tuple(getattr(self.prop, key))
                        applied = self.applied[key]
                        setattr(self.prop, key, tuple(
                            old if now == preview else now
                            for old, now, preview in zip(original, current, applied)))
            except ReferenceError:
                pass
            self.original = self.applied = None
        if self.request:
            self.wm.cbb_channels_status = ""


def draw(box, context):
    wm = context.window_manager
    col = box.column(align=True)
    col.enabled = wm.cbb_sync_mode != "LIVE"
    col.label(text="Optional Live Sync channels")
    col.prop(context.scene, "cbb_camera_source")
    col.prop(context.scene, "cbb_prop_source")
    col.prop(context.scene, "cbb_prop_target")
    if bool(context.scene.cbb_prop_source.strip()) != bool(context.scene.cbb_prop_target):
        box.label(text="Set both prop fields to pair")
    if wm.cbb_channels_status:
        for message in wm.cbb_channels_status.split(" / "):
            box.label(text=message)


def register():
    scene = bpy.types.Scene
    scene.cbb_camera_source = bpy.props.StringProperty(
        name="Camera", description="Exact Cascadeur camera name for the upper review view. Leave blank to skip")
    scene.cbb_prop_source = bpy.props.StringProperty(
        name="Prop", description="Exact Cascadeur object name. Send a reference mesh using Selected Objects first")
    scene.cbb_prop_target = bpy.props.PointerProperty(
        name="Preview on", type=bpy.types.Object, poll=_prop_target,
        description="Temporary target for incoming motion. Use an unanimated mesh or empty")
    bpy.types.WindowManager.cbb_channels_status = bpy.props.StringProperty(options={"SKIP_SAVE"})


def unregister():
    del bpy.types.WindowManager.cbb_channels_status
    del bpy.types.Scene.cbb_prop_target
    del bpy.types.Scene.cbb_prop_source
    del bpy.types.Scene.cbb_camera_source
