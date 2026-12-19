"""Build the Cascadeur tab one editor operation per event loop iteration."""
import bpy
from mathutils import Vector

LAYOUT_KEY = "cascadeur_bridge_review_layout"
_pending = {}


def building(window):
    return window.as_pointer() in _pending


def clear():
    _pending.clear()


def _compact(area):
    space = area.spaces.active
    space.show_region_ui = False
    space.show_region_toolbar = False
    space.show_region_tool_header = False
    space.show_region_header = True
    # Some Blender builds make the shelf read-only when no shelf is available.
    if (getattr(space, "show_region_asset_shelf", False)
            and not space.is_property_readonly("show_region_asset_shelf")):
        space.show_region_asset_shelf = False


def _review(window, area, camera):
    scene = window.scene
    space = area.spaces.active
    view = space.region_3d
    space.lock_camera = False
    space.show_gizmo = False
    region = next(r for r in area.regions if r.type == "WINDOW")
    if camera and scene.camera:
        space.camera = scene.camera
        view.view_perspective = "CAMERA"
        view.view_camera_zoom = 0
        view.view_camera_offset = (0, 0)
        space.overlay.show_overlays = False
        with bpy.context.temp_override(window=window, area=area, region=region):
            if bpy.ops.view3d.view_center_camera.poll():
                bpy.ops.view3d.view_center_camera()
    else:
        # Front fallback for files without a camera. Right profile below it.
        direction = (0, -1, 0) if camera else (1, 0, 0)
        view.view_rotation = Vector(direction).to_track_quat('Z', 'Y')
        view.view_perspective = "ORTHO"
        space.overlay.show_overlays = True
        space.overlay.show_stats = False
        space.overlay.show_cursor = False
        space.overlay.show_text = True
        space.overlay.show_extras = False
        with bpy.context.temp_override(window=window, area=area, region=region):
            if bpy.ops.view3d.view_axis.poll():
                bpy.ops.view3d.view_axis(type="FRONT" if camera else "RIGHT")
            obj = bpy.context.active_object
            if (obj and obj.type == "ARMATURE" and obj.mode == "OBJECT"
                    and obj.select_get() and bpy.ops.view3d.view_selected.poll()):
                bpy.ops.view3d.view_selected(use_all_regions=False)


def _step(window, area, op, **kwargs):
    with bpy.context.temp_override(window=window, area=area):
        if "FINISHED" not in op("EXEC_DEFAULT", **kwargs):
            raise RuntimeError("Blender could not update the workspace areas.")


def _build(window):
    screen = window.screen
    # Keep the largest 3D editor. Closing only its neighbors preserves the
    # scene, selections and viewport navigation in the originating workspace.
    keep = max(screen.areas, key=lambda a: (a.type == "VIEW_3D", a.width * a.height))
    while len(screen.areas) > 1:
        count = len(screen.areas)
        options = [a for a in screen.areas if a != keep]
        options.sort(key=lambda a: a.width * a.height)
        for area in options:
            try:
                _step(window, area, bpy.ops.screen.area_close)
                break
            except RuntimeError:
                continue
        yield
        if len(screen.areas) >= count:
            raise RuntimeError("Could not consolidate this editor arrangement.")
    if keep.type != "VIEW_3D":
        keep.type = "VIEW_3D"
        yield
    _compact(keep)
    _step(window, keep, bpy.ops.screen.area_split, direction="VERTICAL", factor=0.30)
    yield
    left, right = sorted(screen.areas, key=lambda a: a.x)
    _step(window, left, bpy.ops.screen.area_split, direction="HORIZONTAL", factor=0.5)
    yield
    bottom, top = sorted((a for a in screen.areas if a != right), key=lambda a: a.y)
    for area in (bottom, top, right):
        _compact(area)
    _review(window, top, True)
    _review(window, bottom, False)
    window.workspace[LAYOUT_KEY] = True


def schedule(window, workspace):
    from . import runtime
    if (bpy.app.background or window.workspace != workspace or not runtime.is_workspace(workspace)
            or building(window) or workspace.get(LAYOUT_KEY)):
        return
    screen = window.screen
    if screen.is_temporary or screen.show_fullscreen or screen not in list(workspace.screens):
        return
    key = window.as_pointer()
    steps = _build(window)
    _pending[key] = steps

    def advance():
        if _pending.get(key) is not steps:
            return
        try:
            if (window.workspace == workspace and window.screen == screen
                    and runtime.is_workspace(workspace) and not screen.show_fullscreen):
                next(steps)
                runtime.defer(advance, 0.045)
                return
        except StopIteration:
            pass
        except (ReferenceError, RuntimeError, AttributeError, ValueError) as exc:
            runtime.LAST_STATUS = "Layout paused. Reopen the Cascadeur tab. " + str(exc)
            print("Blender Cascadeur Window Link:", runtime.LAST_STATUS)
        _pending.pop(key, None)

    runtime.defer(advance, 0.04)
