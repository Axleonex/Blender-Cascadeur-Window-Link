"""Persistent per-rig take history and one reversible action comparison."""
from dataclasses import dataclass
from datetime import datetime

import bpy
from bpy.app.handlers import persistent

from .. import addon_info


class CBB_Take(bpy.types.PropertyGroup):
    # Store the pointer on the target rig, so renaming either ID is safe.
    action: bpy.props.PointerProperty(type=bpy.types.Action)
    slot_handle: bpy.props.IntProperty()
    source: bpy.props.StringProperty()
    start: bpy.props.FloatProperty()
    end: bpy.props.FloatProperty()
    created: bpy.props.StringProperty()


def _binding(rig):
    data = rig.animation_data
    slot = getattr(data, "action_slot", None)
    return (data.action if data else None, slot.handle if slot else 0)


def _slot(action, handle):
    return next((slot for slot in getattr(action, "slots", ()) if slot.handle == handle), None)


def _take_handle(take):
    # Single-slot actions created by Blender's legacy file migration have no
    # saved take handle. Never guess between several possible destinations.
    slots = getattr(take.action, "slots", ())
    if not take.slot_handle and len(slots) == 1:
        return slots[0].handle
    return take.slot_handle


def available(take):
    if take.action is None:
        return False
    if not take.slot_handle and not hasattr(take.action, "slots"):
        return True
    return _slot(take.action, _take_handle(take)) is not None


def add(rig, action, source):
    """Record a take only once its caller has successfully bound the action."""
    bound, handle = _binding(rig)
    if not action or bound != action or (getattr(action, "slots", ()) and not handle):
        raise ValueError("Select an action and its matching slot before saving the take.")
    history = rig.cbb_takes
    old_a, old_b = rig.cbb_take_a, rig.cbb_take_b
    entry = history.add()
    try:
        entry.action = action
        entry.slot_handle = handle
        entry.source = source
        entry.start, entry.end = action.frame_range
        entry.created = datetime.now().astimezone().isoformat(timespec="seconds")
        rig.cbb_take_a = max(0, len(history) - 2)
        rig.cbb_take_b = len(history) - 1
    except Exception:
        history.remove(len(history) - 1)
        rig.cbb_take_a, rig.cbb_take_b = old_a, old_b
        raise


def _assign(rig, action, handle):
    slot = _slot(action, handle) if handle else None
    if handle and not slot:
        raise ValueError("The saved slot is missing. Pull this take again.")
    data = rig.animation_data_create()
    data.action = action
    if action and hasattr(data, "action_slot"):
        data.action_slot = slot
    rig.update_tag()


@dataclass
class _Comparison:
    rig: object
    scene: object
    window: object
    original: tuple
    preview: tuple
    side: str


_comparison = None


def active():
    return _comparison is not None


@persistent
def cancel(*_args):
    global _comparison
    state, _comparison = _comparison, None
    if state:
        try:
            # A manual action change belongs to the animator.
            if _binding(state.rig) == state.preview:
                _assign(state.rig, *state.original)
        except (ReferenceError, RuntimeError, ValueError, TypeError):
            addon_info.transfer_status = "Original take unavailable. Check the active action."


def _watch():
    state = _comparison
    if state:
        try:
            if (state.window.scene == state.scene
                    and state.window.view_layer.objects.active == state.rig
                    and state.rig.select_get(view_layer=state.window.view_layer)
                    and state.rig.mode == "OBJECT"
                    and not getattr(state.rig.animation_data, "use_tweak_mode", False)
                    and _binding(state.rig) == state.preview
                    and bpy.context.window_manager.cbb_sync_mode == "MANUAL"):
                return 0.1
        except ReferenceError:
            pass
        cancel()
    return None


def _problem(context):
    rig = context.active_object
    if not rig or rig.type != "ARMATURE" or rig.mode != "OBJECT" or not rig.select_get():
        return "Select an armature in Object Mode."
    if not getattr(rig, "is_editable", rig.library is None):
        return "Select an editable armature."
    if getattr(rig.animation_data, "use_tweak_mode", False):
        return "Exit NLA tweak mode first."
    if not addon_info.operation_completed or context.window_manager.cbb_sync_mode != "MANUAL":
        return "Use Manual sync after the transfer."
    if not rig.cbb_takes:
        return "Pull a take onto this armature first."
    return ""


