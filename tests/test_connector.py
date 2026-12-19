"""Connector setup must work without writing to Program Files or replacing custom paths."""
import importlib.util
import json
from pathlib import Path
import stat
import tempfile
import unittest
import zipfile
from unittest.mock import patch

source = Path(__file__).resolve().parents[1] / "src/cascadeur_bridge"
spec = importlib.util.spec_from_file_location("connector", source / "utils/connector.py")
connector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(connector)


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "CascadeurBlenderLink" / "python"
        self.settings = Path(tmp.name) / "settings.json"
        self.original = {"ScriptsDir": "custom", "Python": {"Path": ["other"], "Commands": ["commands"]}}
        self.settings.write_text(json.dumps(self.original))
        self.dest = self.root / "cascadeur_bridge"

    def install(self):
        return connector.install(self.root, 48152, self.settings)

    def test_readonly_settings_backup_and_repeat(self):
        before = self.settings.read_bytes()
        self.settings.chmod(stat.S_IREAD)
        self.assertTrue(self.install())
        self.assertFalse(self.settings.stat().st_mode & stat.S_IWRITE)
        expected = self.original
        expected["Python"]["Path"].append(self.root.as_posix())
        self.assertEqual(json.loads(self.settings.read_bytes()), expected)
        self.assertFalse(self.install())
        backups = list(self.root.parent.glob("backup-*/settings.json"))
        self.assertEqual([p.read_bytes() for p in backups], [before])
        connector.check(self.root, 48152, self.settings)

    def test_upgrade_214_keeps_port_and_custom_settings(self):
        archive = source.parents[1] / "dist/Cascadeur-Blender-Link-2.1.4.zip"
        self.dest.mkdir(parents=True)
        prefix = "cascadeur_bridge/csc_files/externals/"
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if name.startswith(prefix) and name.endswith(".py"):
                    (self.dest / Path(name).name).write_bytes(z.read(name))
        old = (self.dest / "live_sync.py").read_bytes()
        self.original["Python"]["Path"].append(self.root.as_posix())
        self.settings.write_text(json.dumps(self.original))
        config = self.settings.read_bytes()
        (self.dest / "settings.cfg").write_bytes(b"[Addon Settings]\nport = 50801\n\n")
        with self.assertRaisesRegex(ValueError, "Install Connector"):
            connector.check(self.root, 50801, self.settings)
        self.assertFalse(connector.install(self.root, 50801, self.settings))
        connector.check(self.root, 50801, self.settings)
        self.assertEqual(self.settings.read_bytes(), config)
        self.assertEqual([p.read_bytes() for p in self.root.parent.glob("backup-*/live_sync.py")], [old])

    def test_partial_install_and_repair(self):
        self.install()
        (self.dest / "live_sync.py").unlink()
        with self.assertRaises(ValueError):
            connector.check(self.root, 48152, self.settings)
        self.assertFalse(self.install())
        connector.check(self.root, 48152, self.settings)
        (self.dest / "temp_importer.py").write_bytes(b"out of date")
        with self.assertRaises(ValueError):
            connector.check(self.root, 48152, self.settings)
        self.assertFalse(self.install())
        with self.assertRaisesRegex(ValueError, "port"):
            connector.check(self.root, 50000, self.settings)

    def test_rename_preserves_custom_paths_and_replaces_old_entry_once(self):
        old = self.root.parent.parent / "BlenderCascadeurPorter" / "python"
        self.original["Python"]["Path"] = ["first", str(old), "last", str(self.root)]
        self.settings.write_text(json.dumps(self.original))
        self.assertTrue(self.install())
        config = json.loads(self.settings.read_bytes())
        self.assertEqual(config["Python"]["Path"], ["first", self.root.as_posix(), "last"])
        self.assertFalse(self.install())

    def test_malformed_settings_never_replaced(self):
        for raw in (b"{", b"[]", b'{"Python":{"Path":"other"}}'):
            self.settings.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.install()
            self.assertEqual(raw, self.settings.read_bytes())
            self.assertFalse(self.dest.exists())

    def test_rollback_preserves_existing_commands(self):
        self.dest.mkdir(parents=True)
        old = self.dest / "exchange.py"
        old.write_bytes(b"old")
        replace = connector._replace

        def fail_settings(path, data):
            if path == self.settings:
                raise PermissionError()
            replace(path, data)

        with patch.object(connector, "_replace", fail_settings), self.assertRaises(PermissionError):
            self.install()
        self.assertEqual([old], list(self.dest.iterdir()))
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual(json.loads(self.settings.read_bytes()), self.original)

    def test_explicit_commands_folder_is_independent(self):
        before = self.settings.read_bytes()
        self.assertFalse(connector.install(self.root, 48152))
        connector.check(self.root, 48152)
        self.assertEqual(self.settings.read_bytes(), before)

    def test_missing_user_settings(self):
        self.settings.unlink()
        with self.assertRaisesRegex(ValueError, "Open Cascadeur"):
            self.install()
        self.assertFalse(self.dest.exists())
