"""Temporary Cascadeur test command for pairing_smoke.py, on a disposable scene only."""
from pathlib import Path
import json
import os
import traceback

ART = Path(r"__PAIRING_ARTIFACTS__")


def command_name():
    return "External commands.BlendCas pairing verification"


def run(scene):
    import csc
    if not (ART / "pid.txt").exists() or os.getpid() != int((ART / "pid.txt").read_text()):
        return
    result = {"pid": os.getpid()}
    try:
        manager = csc.app.get_application().get_scene_manager()
        views = list(manager.scenes())
        sample = (ART / "LinkBackflip.casc").resolve()
        source, = [view for view in views if Path(str(view.get_path_name())).resolve() == sample]
        owned = csc.__dict__.setdefault("_blendcas_pairing_test", {})
        if any(view != source and view not in owned.values() for view in views):
            raise RuntimeError("An unrelated scene is open.")
        request = json.loads((ART / "request.json").read_text())
        result["id"] = request["id"]
        action = request["action"]
        if action == "new" and request["id"] in owned:
            manager.set_current_scene(owned[request["id"]])
        elif action == "new":
            target = manager.create_application_scene()
            if not target or target in views:
                raise RuntimeError("Expected a new empty scene.")
            owned[request["id"]] = target
            manager.set_current_scene(target)
        elif action == "sample":
            manager.set_current_scene(source)
        elif action == "return":
            manager.set_current_scene(owned[request["target"]])
        elif action != "inspect":
            raise ValueError(action)
        current = manager.current_scene()
        domain = current.domain_scene()
        model = domain.model_viewer()
        viewer = model.behaviour_viewer()
        names = sorted(model.get_object_name(viewer.get_behaviour_owner(j))
                       for j in viewer.get_behaviours("Joint"))
        result.update(scene=current.name(), count=len(views), joints=names,
                      frames=model.data_viewer().get_animation_size(),
                      original=current == source, stable=domain is current.domain_scene())
    except Exception:
        result["error"] = traceback.format_exc()
    tmp = ART / "result.tmp"
    tmp.write_text(json.dumps(result))
    tmp.replace(ART / "result.json")