class CBB_OT_compare_take(bpy.types.Operator):
    """Preview a take at the current frame, keep the preview or restore the previous action"""
    bl_idname = "cbb.compare_take"
    bl_label = "Compare Cascadeur Takes"
    bl_options = {"INTERNAL"}

    side: bpy.props.EnumProperty(items=[
        ("A", "A", "Preview take A"), ("B", "B", "Preview take B"),
        ("KEEP", "Keep", "Use the displayed take as this rig's action"),
        ("CANCEL", "Cancel", "Restore the action and slot from before comparison")],
        options={"HIDDEN", "SKIP_SAVE"})
    index: bpy.props.IntProperty(default=-1, options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        reason = _problem(context)
        if reason:
            cls.poll_message_set(reason)
        return not reason

    def execute(self, context):
        global _comparison
        rig = context.active_object
        if active() and (_comparison.rig != rig or _comparison.window != context.window
                         or _comparison.scene != context.scene or _watch() is None):
            cancel()
            return {"CANCELLED"}
        if self.side in {"KEEP", "CANCEL"}:
            if not active():
                return {"CANCELLED"}
            if self.side == "KEEP":
                old = _comparison.original[0]
                if old and not old.library:
                    old.use_fake_user = True
                _comparison = None
            else:
                cancel()
            return {"FINISHED"}
        field = "cbb_take_" + self.side.lower()
        index = self.index if self.index >= 0 else getattr(rig, field)
        if not 0 <= index < len(rig.cbb_takes) or not available(rig.cbb_takes[index]):
            self.report({"WARNING"}, "Missing take or slot. Choose another take.")
            return {"CANCELLED"}
        entry = rig.cbb_takes[index]
        before = _binding(rig)
        original = _comparison.original if active() else before
        try:
            _assign(rig, entry.action, _take_handle(entry))
            setattr(rig, field, index)
        except (RuntimeError, ValueError, TypeError) as exc:
            _assign(rig, *before)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _comparison = _Comparison(rig, context.scene, context.window, original, _binding(rig), self.side)
        if not bpy.app.timers.is_registered(_watch):
            bpy.app.timers.register(_watch, first_interval=0.1)
        return {"FINISHED"}


def _choices(layout, rig, side):
    for i in reversed(range(len(rig.cbb_takes))):
        take = rig.cbb_takes[i]
        row = layout.row()
        row.enabled = available(take)
        name = take.action.name if take.action else "Missing action"
        label = (f"{i+1}. {name} · {take.start:g}–{take.end:g} · "
                 f"{take.source} · {take.created[:16].replace('T', ' ')}")
        op = row.operator("cbb.compare_take", text=label)
        op.side, op.index = side, i


class CBB_MT_take_a(bpy.types.Menu):
    bl_label = "Choose Take A"

    def draw(self, context):
        _choices(self.layout, context.active_object, "A")


class CBB_MT_take_b(bpy.types.Menu):
    bl_label = "Choose Take B"

    def draw(self, context):
        _choices(self.layout, context.active_object, "B")


def menu(layout, context):
    if _problem(context):
        layout.operator("cbb.compare_take", text="Compare Takes").side = "A"
        return
    layout.menu("CBB_MT_take_a")
    if len(context.active_object.cbb_takes) > 1:
        layout.menu("CBB_MT_take_b")
    if active():
        layout.operator("cbb.compare_take", text="Keep Take").side = "KEEP"
        layout.operator("cbb.compare_take", text="Cancel Comparison").side = "CANCEL"


def draw(layout, context):
    box = layout.box()
    box.label(text="Compare Takes")
    problem = _problem(context)
    if problem:
        box.label(text=problem)
        return
    rig = context.active_object
    for side, index in (("A", rig.cbb_take_a), ("B", rig.cbb_take_b)):
        if side == "B" and len(rig.cbb_takes) == 1:
            box.label(text="Pull another take for B.")
            break
        entry = rig.cbb_takes[index] if 0 <= index < len(rig.cbb_takes) else None
        row = box.row(align=True)
        button = row.row(align=True)
        button.enabled = bool(entry and available(entry))
        button.operator("cbb.compare_take", text=side,
                        depress=bool(active() and _comparison.side == side)).side = side
        name = f"{index+1}. {entry.action.name}" if button.enabled else "Missing take"
        row.menu("CBB_MT_take_" + side.lower(), text=name)
    if active():
        row = box.row(align=True)
        row.operator("cbb.compare_take", text="Keep").side = "KEEP"
        row.operator("cbb.compare_take", text="Cancel").side = "CANCEL"


_classes = (CBB_Take, CBB_OT_compare_take, CBB_MT_take_a, CBB_MT_take_b)
_handlers = ("save_pre", "load_pre", "undo_pre", "redo_pre")


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    bpy.types.Object.cbb_takes = bpy.props.CollectionProperty(type=CBB_Take)
    bpy.types.Object.cbb_take_a = bpy.props.IntProperty(min=0, options={"HIDDEN"})
    bpy.types.Object.cbb_take_b = bpy.props.IntProperty(min=0, options={"HIDDEN"})
    for name in _handlers:
        getattr(bpy.app.handlers, name).append(cancel)


def unregister():
    cancel()
    if bpy.app.timers.is_registered(_watch):
        bpy.app.timers.unregister(_watch)
    for name in _handlers:
        getattr(bpy.app.handlers, name).remove(cancel)
    del bpy.types.Object.cbb_take_a, bpy.types.Object.cbb_take_b, bpy.types.Object.cbb_takes
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
