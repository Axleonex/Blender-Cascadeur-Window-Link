"""Publish an owned workspace template through Blender's native + menu."""
import hashlib
import json
from pathlib import Path

import bpy

TEMPLATE_NAME = "Cascadeur_Bridge"
OWNER = "cascadeur_bridge.workspace_template"
MARKER = ".cascadeur_bridge.json"


def template_directory():
    return Path(bpy.utils.user_resource(
        "SCRIPTS", path="startup/bl_app_templates_user", create=True)) / TEMPLATE_NAME


def install():
    source = Path(__file__).parent / "template" / "startup.blend"
    directory = template_directory()
    target = directory / "startup.blend"
    marker = directory / MARKER
    if directory.exists():
        if not marker.is_file():
            raise RuntimeError("Cascadeur_Bridge template folder already exists and is not owned by this add-on.")
        ownership = json.loads(marker.read_text(encoding="utf-8"))
        if ownership.get("owner") != OWNER:
            raise RuntimeError("Cascadeur_Bridge template belongs to another installation.")
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() != ownership.get("sha256"):
            raise RuntimeError("Cascadeur workspace template was customized; keeping your copy.")
    data = source.read_bytes()
    directory.mkdir(parents=True, exist_ok=True)
    # Blender enumerates app-template folders directly when opening its + menu.
    target.write_bytes(data)
    marker.write_text(json.dumps({"owner": OWNER, "version": "2.0.2",
                                 "sha256": hashlib.sha256(data).hexdigest()}, indent=2),
                      encoding="utf-8")
    return directory


def uninstall():
    directory = template_directory()
    marker = directory / MARKER
    if not marker.is_file():
        return
    ownership = json.loads(marker.read_text(encoding="utf-8"))
    target = directory / "startup.blend"
    if ownership.get("owner") != OWNER:
        return
    if target.is_file():
        if hashlib.sha256(target.read_bytes()).hexdigest() != ownership.get("sha256"):
            return  # Keep customized templates and their ownership record.
        target.unlink()
    marker.unlink()
    if not any(directory.iterdir()):
        directory.rmdir()
