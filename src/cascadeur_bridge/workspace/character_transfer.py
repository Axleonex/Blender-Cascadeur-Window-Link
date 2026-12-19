"""Session-only character handoff. The comparison helpers also run outside Blender."""
from contextlib import contextmanager
from dataclasses import dataclass
from math import isfinite

# FBX axes round-trip through single precision. Compare absolute Blender units.
EPSILON = 0.0001


def matrix_values(matrix):
    return tuple(float(n) for row in matrix for n in row)


def close(left, right):
    return len(left) == len(right) and all(
        isfinite(x) and isfinite(y) and abs(x - y) <= EPSILON
        for x, y in zip(left, right))


def skeleton(rig):
    return {b.name: (b.parent.name if b.parent else None, matrix_values(b.matrix_local))
            for b in rig.data.bones}


def same_rest(left, right, world):
    if world is None:
        return close(left, right)
    # FBX armatures may store joint offsets in centimetres. Measure position
    # drift in Blender world units while keeping the basis tolerance fixed.
    for axis in range(3):
        indices = (axis, axis + 4, axis + 8)
        # Up to 0.00024 component drift measured on FBX helper joints.
        if not sum((left[i] - right[i]) ** 2 for i in indices) <= 0.0004 ** 2:
            return False
    delta = [left[i] - right[i] for i in (3, 7, 11)]
    drift = [sum(world[4 * row + i] * delta[i] for i in range(3)) for row in range(3)]
    return sum(value * value for value in drift) <= EPSILON ** 2


def difference(expected, actual, world=None):
    for name, (parent, rest) in expected.items():
        if name not in actual:
            return f"Missing joint {name}."
        other, matrix = actual[name]
        if parent != other:
            return f"{name} has a different parent."
        if not same_rest(rest, matrix, world):
            return f"{name} has a different rest pose."
    extra = actual.keys() - expected.keys()
    return f"Unexpected joint {min(extra)}." if extra else ""


def same_transfer_target(sent, returned):
    token, tree = sent
    return bool(token and token == returned[0] and tree and tree == returned[1])


def lost_weight(mesh, omitted):
    """Look at vertices only when a group could reference an omitted joint."""
    candidates = {group.index: group.name for group in mesh.vertex_groups if group.name in omitted}
    if not candidates:
        return None
    for vertex in mesh.data.vertices:
        for influence in vertex.groups:
            if influence.group in candidates and influence.weight > 0:
                return candidates[influence.group]
    return None


def single_selectable_rig(context):
    """Stop as soon as the selection would be ambiguous."""
    rigs = (obj for obj in context.selectable_objects if obj.type == "ARMATURE")
    first = next(rigs, None)
    return first if next(rigs, None) is None else None


def selected(context):
    rig = context.active_object
    if context.mode != "OBJECT" or not rig or rig.type != "ARMATURE":
        raise ValueError("Select the armature last in Object Mode.")
    objects = context.selected_objects
    if rig not in objects:
        raise ValueError("Select the armature last in Object Mode.")
    if not getattr(rig, "is_editable", rig.library is None) or not rig.data.bones:
        raise ValueError("Select an editable rig with bones.")
    meshes = [o for o in objects if o != rig]
    for obj in meshes:
        mods = [m for m in obj.modifiers if m.type == "ARMATURE" and m.show_viewport]
        if obj.type != "MESH" or len(mods) != 1 or mods[0].object != rig:
            raise ValueError(f"{obj.name} must use only {rig.name}. Check the selection.")
    if not meshes:
        raise ValueError("Select bound meshes too. For animation alone use Send in Transfer Options.")
    return rig, meshes


def constant_channel(curve):
    # Cascadeur bakes static object transforms on every frame, including scale.
    points = curve.keyframe_points
    if not points or curve.modifiers or curve.sampled_points:
        return False
    value = points[0].co.y
    previous = None
    for point in points:
        if not isfinite(point.co.y) or point.co.y != value:
            return False
        if previous is not None and previous.interpolation == "BEZIER":
            if previous.handle_right.y != value or point.handle_left.y != value:
                return False
        previous = point
    return True


