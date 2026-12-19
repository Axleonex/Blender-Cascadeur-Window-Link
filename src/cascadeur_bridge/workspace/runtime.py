"""Blender workspace lifecycle. All bpy access stays on Blender's main thread."""
import atexit
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import bpy
from bpy.app.handlers import persistent

from .geometry import viewport_rectangle
from .window_dock import NativeWindows
from .preview import DesktopPreview
from . import sync, layout as review_layout

WORKSPACE_KEY = "cascadeur_bridge_workspace"
RETURN_KEY = "cascadeur_bridge_return_workspace"
PLACED_KEY = "cascadeur_bridge_tab_placed"
SESSION = None
LAST_STATUS = "Ready. Open a Cascadeur workspace to begin."
_keymaps = []
_pending = set()


def defer(callback, delay):
    def once():
        _pending.discard(once)
        return callback()
    _pending.add(once)
    bpy.app.timers.register(once, first_interval=delay)


def preferences():
    package = __package__.split(".")[0]
    return bpy.context.preferences.addons[package].preferences


def is_workspace(workspace):
    return bool(workspace and workspace.get(WORKSPACE_KEY, False))


def host_area(window):
    areas = [a for a in window.screen.areas if a.type == "VIEW_3D"]
    if window.workspace.get(review_layout.LAYOUT_KEY) and len(areas) == 3:
        return max(areas, key=lambda a: a.x)
    return max(areas, key=lambda a: a.width * a.height, default=None)


def create_workspace(context):
    if not context.window:
        raise RuntimeError("A Blender window is required.")
    previous = context.window.workspace
    workspaces = [w for w in bpy.data.workspaces if is_workspace(w)]
    if workspaces:
        workspace = workspaces[0]
        context.window.workspace = workspace
    else:
        existing = {w.as_pointer() for w in bpy.data.workspaces}
        result = bpy.ops.workspace.duplicate()
        if result != {"FINISHED"}:
            raise RuntimeError("Blender could not duplicate the workspace.")
        created = [w for w in bpy.data.workspaces if w.as_pointer() not in existing]
        if len(created) != 1:
            raise RuntimeError("Blender did not expose the new workspace.")
        workspace = created[0]
        workspace.name = "Cascadeur"
        workspace[WORKSPACE_KEY] = True
        context.window.workspace = workspace
    if not is_workspace(previous):
        workspace[RETURN_KEY] = previous.name
    # Switching workspace is applied by Blender's next event-loop iteration.
    # Configure the new workspace's screen, not the still-current old screen.
    bound_window = context.window
    def configure_viewport():
        try:
            if bound_window and bound_window.workspace == workspace:
                # Reordering acts on the active tab. Wait for the actual switch,
                # and move only once so later user adjustments are respected.
                if not workspace.get(PLACED_KEY) and not bpy.app.background:
                    with bpy.context.temp_override(window=bound_window):
                        if bpy.ops.workspace.reorder_to_back.poll():
                            result = bpy.ops.workspace.reorder_to_back()
                            if "CANCELLED" not in result:
                                workspace[PLACED_KEY] = True
                review_layout.schedule(bound_window, workspace)
                current_area = host_area(bound_window)
                if current_area is None:
                    current_area = max(bound_window.screen.areas, key=lambda a: a.width * a.height)
                    current_area.type = "VIEW_3D"
                current_area.spaces.active.show_region_ui = False
                current_area.spaces.active.show_region_toolbar = False
                current_area.spaces.active.show_region_tool_header = False
                current_area.spaces.active.show_region_header = True
                # Select the bridge tab for when Settings is explicitly opened.
                for region in current_area.regions:
                    if region.type == "UI" and hasattr(region, "active_panel_category"):
                        from ..ui.main_panel import PanelBasics
                        region.active_panel_category = PanelBasics.bl_category
        except (ReferenceError, AttributeError, RuntimeError):
            pass
        return None
    if bpy.app.background:
        configure_viewport()
    else:
        defer(configure_viewport, 0.1)
    return workspace


