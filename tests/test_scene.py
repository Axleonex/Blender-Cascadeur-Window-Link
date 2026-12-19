"""Check the optional model-only GLB command without loading either application."""
import importlib.util
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import uuid


def load_exchange():
    source = Path(__file__).resolve().parents[1] / "src/cascadeur_bridge/csc_files/externals/exchange.py"
    spec = importlib.util.spec_from_file_location("link_test.exchange", source)
    module = importlib.util.module_from_spec(spec)
    package = ModuleType("link_test")
    package.commons = Mock()
    with patch.dict(sys.modules, {"link_test": package, "link_test.client_socket": Mock(), "csc": Mock()}):
        spec.loader.exec_module(module)
    return module


class GLBTests(unittest.TestCase):
    def setUp(self):
        self.cmd = load_exchange()
        self.scene = Mock()
        self.client = self.cmd.ClientSocket.return_value
        self.glb = SimpleNamespace(ImportOptions=SimpleNamespace, ExportOptions=SimpleNamespace,
                                   process_export=Mock(), process_import=Mock())
        self.cmd.csc.glb = self.glb
        self.presenter = self.cmd.csc.app.get_application().get_scene_manager().current_scene()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "cascadeur_bridge"
        self.root.mkdir()
        self.token = uuid.uuid4().hex
        self.path = self.root / ("model-" + self.token + ".glb")
        patcher = patch.object(self.cmd.tempfile, "gettempdir", return_value=tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def invoke(self, direction, token=None):
        self.client.receive_message.return_value = {direction + "_method": "glb_model",
                                                    "token": token or self.token}
        if direction == "export":
            self.cmd.export_scenes(self.scene)
        else:
            self.cmd.import_scene(self.scene)
        self.client.close.assert_called_once()
        return self.client.send_message.call_args.args[0]

    def test_cascadeur_receives_model_in_centimetres(self):
        self.path.write_bytes(b"glTF" + bytes(16))
        self.assertEqual(self.invoke("import"), "SUCCESS")
        scene, path, options = self.glb.process_import.call_args.args
        manager = self.cmd.csc.app.get_application().get_scene_manager()
        blank = manager.create_application_scene.return_value
        manager.set_current_scene.assert_called_once_with(blank)
        self.assertEqual(scene, blank.domain_scene())
        self.assertEqual(Path(path), self.path)
        self.assertEqual(options.scale_factor, 100)
        self.assertTrue(options.include_objects and options.throw_exception)
        self.assertFalse(options.include_animation or options.is_update_mode)

    def test_cascadeur_writes_model_in_metres(self):
        self.glb.process_export.side_effect = lambda s, p, o: Path(p).write_bytes(b"glTF" + bytes(16))
        self.assertEqual(self.invoke("export"), "SUCCESS")
        scene, path, options = self.glb.process_export.call_args.args
        self.assertEqual(scene, self.presenter.domain_scene())
        self.cmd.csc.app.get_application().get_scene_manager().create_application_scene.assert_not_called()
        self.assertEqual(Path(path), self.path)
        self.assertTrue(options.throw_exception)
        self.assertFalse(options.include_animation)
        self.assertEqual(options.scale_factor, 0.01)

    def test_missing_api_explicit_fbx_fallback(self):
        self.cmd.csc.glb = None
        self.assertIn("FBX", self.invoke("export")["error"])
        self.cmd.commons.get_export_path.assert_not_called()

    def test_failed_new_scene_cannot_overwrite_current(self):
        self.path.write_bytes(b"glTF" + bytes(16))
        manager = self.cmd.csc.app.get_application().get_scene_manager()
        manager.create_application_scene.return_value = self.presenter
        self.assertIn("error", self.invoke("import"))
        self.glb.process_import.assert_not_called()

    def test_fbxs_still_follow_existing_import_path(self):
        model = self.root / "selected.fbx"
        model.write_bytes(b"mock")
        self.client.receive_message.return_value = {"import_method": "import_model",
                                                    "file_path": str(model)}
        with patch.object(self.cmd, "_loader") as loader:
            self.cmd.import_scene(self.scene)
        loader.return_value.import_model.assert_called_once_with(str(model))
        self.client.send_message.assert_called_once_with("SUCCESS")
        self.glb.process_import.assert_not_called()

    def test_reject_missing_file(self):
        self.assertIn("error", self.invoke("export"))

    def test_reject_traversal(self):
        self.assertIn("error", self.invoke("import", "../../outside"))
        self.glb.process_import.assert_not_called()

    def test_no_overwrite(self):
        self.path.write_bytes(b"existing")
        self.assertIn("error", self.invoke("export"))
        self.glb.process_export.assert_not_called()
        self.assertEqual(self.path.read_bytes(), b"existing")
