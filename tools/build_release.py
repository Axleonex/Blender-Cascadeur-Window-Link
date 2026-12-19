"""Reproducible release from the authoritative extracted source."""
from pathlib import Path
import ast
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "cascadeur_bridge"
_metadata = next(node.value for node in ast.parse((SOURCE / "__init__.py").read_text(encoding="utf-8")).body
                 if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "bl_info"
                                                        for t in node.targets))
VERSION = ".".join(map(str, ast.literal_eval(_metadata)["version"]))
ARCHIVE = ROOT / "dist" / f"Blender-Cascadeur-Window-Link-{VERSION}.zip"


def build():
    target = ARCHIVE
    target.parent.mkdir(exist_ok=True)
    hashes = {}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SOURCE.rglob("*")):
            if (not path.is_file() or any(p in {"__pycache__", ".git", ".github"}
                                         for p in path.relative_to(SOURCE).parts)
                    or path.suffix in {".pyc", ".pyo"}):
                continue
            relative = path.relative_to(SOURCE).as_posix()
            data = path.read_bytes()
            entry = zipfile.ZipInfo("cascadeur_bridge/" + relative, date_time=(2026, 10, 21, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, data)
            hashes[relative] = hashlib.sha256(data).hexdigest()
    manifest = {"version": VERSION, "archive": target.name,
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "files": hashes}
    target.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"archive": str(target), "files": len(hashes), "sha256": manifest["sha256"]}))
    return target


if __name__ == "__main__":
    build()
