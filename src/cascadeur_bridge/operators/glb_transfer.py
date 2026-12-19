"""Explicit model-only exchange. Keep all animation transfers on FBX."""
from pathlib import Path
import tempfile
import uuid

import bpy

from .. import addon_info
from .fbx_transfer import OperatorBaseClass, _operator_exists, delete_objects


def _check_model(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("No valid GLB file was returned. Check the connector or use FBX.")
    with path.open("rb") as handle:
        header = handle.read(12)
    if (header[:8] != b"glTF\x02\0\0\0"
            or int.from_bytes(header[8:], "little") != path.stat().st_size):
        raise ValueError("Incomplete GLB file. Retry or use FBX.")


def export_model(path):
    result = bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", use_selection=True, export_animations=False,
        export_rest_position_armature=True, export_skins=True, export_yup=True)
    if result != {"FINISHED"}:
        raise RuntimeError("Blender could not export the selected GLB model. Try FBX.")
    _check_model(path)


def import_model(context, path):
    _check_model(path)
    before = set(bpy.data.objects)
    scene = context.scene
    fps, base = scene.render.fps, scene.render.fps_base
    try:
        options = {"filepath": str(path)}
        if "disable_bone_shape" in bpy.ops.import_scene.gltf.get_rna_type().properties:
            options["disable_bone_shape"] = True
        if bpy.ops.import_scene.gltf(**options) != {"FINISHED"}:
            raise RuntimeError("Blender could not open the GLB model. Try FBX.")
    except Exception:
        delete_objects(set(bpy.data.objects) - before)
        raise
    finally:
        scene.render.fps, scene.render.fps_base = fps, base


class _GLBTransfer(OperatorBaseClass):
    _path = None
    sending = False

    @classmethod
    def poll(cls, context):
        if not super().poll(context):
            return False
        op = bpy.ops.export_scene.gltf if cls.sending else bpy.ops.import_scene.gltf
        if not _operator_exists(op):
            cls.poll_message_set("Enable glTF 2.0 in Blender or use FBX.")
            return False
        if context.mode != "OBJECT":
            cls.poll_message_set("Switch to Object Mode to transfer a GLB model.")
            return False
        if cls.sending and not any(obj.type == "MESH" for obj in context.selected_objects):
            cls.poll_message_set("Select a mesh and its armature, or a mesh prop.")
            return False
        return True

    def execute(self, context):
        try:
            if self.sending:
                selected = set(context.selected_objects)
                for obj in selected:
                    if obj.type == "MESH":
                        rig = obj.find_armature()
                        if rig and rig not in selected:
                            raise ValueError(f"Include {rig.name} in the GLB selection for {obj.name}.")
            self.start_operator(context)
            root = Path(tempfile.gettempdir()).resolve() / "cascadeur_bridge"
            root.mkdir(exist_ok=True)
            token = uuid.uuid4().hex
            self._path = root / ("model-" + token + ".glb")
            if self.sending:
                export_model(self._path)
                return self.begin(context, {"import_method": "glb_model", "token": token,
                                            "new_scene": self.new_scene},
                                  "temp_importer")
            return self.begin(context, {"export_method": "glb_model", "token": token},
                              "temp_exporter")
        except Exception as exc:
            self.finish(context)
            self.report({"ERROR"}, str(exc))
            addon_info.transfer_status = str(exc)
            return {"CANCELLED"}

    def consume(self, context, response):
        if response != "SUCCESS":
            raise RuntimeError("GLB transfer unavailable. Update the connector or use FBX.")
        if not self.sending:
            if context.mode != "OBJECT":
                raise RuntimeError("GLB import cancelled because Object Mode ended.")
            import_model(context, self._path)

    def finish(self, context):
        super().finish(context)
        if self._path:
            try:
                self._path.unlink(missing_ok=True)
            except OSError as exc:
                print(f"Blender Cascadeur Window Link could not remove its temporary GLB: {exc}")
            self._path = None


class CBB_OT_export_blender_glb(_GLBTransfer):
    """Send selected meshes and their armature, or a prop, to a new Cascadeur tab without animation"""
    bl_idname = "cbb.export_blender_glb"
    bl_label = "Send Selected GLB Model"
    sending = True
    new_scene: bpy.props.BoolProperty(name="New Cascadeur tab", default=True, options={"SKIP_SAVE"})


class CBB_OT_import_cascadeur_glb(_GLBTransfer):
    """Import the active Cascadeur scene as a new GLB model without animation"""
    bl_idname = "cbb.import_cascadeur_glb"
    bl_label = "Import Cascadeur GLB Model"
    bl_options = {"UNDO"}


def menu(layout, context):
    layout.operator(CBB_OT_export_blender_glb.bl_idname, text="Send GLB Model", icon="EXPORT")
    layout.operator(CBB_OT_import_cascadeur_glb.bl_idname, text="Import GLB Model", icon="IMPORT")


def draw(layout, context):
    box = layout.box()
    box.label(text="GLB models only")
    menu(box, context)
    if not all(_operator_exists(op) for op in (bpy.ops.export_scene.gltf, bpy.ops.import_scene.gltf)):
        box.label(text="Enable glTF 2.0 or use FBX.", icon="INFO")


def register():
    bpy.utils.register_class(CBB_OT_export_blender_glb)
    bpy.utils.register_class(CBB_OT_import_cascadeur_glb)


def unregister():
    bpy.utils.unregister_class(CBB_OT_import_cascadeur_glb)
    bpy.utils.unregister_class(CBB_OT_export_blender_glb)
