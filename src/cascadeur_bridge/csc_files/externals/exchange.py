"""Cascadeur-side command execution and error responses, shared by all commands."""
import os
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
    scene.error("Cascadeur Blender Link: " + str(exc))


def export_scenes(scene, batch=False):
    client = None
    try:
        client = ClientSocket()
        settings = _request(client)
        method = settings.get("export_method", "export_all_objects")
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