def return_to_camera(context):
    window = context.window
    if not window:
        raise RuntimeError("A Blender window is required.")
    current = window.workspace
    name = current.get(RETURN_KEY, "Layout") if is_workspace(current) else current.name
    target = bpy.data.workspaces.get(name)
    if target is None or is_workspace(target):
        target = next((w for w in bpy.data.workspaces if not is_workspace(w)), None)
    if target:
        window.workspace = target
    if SESSION:
        SESSION.hide()
    screen = list(target.screens)[0] if target and target.screens else window.screen
    areas = [a for a in screen.areas if a.type == "VIEW_3D"]
    area = max(areas, key=lambda a: a.width * a.height, default=None)
    if area and context.scene.camera:
        area.spaces.active.region_3d.view_perspective = "CAMERA"
        def ensure_camera():
            try:
                if window.workspace == target:
                    current = host_area(window)
                    if current:
                        current.spaces.active.region_3d.view_perspective = "CAMERA"
            except ReferenceError:
                pass
            return None
        if not bpy.app.background:
            defer(ensure_camera, 0.1)
    return bool(context.scene.camera)


def bundled_python():
    # sys.executable is Blender.exe in embedded Python. It is not an interpreter.
    binary = Path(bpy.app.binary_path).resolve().parent
    version = f"{bpy.app.version[0]}.{bpy.app.version[1]}"
    roots = [binary / version, Path(bpy.utils.resource_path("LOCAL"))]
    for root in roots:
        candidate = root / "python" / "bin" / "python.exe"
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("Blender's bundled python.exe was not found; docking recovery cannot start.")


