"""Install Cascadeur commands without changing the application's ScriptsDir."""
import configparser
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

PACKAGE = "cascadeur_bridge"
SOURCE = Path(__file__).resolve().parents[1] / "csc_files" / "externals"
FILES = ("__init__.py", "client_socket.py", "commons.py", "exchange.py",
         "live_sync.py", "scene_channels.py", "temp_batch_exporter.py", "temp_exporter.py", "temp_importer.py")


def user_paths():
    local = os.environ.get("LOCALAPPDATA")
    if sys.platform == "win32" and local:
        base = Path(local)
        return (base / "CascadeurBlenderLink" / "python",
                base / "Nekki Limited" / "Cascadeur" / "settings.json")
    return None, None


def _paths(config):
    if not isinstance(config, dict) or not isinstance(config.setdefault("Python", {}), dict):
        raise ValueError("Invalid Cascadeur Python settings. No settings changed.")
    paths = config["Python"].setdefault("Path", [])
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        raise ValueError("Cascadeur Python.Path must be a list of paths.")
    return paths


def registered(settings, root):
    if not settings.is_file():
        return False
    return any(Path(p) == root for p in _paths(json.loads(settings.read_bytes())))


def _replace(path, contents):
    """Write alongside the destination. Cascadeur ships some settings read-only."""
    mode = path.stat().st_mode if path.exists() else None
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(contents)
        except Exception:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if mode is not None:
            tmp.chmod(mode)
        if os.name == "nt" and mode is not None and not mode & stat.S_IWRITE:
            path.chmod(mode | stat.S_IWRITE)
        try:
            os.replace(tmp, path)
        finally:
            if mode is not None and path.exists():
                path.chmod(mode)
    finally:
        if tmp.exists():
            tmp.chmod(stat.S_IWRITE | stat.S_IREAD)
            tmp.unlink()


def install(root, port, settings=None):
    """Return whether Cascadeur needs a restart to discover a new search path."""
    root = Path(root)
    target = root / PACKAGE
    changes = {}
    for name in FILES:
        changes[target / name] = (SOURCE / name).read_bytes()
    changes[target / "settings.cfg"] = f"[Addon Settings]\nport = {int(port)}\n\n".encode()
    restart = False
    if settings is not None:
        if not settings.is_file():
            raise ValueError("Open Cascadeur once, close it, then click Install Connector.")
        original = settings.read_bytes()
        config = json.loads(original)
        paths = _paths(config)
        # Preserve the search order when upgrading the pre-release Windows
        # connector. A stale entry ahead of the new one loads the old commands.
        previous = root.parent.parent / "BlenderCascadeurPorter" / "python"
        updated = []
        found = False
        for path in paths:
            if Path(path) in (root, previous):
                if not found:
                    updated.append(root.as_posix())
                found = True
            else:
                updated.append(path)
        if not found:
            updated.append(root.as_posix())
        if paths != updated:
            paths[:] = updated
            changes[settings] = (json.dumps(config, indent=4, ensure_ascii=False) + "\n").encode()
            restart = True

    target.mkdir(parents=True, exist_ok=True)
    pending = {}
    for path, data in changes.items():
        if path.is_symlink():
            raise ValueError(f"Refusing to replace a linked file: {path}")
        old = path.read_bytes() if path.exists() else None
        if old != data:
            pending[path] = old
    if restart and pending.get(settings) != original:
        raise RuntimeError("Cascadeur settings changed. Retry installation.")
    # Keep backups outside the command package so Cascadeur won't load them.
    if any(old is not None for old in pending.values()):
        parent = root.parent if settings is not None else Path.home() / ".cascadeur-blender-link"
        parent.mkdir(parents=True, exist_ok=True)
        backup = Path(tempfile.mkdtemp(dir=parent, prefix="backup-"))
        for path, old in pending.items():
            if old is not None:
                (backup / path.name).write_bytes(old)
    written = []
    try:
        for path, old in pending.items():
            if (path.read_bytes() if path.exists() else None) != old:
                raise RuntimeError(f"{path.name} changed. Retry installation.")
            _replace(path, changes[path])
            written.append(path)
        for path, data in changes.items():
            if path.read_bytes() != data:
                raise RuntimeError(f"Could not verify {path.name}.")
    except Exception:
        for path in reversed(written):
            if path.exists() and path.read_bytes() == changes[path]:
                if pending[path] is None:
                    path.unlink()
                else:
                    _replace(path, pending[path])
        raise
    return restart


def check(root, port, settings=None):
    """Validate on use so a partial install fails before opening a transfer."""
    folder = Path(root) / PACKAGE
    if not all((folder / name).is_file() and (folder / name).read_bytes() == (SOURCE / name).read_bytes()
               for name in FILES) or (
            settings is not None and not registered(settings, Path(root))):
        raise ValueError("Click Install Connector in Blender Cascadeur Window Link, then restart Cascadeur.")
    config = configparser.ConfigParser(interpolation=None)
    try:
        config.read(folder / "settings.cfg", encoding="utf-8")
        installed = config.getint("Addon Settings", "port", fallback=None)
    except (configparser.Error, ValueError):
        installed = None
    if installed != port:
        raise ValueError(f"Connector port mismatch. Click Install Connector to use port {port}.")
