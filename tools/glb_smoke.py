"""Opt-in GLB round trip on Windows. Use the disposable LinkBackflip.casc and
pid.txt setup in docs/VALIDATION.md. Run in a new Blender factory-startup UI.
GLB Send must open a fresh Cascadeur tab. No project or preferences are saved.
"""
import importlib
import os
from pathlib import Path
import runpy
import sys
import tempfile
import traceback
import zipfile

import addon_utils
import bpy


assert not bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
project = Path(__file__).resolve().parents[1]
build = runpy.run_path(str(project / "tools/build_release.py"))
art = project / "tests/artifacts" / ("workspace-" + build["VERSION"])
pid = int((art / "pid.txt").read_text())
sample = art / ("LinkBackflip" + os.environ.get("CBB_SAMPLE_SUFFIX", "") + ".casc")
assert sample.is_file() and sample.resolve().parent == art.resolve()
work = tempfile.TemporaryDirectory(prefix="cbb-glb-")
with zipfile.ZipFile(build["ARCHIVE"]) as archive:
    archive.extractall(work.name)
sys.path.insert(0, work.name)
importlib.import_module("cascadeur_bridge")
from cascadeur_bridge import addon_info
from cascadeur_bridge.workspace import runtime, templates

templates.template_directory = lambda: Path(work.name) / "template"
addon_utils.enable("cascadeur_bridge", default_set=True)
bpy.context.preferences.view.show_splash = False
bpy.context.preferences.use_preferences_save = False
bpy.context.preferences.view.use_save_prompt = False
if os.environ.get("CBB_SHARED_TEMP"):
    tempfile.tempdir = os.environ["CBB_SHARED_TEMP"]
    os.environ["TEMP"] = os.environ["TMP"] = tempfile.tempdir
win = bpy.context.window
native = runtime.NativeWindows()
prefs = runtime.preferences()
prefs.transfer_timeout = 35


def report(*args):
    print("CBB_GLB", *args, flush=True)


def check_window(original):
    if runtime.SESSION:
        hwnd = runtime.SESSION.snapshot["hwnd"]
        assert native.valid(runtime.SESSION.snapshot)
        title = native.text(hwnd)
    else:
        candidates = native.cascadeur_windows(prefs.csc_exe_path)
        assert len(candidates) == 1
        hwnd, title = candidates[0]
    assert native.pid(hwnd) == pid
    report("WINDOW", pid, title)
    title = title.replace("\\", "/").lower()
    if original:
        assert sample.as_posix().lower() in title
    else:
        assert ".casc" not in title and "/" not in title, "Expected a fresh, unsaved scene"
    return hwnd


def transfer(op, **props):
    assert runtime.SESSION and runtime.SESSION.docked
    check_window(original=bool(props.get("new_scene")))
    with bpy.context.temp_override(window=win, area=runtime.host_area(win)):
        result = op("EXEC_DEFAULT", **props)
        assert "RUNNING_MODAL" in result, result
    for _ in range(500):
        yield 0.1
        if addon_info.operation_completed:
            break
    report(op.idname(), addon_info.transfer_status)
    assert addon_info.operation_completed and addon_info.transfer_status == "Transfer finished"
    yield 1.0


def fixture():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.125, 0.25, 1.5))
    mesh = bpy.context.object
    mesh.name = "LinkGLBMesh"
    for v in mesh.data.vertices:
        v.co.x *= 0.5
        v.co.y *= 0.75
    mat = bpy.data.materials.new("LinkGLBMaterial")
    mat.diffuse_color = (0.8, 0.15, 0.05, 1.0)
    if not mat.node_tree:
        mat.use_nodes = True
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = mat.diffuse_color
    mesh.data.materials.append(mat)
    bpy.ops.object.armature_add(enter_editmode=True)
    rig = bpy.context.object
    rig.name = "LinkGLBRig"
    root = rig.data.edit_bones[0]
    root.name = "LinkRoot"
    child = rig.data.edit_bones.new("LinkChild")
    child.head = root.tail.copy()
    child.tail = child.head.copy()
    child.tail.z += 1
    child.parent = root
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh.parent = rig
    mesh.vertex_groups.new(name="LinkChild").add(list(range(8)), 1.0, "REPLACE")
    mesh.modifiers.new(name="Skin", type="ARMATURE").object = rig
    mesh.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.update()
    return mesh


def bounds(obj):
    evaluated = obj.evaluated_get(win.view_layer.depsgraph)
    axes = zip(*(evaluated.matrix_world @ v.co for v in evaluated.data.vertices))
    return [(min(a), max(a)) for a in axes]


def checks():
    hwnd = check_window(original=True)
    prefs.window_mode = "DOCKED"
    with bpy.context.temp_override(window=win):
        runtime.create_workspace(bpy.context)
    yield 1.5
    with bpy.context.temp_override(window=win):
        runtime.attach(bpy.context, hwnd)
    yield 1.5
    with bpy.context.temp_override(window=win, area=runtime.host_area(win)):
        mesh = fixture()
    expected = bounds(mesh)
    before = set(win.scene.objects)
    report("SOURCE", expected)
    yield from transfer(bpy.ops.cbb.export_blender_glb, new_scene=True)
    yield from transfer(bpy.ops.cbb.import_cascadeur_glb)
    imported = set(win.scene.objects) - before
    report("OBJECTS", [(o.name, o.type) for o in imported])
    result, = [obj for obj in imported if obj.type == "MESH" and obj.find_armature()]
    rig = result.find_armature()
    actual = bounds(result)
    report("RESULT", actual, "MATERIAL", result.active_material, "SKIN",
           list(result.vertex_groups.keys()), "BONES", list(rig.data.bones.keys()) if rig else [])
    assert rig in imported and rig.data.bones["LinkChild"].parent.name == "LinkRoot"
    assert all(result.vertex_groups["LinkChild"].weight(v.index) > 0.99 for v in result.data.vertices)
    assert result.active_material, "Material missing on return"
    color = tuple(result.active_material.diffuse_color)
    report("COLOR", color)
    if any(abs(a - b) > 0.01 for a, b in zip(color, mesh.active_material.diffuse_color)):
        report("WARNING", "Material slot returned with changed color")
    assert len(actual) == 3
    assert all(abs(x - y) < 0.001 for a, b in zip(expected, actual) for x, y in zip(a, b))
    assert bounds(mesh) == expected
    report("PASS")


steps = checks()


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
        report("FAIL", runtime.LAST_STATUS, addon_info.transfer_status)
    runtime.detach()
    addon_utils.disable("cascadeur_bridge", default_set=True)
    work.cleanup()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=1.0)