class DockSession:
    def __init__(self, context, hwnd):
        self.native = NativeWindows()
        self.host = self.native.blender_window()
        self.window_pointer = context.window.as_pointer()
        self.sync = sync.WorkspaceSync()
        self.snapshot = self.native.snapshot(hwnd)
        self.state_path = None
        self.guard = None
        self.docked = False
        self.preview = None
        self.mode = None
        self.focus_requested = False
        self.set_mode(preferences().window_mode)

    def set_mode(self, mode):
        global LAST_STATUS
        if mode == self.mode:
            return
        self.close()
        hwnd = self.snapshot["hwnd"]
        if mode == "DESKTOP":
            self.preview = DesktopPreview(self.native, self.host, hwnd)
            self.mode = mode
            LAST_STATUS = "Live preview. Edit in the desktop window. Restore it if the preview pauses."
            return
        # Capture the latest desktop placement on every dock, including any
        # changes the artist made while using the live preview.
        self.snapshot = self.native.snapshot(hwnd)
        self.last_rect = None
        self.started = time.monotonic()
        try:
            interpreter = bundled_python()
            self.state_path = Path(tempfile.mkdtemp(prefix="cbb-dock-")) / "restore.json"
            state = {"host": self.native.process_identity(os.getpid()), "window": self.snapshot}
            self.state_path.write_text(json.dumps(state), encoding="utf-8")
            self.guard = subprocess.Popen(
                [interpreter, str(Path(__file__).with_name("window_guard.py")), str(self.state_path)],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self.mode = mode
            LAST_STATUS = "Docked. Edit here or choose Desktop + Preview to resize Cascadeur freely."
        except Exception:
            self.close()
            raise

    def tick(self):
        if not self.native.valid(self.snapshot):
            raise RuntimeError("Cascadeur closed. Reopen it and attach again.")
        self.set_mode(preferences().window_mode)
        if self.focus_requested:
            self.focus_requested = False
            if self.preview:
                self.native.show_editor(self.snapshot["hwnd"])
        if self.guard and self.guard.poll() is not None:
            raise RuntimeError("Window recovery monitor stopped. Cascadeur has been restored.")
        if self.guard and not self.docked:
            if not self.state_path.with_suffix(".ready").exists():
                if time.monotonic() - self.started > 10:
                    raise RuntimeError("The window recovery monitor did not become ready.")
                return
            self.docked = True
            self.native.dock(self.snapshot)
        window = next((w for w in bpy.context.window_manager.windows
                       if w.as_pointer() == self.window_pointer), None)
        if window is None or not self.native.u.IsWindow(self.host):
            raise RuntimeError("The Blender window was closed.")
        with bpy.context.temp_override(window=window):
            self.sync.tick(bpy.context, is_workspace(window.workspace))
        hwnd = self.snapshot["hwnd"]
        if (not is_workspace(window.workspace) or self.native.u.IsIconic(self.host)
                or not self.native.u.IsWindowVisible(self.host) or window.screen.is_temporary
                or review_layout.building(window)):
            self.hide()
            return
        area = host_area(window)
        if area is None:
            self.hide()
            return
        content = next((r for r in area.regions if r.type == "WINDOW"), None)
        if content is None:
            self.hide()
            return
        space = area.spaces.active
        hidden_regions = set()
        if not space.show_region_ui:
            hidden_regions.add("UI")
        if not space.show_region_toolbar:
            hidden_regions.add("TOOLS")
        if not space.show_region_tool_header:
            hidden_regions.add("TOOL_HEADER")
        occluders = [(r.x, r.y, r.width, r.height) for r in area.regions
                     if r.type in {"UI", "TOOLS", "HEADER", "TOOL_HEADER",
                                   "ASSET_SHELF", "ASSET_SHELF_HEADER"}
                     and r.type not in hidden_regions and r.width > 1]
        rect = viewport_rectangle(
            (content.x, content.y, content.width, content.height), occluders,
            (window.width, window.height), self.native.client_rect(self.host))
        if rect is None:
            self.hide()
            return
        if self.preview:
            self.preview.show(rect)
            return
        self.native.place(hwnd, rect, self.host, moved=rect != self.last_rect)
        self.last_rect = rect

    def hide(self):
        if self.preview:
            self.preview.hide()
        elif self.docked:
            self.native.hide(self.snapshot["hwnd"])

    def close(self):
        if self.preview:
            self.preview.close()
            self.preview = None
        # If restore fails, retain the recovery file so the guard can try again
        # when Blender exits. Never discard the only restoration record first.
        if self.docked:
            self.native.restore(self.snapshot)
            self.docked = False
        if self.state_path:
            self.state_path.unlink(missing_ok=True)
            self.state_path = None
        self.guard = None
        self.mode = None


def detach():
    global SESSION, LAST_STATUS
    from . import takes, character_transfer
    character_transfer.clear()
    takes.cancel()
    if SESSION:
        from ..operators.fbx_transfer import cancel_all
        SESSION.sync.stop()
        cancel_all()
        session = SESSION
        session.close()
        SESSION = None
        LAST_STATUS = "Detached. Cascadeur is a normal window again."


def attach(context, hwnd=None):
    global SESSION, LAST_STATUS
    if sys.platform != "win32":
        raise RuntimeError("Live workspace docking requires Windows. FBX transfers remain available.")
    if not is_workspace(context.window.workspace):
        create_workspace(context)
    else:
        review_layout.schedule(context.window, context.window.workspace)
    detach()
    from ..utils.csc_handling import CascadeurHandler
    handler = CascadeurHandler()
    if not handler.is_csc_exe_path_valid:
        raise RuntimeError("Set the Cascadeur executable in add-on preferences first.")
    native = NativeWindows()
    candidates = native.cascadeur_windows(handler.csc_exe_path_addon_preference)
    if hwnd is None:
        if len(candidates) != 1:
            raise RuntimeError("Start Cascadeur, then select its main window with Attach Window.")
        hwnd = candidates[0][0]
    if hwnd not in {h for h, _ in candidates}:
        raise RuntimeError("The selected window no longer belongs to the configured Cascadeur executable.")
    SESSION = DockSession(context, hwnd)
    if not bpy.app.timers.is_registered(update):
        bpy.app.timers.register(update, first_interval=0.05)


def update():
    global LAST_STATUS
    if not SESSION:
        return None
    try:
        SESSION.tick()
        if SESSION.sync.live:
            for area in bpy.context.screen.areas:
                if area.type == "VIEW_3D" and area.spaces.active.show_region_ui:
                    area.tag_redraw()
    except Exception as exc:
        LAST_STATUS = str(exc)
        try:
            detach()
        except Exception as restore_error:
            LAST_STATUS += f" Restore pending: {restore_error}"
        else:
            LAST_STATUS = str(exc)
        return None
    return 0.1


@persistent
def before_load(_):
    review_layout.clear()
    for callback in list(_pending):
        if bpy.app.timers.is_registered(callback):
            bpy.app.timers.unregister(callback)
    _pending.clear()
    from ..operators.fbx_transfer import cancel_all
    cancel_all()
    detach()


def draw_header(self, context):
    if not is_workspace(context.workspace) or host_area(context.window) != context.area:
        return
    layout = self.layout
    from .. import addon_info
    row = layout.row(align=True)
    row.operator_context = "INVOKE_DEFAULT"
    transfer = row.row(align=True)
    transfer.enabled = addon_info.operation_completed
    transfer.operator("cbb.export_blender_fbx", text="Send", icon="EXPORT")
    props = transfer.operator("cbb.import_cascadeur_action", text="Pull", icon="IMPORT")
    props.batch_export = False
    props.show_camera_after = False
    props = transfer.operator("cbb.import_cascadeur_action", text="Pull & Camera", icon="CAMERA_DATA")
    props.batch_export = False
    props.show_camera_after = True
    if not addon_info.operation_completed:
        row.operator("cbb.cancel_transfer", text="Cancel", icon="CANCEL")
    row.operator("cbb.return_camera", text="Camera", icon="CAMERA_DATA")
    row.menu("CBB_MT_live_tools", text="BlendCas")
    row.prop(context.space_data, "show_region_ui", text="Settings", icon="PREFERENCES", toggle=True)
    if sys.platform == "win32":
        row.prop(preferences(), "window_mode", expand=True)
    if SESSION and context.window_manager.cbb_sync_mode != "MANUAL":
        mode = row.row(align=True)
        mode.enabled = not (SESSION.sync.live and SESSION.sync.live.capture)
        mode.prop(context.window_manager, "cbb_sync_mode", text="")
    if SESSION:
        row.operator("cbb.detach_workspace", text="Detach", icon="WINDOW")
    else:
        row.operator("cbb.attach_workspace", text="Attach", icon="LINKED")
    layout.separator()


def register():
    from . import templates, workspace_menu
    try:
        # Migrate the unchanged owned 2.0.2 template to the direct menu action.
        # The template helper preserves any user-customized copy.
        templates.uninstall()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Cascadeur workspace template: {exc}")
    workspace_menu.register()
    sync.register()
    # Put bridge controls before Blender's normal viewport controls so they stay
    # reachable on narrower windows without keeping the sidebar open.
    bpy.types.VIEW3D_HT_header.prepend(draw_header)
    bpy.app.handlers.load_pre.append(before_load)
    if hasattr(bpy.app.handlers, "quit_pre"):
        bpy.app.handlers.quit_pre.append(before_load)
    atexit.register(detach)
    config = bpy.context.window_manager.keyconfigs.addon
    if config:
        km = config.keymaps.new(name="Window", space_type="EMPTY")
        item = km.keymap_items.new("cbb.return_camera", "F10", "PRESS", ctrl=True, shift=True)
        _keymaps.append((km, item))


def unregister():
    before_load(None)
    sync.unregister()
    from . import workspace_menu
    workspace_menu.unregister()
    from . import templates
    try:
        templates.uninstall()
    except (OSError, ValueError) as exc:
        print(f"Cascadeur workspace template cleanup: {exc}")
    if bpy.app.timers.is_registered(update):
        bpy.app.timers.unregister(update)
    if before_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(before_load)
    if hasattr(bpy.app.handlers, "quit_pre") and before_load in bpy.app.handlers.quit_pre:
        bpy.app.handlers.quit_pre.remove(before_load)
    bpy.types.VIEW3D_HT_header.remove(draw_header)
    for km, item in _keymaps:
        km.keymap_items.remove(item)
    _keymaps.clear()
    atexit.unregister(detach)
