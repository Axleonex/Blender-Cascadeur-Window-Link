import sys
import time
import bpy

from ..workspace import runtime
from ..workspace.window_dock import NativeWindows
from ..utils.csc_handling import CascadeurHandler

_window_items = []


def window_items(self, context):
    global _window_items
    try:
        candidates = NativeWindows().cascadeur_windows(
            CascadeurHandler().csc_exe_path_addon_preference)
        _window_items = [(str(h), title, "Use this Cascadeur window") for h, title in candidates]
    except Exception:
        _window_items = []
    return _window_items or [("NONE", "No Cascadeur main window found", "Start Cascadeur first")]


class CBB_OT_open_workspace(bpy.types.Operator):
    """Open Cascadeur in its own workspace tab and keep your current layout intact"""
    bl_idname = "cbb.open_workspace"
    bl_label = "Open Cascadeur Workspace"
    _timer = None
    _deadline = 0

    @classmethod
    def poll(cls, context):
        if not context.window:
            cls.poll_message_set("Open a Blender window to add a workspace tab")
        return bool(context.window)

    def execute(self, context):
        try:
            runtime.create_workspace(context)
            # A session hidden behind Main is absent from the visible-window
            # search. Returning to its tab must not start a second application.
            session = runtime.SESSION
            if session and session.native.valid(session.snapshot):
                if session.window_pointer != context.window.as_pointer():
                    self.report({"INFO"}, "Cascadeur is attached to another Blender window. Detach there first.")
                return {"FINISHED"}
            if sys.platform != "win32":
                self.report({"INFO"}, "Workspace created. Live window docking requires Windows.")
                return {"FINISHED"}
            handler = CascadeurHandler()
            if not handler.is_csc_exe_path_valid:
                self.report({"WARNING"}, "Set the Cascadeur executable in add-on preferences, then attach.")
                return {"FINISHED"}
            native = NativeWindows()
            candidates = native.cascadeur_windows(handler.csc_exe_path_addon_preference)
            if len(candidates) == 1:
                runtime.attach(context, candidates[0][0])
                return {"FINISHED"}
            if len(candidates) > 1:
                self.report({"INFO"}, "Choose a main window with Attach Window.")
                return {"FINISHED"}
            handler.start_cascadeur()
            self._deadline = time.monotonic() + 60
            self._timer = context.window_manager.event_timer_add(0.25, window=context.window)
            context.window_manager.modal_handler_add(self)
            runtime.LAST_STATUS = "Waiting for Cascadeur to open..."
            return {"RUNNING_MODAL"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

    def finish(self, context):
        if self._timer:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None

    def cancel(self, context):
        self.finish(context)

    def modal(self, context, event):
        if event.type == "ESC" or time.monotonic() > self._deadline:
            self.finish(context)
            runtime.LAST_STATUS = "Attach Cascadeur when its main window is ready."
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        if not runtime.is_workspace(context.window.workspace):
            self.finish(context)
            return {"CANCELLED"}
        try:
            candidates = NativeWindows().cascadeur_windows(
                CascadeurHandler().csc_exe_path_addon_preference)
            if len(candidates) == 1:
                self.finish(context)
                runtime.attach(context, candidates[0][0])
                return {"FINISHED"}
        except Exception as exc:
            self.finish(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"PASS_THROUGH"}


class CBB_OT_attach_workspace(bpy.types.Operator):
    """Connect the selected Cascadeur window using the current display mode"""
    bl_idname = "cbb.attach_workspace"
    bl_label = "Attach Window"
    window_handle: bpy.props.EnumProperty(name="Cascadeur window", items=window_items)

    def invoke(self, context, event):
        items = window_items(self, context)
        if len(items) == 1 and items[0][0] != "NONE":
            self.window_handle = items[0][0]
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(self, width=430)

    def draw(self, context):
        self.layout.prop(self, "window_handle")

    def execute(self, context):
        try:
            handle = self.window_handle
            runtime.attach(context, int(handle) if handle and handle != "NONE" else None)
            self.report({"INFO"}, runtime.LAST_STATUS)
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class CBB_OT_detach_workspace(bpy.types.Operator):
    """Restore Cascadeur's normal desktop window without closing its scene"""
    bl_idname = "cbb.detach_workspace"
    bl_label = "Detach Cascadeur"

    def execute(self, context):
        try:
            runtime.detach()
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class CBB_OT_return_camera(bpy.types.Operator):
    """Return to the previous Blender workspace and its active scene camera"""
    bl_idname = "cbb.return_camera"
    bl_label = "Back to Blender Camera"

    def execute(self, context):
        try:
            if not runtime.return_to_camera(context):
                self.report({"INFO"}, "Returned to Blender. This scene has no active camera.")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


classes = [CBB_OT_open_workspace, CBB_OT_attach_workspace, CBB_OT_detach_workspace,
           CBB_OT_return_camera]