def unsafe(rig, exported):
    data = rig.animation_data
    if rig.constraints or any(b.constraints for b in rig.pose.bones):
        return "Constraints can override this take."
    if any(d and d.drivers for d in (data, rig.data.animation_data)):
        return "Drivers can override this take."
    if data and data.action:
        from ..operators.fbx_transfer import action_curves
        transforms = {"location", "scale", "rotation_quaternion", "rotation_euler", "rotation_axis_angle"}
        if any(not curve.mute and curve.data_path.removeprefix("delta_") in transforms
               and not constant_channel(curve) for curve in action_curves(data.action)):
            return "The rig object is animated. Use a joint for root motion."
    if data and (data.use_tweak_mode or any(not t.mute for t in data.nla_tracks)
                 or data.action_blend_type not in {"REPLACE", "COMBINE"} or data.action_influence != 1):
        return "Exit NLA editing and disable action blending."
    if rig.parent or rig.data.pose_position != 'POSE':
        return "Use an unparented rig in Pose Position."
    for b in rig.pose.bones:
        if b.name in exported:
            if b.rotation_mode != "QUATERNION" or not b.bone.use_inherit_rotation or (
                    b.bone.inherit_scale != "FULL" or not b.bone.use_local_location):
                return f"{b.name} needs standard quaternion transforms."
        elif b.bone.use_deform or any(c.name in exported for c in b.children):
            return f"Required joint {b.name} is absent."
    return ""


def settings(context):
    p = context.scene.cbb_fbx_settings
    ignored = {"cbb_export_object_types", "cbb_import_methods", "cbb_export_methods",
               "cbb_export_use_selection", "cbb_export_use_nla_strips", "cbb_export_use_all_actions",
               "cbb_export_leaf_bones", "cbb_export_bake_anim", "cbb_import_ignore_leaf_bones",
               "cbb_import_use_anim", "cbb_csc_bake_animation", "cbb_csc_import_selected"}
    return tuple((k, getattr(p, k)) for k in sorted(p.bl_rna.properties.keys())
                 if k.startswith(("cbb_import_", "cbb_export_", "cbb_csc_")) and k not in ignored)


@dataclass
class Check:
    rig: object
    scene: object
    window: object
    meshes: tuple
    original: dict
    exported: dict
    world: tuple
    options: tuple
    problem: str
    token: str = ""
    destination: str = ""
    notice: str = ""
    recovery: bool = False

    def current(self, context):
        try:
            return (self.window == context.window and self.scene == context.scene
                    and self.rig == context.active_object and self.rig.select_get()
                    and self.rig.mode == 'OBJECT' and getattr(self.rig, "is_editable", self.rig.library is None))
        except (ReferenceError, RuntimeError):
            return False

    def validate(self, context):
        if not self.current(context) or settings(context) != self.options:
            raise ValueError("Target or settings changed. Check Character again.")
        reason = difference(self.original, skeleton(self.rig))
        if not close(self.world, matrix_values(self.rig.matrix_world)):
            reason = "The original rig moved or changed scale."
        if reason:
            raise ValueError(reason + " Check Character again.")


# Never persist a connector identity in a .blend file.
last = None


def clear(*_):
    global last
    last = None


def active(context):
    return last if last and last.current(context) else None


@contextmanager
def imported(path, animation):
    """Inspect a staged file in a disposable scene. Keep only a committed take."""
    import bpy
    from ..operators.fbx_transfer import _import_fbx, retime_action
    ctx = bpy.context
    scene = ctx.scene
    p = scene.cbb_fbx_settings
    frame, subframe = scene.frame_current, scene.frame_subframe
    pools = [getattr(bpy.data, k) for k in (
        "objects", "collections", "armatures", "meshes", "curves", "cameras",
        "lights", "shape_keys", "materials", "textures", "images", "actions")]
    before = [set(pool) for pool in pools]
    keep = set()
    stage = bpy.data.scenes.new("BlendCas inspection")
    window, layer = ctx.window, ctx.view_layer
    stage.unit_settings.system = scene.unit_settings.system
    stage.unit_settings.scale_length = scene.unit_settings.scale_length
    try:
        # FBX uses nested mode switches that require the window's actual scene.
        try:
            window.scene = stage
            objects = _import_fbx(path, p, animation)
            if animation:
                ratio = (scene.render.fps / scene.render.fps_base) / (
                    stage.render.fps / stage.render.fps_base)
                if abs(ratio - 1) > 1e-7:
                    for action in set(bpy.data.actions) - before[-1]:
                        retime_action(action, ratio, p.cbb_import_anim_offset)
        finally:
            window.scene = scene
            window.view_layer = layer
        yield objects, keep
    finally:
        bpy.data.scenes.remove(stage)
        for pool, old in zip(pools, before):
            for block in set(pool) - old - keep:
                if block.users <= int(block.use_fake_user):
                    pool.remove(block)
        if (scene.frame_current, scene.frame_subframe) != (frame, subframe):
            scene.frame_set(frame, subframe=subframe)


