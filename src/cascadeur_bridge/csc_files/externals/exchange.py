"""Cascadeur-side command execution and error responses, shared by all commands."""
import os
import re
import tempfile
import csc

from .client_socket import ClientSocket
from . import commons

EXPORT_METHODS = {"export_all_objects", "export_joints", "export_joints_selected",
                  "export_joints_selected_frames", "export_joints_selected_objects",
                  "export_model", "export_scene_selected", "export_scene_selected_frames",
                  "export_scene_selected_objects"}
IMPORT_METHODS = {"add_model", "add_model_to_selected", "import_animation",
                  "import_animation_to_selected_frames", "import_animation_to_selected_objects",
                  "import_model", "import_scene"}


def _loader(scene_presenter):
    return (csc.app.get_application().get_tools_manager().get_tool("FbxSceneLoader")
            .get_fbx_loader(scene_presenter))


def _request(client):
    message = client.receive_message()
    if not isinstance(message, dict):
        raise ValueError("Blender did not send valid transfer settings.")
    return message


def _error(scene, client, exc):
    if client:
        try:
            client.send_message({"error": str(exc)})
        except Exception:
            pass
    scene.error("Blender Cascadeur Window Link: " + str(exc))


def _glb_model(message, exporting):
    """Model exchange only. The sender never chooses an arbitrary file path."""
    api = getattr(csc, "glb", None)
    operation = getattr(api, "process_export" if exporting else "process_import", None)
    options_type = getattr(api, "ExportOptions" if exporting else "ImportOptions", None)
    manager = csc.app.get_application().get_scene_manager()
    presenter = manager.current_scene()
    if not presenter:
        raise ValueError("Open a Cascadeur scene before GLB transfer.")
    if not callable(operation) or not callable(options_type) or not hasattr(presenter, "domain_scene"):
        raise RuntimeError("GLB model exchange unavailable on this Cascadeur build. Use FBX.")
    token = message.get("token")
    if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
        raise ValueError("Invalid GLB transfer token.")
    root = os.path.realpath(os.path.join(tempfile.gettempdir(), "cascadeur_bridge"))
    path = os.path.join(root, "model-" + token + ".glb")
    if os.path.realpath(path) != path or (exporting and os.path.lexists(path)):
        raise ValueError("Invalid or occupied GLB transfer path.")
    if not exporting and not os.path.isfile(path):
        raise ValueError("Missing Blender GLB model.")
    options = options_type()
    options.include_animation = False
    options.throw_exception = True
    options.scale_factor = 0.01 if exporting else 100.0
    if not exporting:
        options.include_objects = True
        options.is_update_mode = False
        if message.get("new_scene") is not False:
            previous = presenter
            presenter = manager.create_application_scene()
            if not presenter or presenter == previous:
                raise RuntimeError("Cannot open a separate Cascadeur scene for the GLB model.")
            manager.set_current_scene(presenter)
    operation(presenter.domain_scene(), path, options)
    if exporting and (not os.path.isfile(path) or os.path.getsize(path) < 12):
        raise RuntimeError("Cascadeur did not write a GLB model. Check export access or use FBX.")


def export_scenes(scene, batch=False):
    client = None
    try:
        client = ClientSocket()
        settings = _request(client)
        method = settings.get("export_method", "export_all_objects")
        if method == "glb_model" and not batch:
            _glb_model(settings, exporting=True)
            client.send_message("SUCCESS")
            return
        if method not in EXPORT_METHODS:
            raise ValueError("Unsupported Cascadeur FBX export method.")
        manager = csc.app.get_application().get_scene_manager()
        scenes = list(manager.scenes()) if batch else [manager.current_scene()]
        if not scenes:
            raise ValueError("Open a Cascadeur scene before exporting.")
        paths = []
        for presenter in scenes:
            loader = _loader(presenter)
            loader.set_settings(commons.set_export_settings(settings))
            path = commons.get_export_path(presenter.name())
            getattr(loader, method)(path)
            if not os.path.isfile(path) or os.path.getsize(path) == 0:
                raise RuntimeError("Cascadeur did not write an FBX file. Check the export license and scene.")
            paths.append(path)
        client.send_message(paths)
    except Exception as exc:
        _error(scene, client, exc)
    finally:
        if client:
            client.close()


def import_scene(scene):
    client = None
    try:
        client = ClientSocket()
        message = _request(client)
        method = message.get("import_method", "import_model")
        if method == "glb_model":
            _glb_model(message, exporting=False)
            client.send_message("SUCCESS")
            return
        if method not in IMPORT_METHODS:
            raise ValueError("Unsupported Cascadeur FBX import method.")
        path = os.path.realpath(message.get("file_path", ""))
        root = os.path.realpath(os.path.join(tempfile.gettempdir(), "cascadeur_bridge"))
        if (os.path.commonpath([path, root]) != root or not path.lower().endswith(".fbx")
                or not os.path.isfile(path)):
            raise ValueError("Blender returned an invalid bridge FBX file.")
        presenter = csc.app.get_application().get_scene_manager().current_scene()
        getattr(_loader(presenter), method)(path)
        client.send_message("SUCCESS")
    except Exception as exc:
        _error(scene, client, exc)
    finally:
        if client:
            client.close()
