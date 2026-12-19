"""Buffer acknowledged poses and publish the result as a single independent take."""
import math


# Bound both the pose buffer and the number of generated animation keys.
MAX_JOINT_SAMPLES = 250_000
MAX_FRAME = 1_048_574


class Capture:
    """One recording pass or sequential, inclusive range of Cascadeur frames."""

    def __init__(self, rig, offset, start=None, end=None):
        self.rig, self.offset = rig, offset
        self.start, self.end = start, end
        self.repeats = 0
        self._names = set(rig.pose.bones.keys())
        self._samples = {}
        self._committed = False
        if not self._names or type(offset) is not int:
            raise ValueError("Recording requires a rig and a whole frame offset.")
        if start is not None or end is not None:
            self._validate_frame(start)
            self._validate_frame(end)
            if end < start:
                raise ValueError("The last frame must follow or equal the first.")
            self._check_capacity(end - start + 1)

    def _validate_frame(self, frame):
        if (type(frame) is not int or not 0 <= frame <= MAX_FRAME
                or abs(frame + self.offset) > MAX_FRAME):
            raise ValueError("Recording frame or its offset is out of range.")

    def _check_capacity(self, count):
        if count * len(self._names) > MAX_JOINT_SAMPLES:
            raise ValueError("Recording limit reached. Use a shorter range.")

    @property
    def count(self):
        return len(self._samples)

    @property
    def gaps(self):
        if not self._samples:
            return 0
        return max(self._samples) - min(self._samples) + 1 - self.count

    @property
    def next_frame(self):
        if self.start is not None and self.start + self.count <= self.end:
            return self.start + self.count
        return None

    def add(self, source_frame, matrices):
        if self._committed:
            raise ValueError("Recording is already saved.")
        self._validate_frame(source_frame)
        if self.start is not None and source_frame != self.next_frame:
            raise ValueError("Unexpected bake frame. The range was not saved.")
        repeated = source_frame in self._samples
        self._check_capacity(self.count + (not repeated))
        if matrices.keys() != self._names:
            raise ValueError("Recording does not match the receiving rig.")
        for name, matrix in matrices.items():
            if len(matrix) != 4 or any(len(row) != 4 or not all(map(math.isfinite, row))
                                       for row in matrix):
                raise ValueError("Invalid recording transform for " + name)
        self._samples[source_frame] = {n: m.copy() for n, m in matrices.items()}
        self.repeats += int(repeated)

    def commit(self, context):
        if self._committed or not self.count or self.next_frame is not None:
            raise ValueError("No complete unsaved recording.")
        import bpy
        from . import takes

        rig = self.rig
        if (context.active_object != rig or rig.mode != "OBJECT" or not rig.select_get()
                or set(rig.pose.bones.keys()) != self._names):
            raise ValueError("Select the original, unchanged recording rig.")
        if rig.animation_data and rig.animation_data.use_tweak_mode:
            raise ValueError("Exit NLA tweak mode before saving a take.")
        label = "Cascadeur Bake" if self.start is not None else "Cascadeur Recording"
        action = bpy.data.actions.new(label)
        try:
            # Build every curve before exposing the action to the scene.
            slot = self._write_curves(action)
            self._assign(action, slot, label, takes)
        except Exception:
            bpy.data.actions.remove(action)
            raise
        self._committed = True
        return action

    def _assign(self, action, slot, label, takes):
        rig = self.rig
        created = rig.animation_data is None
        data = rig.animation_data_create()
        old, old_slot = data.action, getattr(data, "action_slot", None)
        old_fake = old.use_fake_user if old else False
        try:
            if old and not old.library:
                old.use_fake_user = True
            action.use_fake_user = True
            data.action = action
            if slot is not None:
                data.action_slot = slot
            takes.add(rig, action, label)
        except Exception:
            if created:
                rig.animation_data_clear()
            else:
                data.action = old
                if old and hasattr(data, "action_slot"):
                    data.action_slot = old_slot
                if old and not old.library:
                    old.use_fake_user = old_fake
            raise

    def _write_curves(self, action):
        slot = None
        if hasattr(action, "slots"):
            slot = action.slots.new("OBJECT", self.rig.name)
            strip = action.layers.new("Capture").strips.new(type="KEYFRAME")
            curves = strip.channelbags.new(slot).fcurves
        else:
            curves = action.fcurves
        frames = sorted(self._samples)
        for bone in self.rig.pose.bones:
            previous = None
            channels = {}
            for source in frames:
                loc, quat, scale = self._samples[source][bone.name].decompose()
                if bone.rotation_mode == "QUATERNION":
                    if previous is not None and quat.dot(previous) < 0:
                        quat.negate()
                    rotation, previous = ("rotation_quaternion", quat), quat
                elif bone.rotation_mode == "AXIS_ANGLE":
                    axis, angle = quat.to_axis_angle()
                    rotation = ("rotation_axis_angle", (angle, *axis))
                else:
                    euler = (quat.to_euler(bone.rotation_mode, previous) if previous is not None
                             else quat.to_euler(bone.rotation_mode))
                    rotation, previous = ("rotation_euler", euler), euler
                for prop, values in (("location", loc), rotation, ("scale", scale)):
                    for index, value in enumerate(values):
                        channels.setdefault((prop, index), []).extend((source + self.offset, value))
            for (prop, index), coordinates in channels.items():
                curve = curves.new(bone.path_from_id(prop), index=index)
                curve.keyframe_points.add(self.count)
                curve.keyframe_points.foreach_set("co", coordinates)
                for point in curve.keyframe_points:
                    point.interpolation = "LINEAR"
                curve.update()
        return slot