def inspect(context, path):
    from ..operators.fbx_transfer import export_fbx
    rig, meshes = selected(context)
    original = skeleton(rig)
    # An unweighted joint can get its bind orientation from the current pose
    # in Cascadeur. Always send the model at rest, even on an animated frame.
    pose = rig.data.pose_position
    try:
        rig.data.pose_position = "REST"
        context.view_layer.update()
        export_fbx(path, character=True)
    finally:
        rig.data.pose_position = pose
        context.view_layer.update()
    with imported(path, False) as (objects, _):
        rigs = [obj for obj in objects if obj.type == 'ARMATURE']
        skins = [obj for obj in objects if obj.type == 'MESH']
        if len(rigs) != 1 or len(skins) != len(meshes) or any(
                obj.find_armature() != rigs[0] for obj in skins):
            raise ValueError("FBX must contain one rig and all selected bound meshes.")
        exported = skeleton(rigs[0])
        world = matrix_values(rig.matrix_world)
        aligned = close(world, matrix_values(rigs[0].matrix_world))
    if not exported:
        raise ValueError("No joints survived export. Check Only Deform Bones.")
    omitted = original.keys() - exported.keys()
    if omitted:
        for obj in meshes:
            missing = lost_weight(obj, omitted)
            if missing:
                raise ValueError(f"{obj.name} uses missing joint {missing}. Check Only Deform Bones.")
    expected = {k: v for k, v in original.items() if k in exported}
    problem = difference(expected, exported, world) or unsafe(rig, exported)
    if sum(parent is None for parent, _ in exported.values()) != 1:
        problem = "Direct return needs a single root joint."
    if not aligned:
        problem = "FBX changes the armature transform."
    return Check(rig, context.scene, context.window, tuple(meshes), original,
                 exported, world, settings(context), problem)


def validate_channels(source, curves):
    """Only full, directly playable bone channels. Never guess at object motion."""
    expected = {}
    for bone in source.pose.bones:
        for prop, count in (("location", 3), ("rotation_quaternion", 4), ("scale", 3)):
            expected[bone.path_from_id(prop)] = set(range(count))
    for curve in curves:
        key = curve.data_path
        if key in expected and curve.array_index in expected[key]:
            expected[key].remove(curve.array_index)
        elif key in ("location", "rotation_quaternion", "rotation_euler", "scale"):
            if not constant_channel(curve):
                raise ValueError("Moving armature object. Use a joint for root motion.")
            # Static FBX object transforms belong to the imported object, not the rig.
            curve.mute = True
        else:
            raise ValueError(f"Unsupported animation channel {key}.")
    if not expected or any(expected.values()):
        raise ValueError("Incomplete bone animation. Export baked joint transforms.")


def apply_return(context, check, path):
    from ..operators import fbx_transfer as fbx
    from . import takes
    check.validate(context)
    rig = check.rig
    issue = unsafe(rig, check.exported)
    if issue or check.problem:
        raise ValueError(issue or check.problem)
    with imported(path, True) as (objects, keep):
        rigs = [obj for obj in objects if obj.type == 'ARMATURE']
        if len(rigs) != 1 or not rigs[0].animation_data or not rigs[0].animation_data.action:
            raise ValueError("Expected one animated armature.")
        source = rigs[0]
        issue = difference(check.exported, skeleton(source), check.world)
        if issue:
            raise ValueError(issue)
        # Inspect the actual first returned sample, not the importer’s default pose.
        stage = source.users_scene[0]
        stage.frame_set(int(source.animation_data.action.frame_range[0]))
        if source.parent or not close(check.world, matrix_values(source.matrix_world)):
            raise ValueError("Returned armature origin or scale changed.")
        incoming = source.animation_data.action
        if len(getattr(incoming, "slots", ())) > 1:
            raise ValueError("The returned action has multiple slots.")
        validate_channels(source, fbx.action_curves(incoming))
        check.validate(context)
        created = rig.animation_data is None
        data = rig.animation_data_create()
        old, slot = data.action, getattr(data, "action_slot", None)
        fake = old and old.use_fake_user
        label = fbx.action_name_from_file(path)
        try:
            fbx.apply_action(rig, incoming, label, getattr(source.animation_data, "action_slot", None))
            takes.add(rig, incoming, label)
            keep.add(incoming)
        except Exception:
            if created:
                rig.animation_data_clear()
            else:
                data.action = old
                if old and hasattr(data, "action_slot"):
                    data.action_slot = slot
                if old and not old.library:
                    old.use_fake_user = fake
            raise
    start, end = incoming.frame_range
    check.notice = f"{incoming.name} · frames {start:g}–{end:g}"
    check.recovery = False
