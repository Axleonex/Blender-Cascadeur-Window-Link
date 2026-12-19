"""Optional read-only channels on the Cascadeur scene thread."""
import math


def _read(bv, dv, behaviour, key, frame):
    data = bv.get_behaviour_data(behaviour, key)
    if not data.is_null():
        return dv.get_data_value(data, frame)
    return None


def _sample_one(model, frame, kind, name):
    # Resolve each time. Duplicate names and deleted objects must never redirect a pairing.
    objects = model.get_objects(name)
    if len(objects) != 1:
        raise ValueError(("Ambiguous" if objects else "Missing") + " " + kind + ": " + name)
    owner = objects[0]
    bv, dv = model.behaviour_viewer(), model.data_viewer()
    behaviour = bv.get_behaviour_by_name(owner, "Camera" if kind == "camera" else "Node3d")
    if behaviour.is_null():
        raise ValueError("No supported " + kind + " transform: " + name)

    def read(key):
        return _read(bv, dv, behaviour, key, frame)

    matrix = read("global_matrix")
    if matrix is None:
        raise ValueError("No world matrix for " + name)
    rows = [[float(v) for v in row] for row in matrix]
    if not all(math.isfinite(v) for row in rows for v in row):
        raise ValueError("Invalid world matrix for " + name)
    result = {"id": str(owner), "matrix": rows}
    if kind == "camera":
        for key in ("sensor_width", "focal_length", "aspect_ratio_width", "aspect_ratio_height"):
            value = read(key)
            if value is not None and math.isfinite(value) and value > 0:
                result[key] = float(value)
        offset = read("rotation_offset")
        if offset is not None:
            angles = list(map(float, offset))
            if not all(math.isfinite(v) for v in angles):
                raise ValueError("Invalid camera rotation offset")
            result["offset"] = angles
    return result


def sample(scene, frame, request):
    """A missing optional channel must not end a working joint stream."""
    result = {}
    model = scene.model_viewer()
    for kind in ("camera", "prop"):
        name = request.get(kind)
        if not name:
            continue
        try:
            result[kind] = _sample_one(model, frame, kind, name)
        except Exception as exc:
            result[kind] = {"error": str(exc)}
    return result
