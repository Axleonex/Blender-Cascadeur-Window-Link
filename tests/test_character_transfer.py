"""Offline safety and connector identity checks for guided character exchange."""
import importlib.util
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / "src/cascadeur_bridge"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, SOURCE / path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {name: module}):
        spec.loader.exec_module(module)
    return module


ct = load("character_transfer", "workspace/character_transfer.py")


class CharacterTests(unittest.TestCase):
    tree = {"Root": (None, (0., 1.)), "Head": ("Root", (1., 0.))}

    def test_scene_and_skeleton_both_required(self):
        for other in (("different", self.tree), ("a", {}), ("a", {"Root": None})):
            self.assertFalse(ct.same_transfer_target(("a", self.tree), other))
        self.assertFalse(ct.same_transfer_target(("", self.tree), ("", self.tree)))
        self.assertTrue(ct.same_transfer_target(("a", self.tree), ("a", self.tree)))

    def test_hierarchy_and_pose(self):
        for changed, text in [((None, (1., 0.)), "parent"),
                              (("Root", (0.5, 0.)), "rest pose"),
                              (("Root", (float("nan"), 0.)), "rest pose")]:
            self.assertIn(text, ct.difference(self.tree, dict(self.tree, Head=changed)))
        self.assertIn("Missing", ct.difference(self.tree, {}))
        self.assertIn("Unexpected", ct.difference({}, self.tree))
        self.assertFalse(ct.difference(self.tree, self.tree))

    def test_unused_groups_do_not_block(self):
        mesh = SimpleNamespace(vertex_groups=[SimpleNamespace(index=0, name="mask")])
        # No vertex data is available. Unrelated groups must skip that scan.
        self.assertIsNone(ct.lost_weight(mesh, {"display"}))
        mesh.vertex_groups.append(SimpleNamespace(index=1, name="display"))
        influence = SimpleNamespace(group=1, weight=0)
        vertex = SimpleNamespace(groups=[SimpleNamespace(group=0, weight=1), influence])
        mesh.data = SimpleNamespace(vertices=[vertex])
        self.assertIsNone(ct.lost_weight(mesh, {"display"}))
        influence.weight = 0.01
        self.assertEqual("display", ct.lost_weight(mesh, {"display"}))

    def test_select_rig_requires_exactly_one_candidate(self):
        mesh = SimpleNamespace(type="MESH")
        rig = SimpleNamespace(type="ARMATURE")
        context = SimpleNamespace(selectable_objects=[mesh])
        self.assertIsNone(ct.single_selectable_rig(context))
        context.selectable_objects.append(rig)
        self.assertIs(ct.single_selectable_rig(context), rig)
        # The last object has no type. Finding a second rig must end the search.
        context.selectable_objects.extend([SimpleNamespace(type="ARMATURE"), object()])
        self.assertIsNone(ct.single_selectable_rig(context))

    def test_baked_object_keys_must_be_constant_between_samples(self):
        first = SimpleNamespace(co=SimpleNamespace(y=1), interpolation="BEZIER",
                                handle_right=SimpleNamespace(y=1))
        last = SimpleNamespace(co=SimpleNamespace(y=1), interpolation="LINEAR",
                               handle_left=SimpleNamespace(y=1))
        curve = SimpleNamespace(keyframe_points=[first, last], modifiers=[], sampled_points=[])
        self.assertTrue(ct.constant_channel(curve))
        last.handle_left.y = 2
        self.assertFalse(ct.constant_channel(curve))
        last.handle_left.y = 1
        for field in ("modifiers", "sampled_points"):
            setattr(curve, field, [object()])
            self.assertFalse(ct.constant_channel(curve))
            setattr(curve, field, [])
        last.co.y = float("nan")
        self.assertFalse(ct.constant_channel(curve))

    def test_rest_drift_with_scaled_fbx_armature(self):
        rest = [float(i % 5 == 0) for i in range(16)]
        world = rest.copy()
        world[0] = world[5] = world[10] = 0.01
        incoming = rest.copy()
        incoming[3], incoming[1] = 0.00548, 0.000236
        self.assertTrue(ct.same_rest(rest, incoming, world))
        self.assertFalse(ct.same_rest(rest, incoming, None))
        self.assertFalse(ct.same_rest(rest, incoming, rest))
        for index, value in ((3, 0.011), (1, 0.001), (7, float("nan"))):
            changed = incoming.copy()
            changed[index] = value
            self.assertFalse(ct.same_rest(rest, changed, world))

    def test_moving_object_channel(self):
        source = SimpleNamespace(pose=SimpleNamespace(bones=[]))
        curve = SimpleNamespace(data_path="location", modifiers=[], sampled_points=[], keyframe_points=[
            SimpleNamespace(co=SimpleNamespace(y=v), interpolation="LINEAR") for v in (0, 1)])
        with self.assertRaisesRegex(ValueError, "Moving armature"):
            ct.validate_channels(source, [curve])


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        package = ModuleType("character_test")
        package.commons = Mock()
        package.live_sync = load("character_test.live_sync", "csc_files/externals/live_sync.py")
        native = ModuleType("csc")
        native.app = Mock()
        scope = patch.dict(sys.modules, {
            "character_test": package, "character_test.client_socket": Mock(),
            "character_test.live_sync": package.live_sync, "csc": native})
        scope.start()
        self.addCleanup(scope.stop)
        self.cmd = load("character_test.exchange", "csc_files/externals/exchange.py")
        self.manager = native.app.get_application().get_scene_manager()
        self.view = self.manager.current_scene()
        self.view.name.return_value = "Example"
        self.domain = self.view.domain_scene()
        model = self.domain.model_viewer()
        self.viewer = model.behaviour_viewer()
        self.viewer.get_behaviours.return_value = [1]
        self.viewer.get_behaviour_owner.side_effect = lambda x: x
        model.get_object_name.return_value = "hips"
        self.expected = self.cmd._character(self.view, ["hips"])

    def test_accept_same_scene_after_rename(self):
        self.assertEqual(self.cmd._verify(self.manager, self.expected), self.expected)
        self.view.name.return_value = "Renamed"
        self.assertEqual(self.cmd._verify(self.manager, self.expected)["session"], self.expected["session"])

    def test_same_names_other_scene(self):
        other = Mock()
        other.model_viewer.return_value = self.domain.model_viewer()
        self.view.domain_scene.return_value = other
        with self.assertRaisesRegex(ValueError, "scene or joints"):
            self.cmd._verify(self.manager, self.expected)
        self.view.domain_scene.return_value = self.domain
        self.assertEqual(self.cmd._verify(self.manager, self.expected), self.expected)

    def test_joint_replaced(self):
        self.viewer.get_behaviours.return_value = [2]
        with self.assertRaisesRegex(ValueError, "scene or joints"):
            self.cmd._verify(self.manager, self.expected)

    def test_duplicate_joints(self):
        self.viewer.get_behaviours.return_value = [1, 2]
        with self.assertRaisesRegex(ValueError, "Multiple"):
            self.cmd._verify(self.manager, self.expected)

    def test_guided_send_and_pull_and_duplicate_send(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "cascadeur_bridge"
            root.mkdir()
            path = root / "character.fbx"
            path.write_bytes(b"model")
            client = self.cmd.ClientSocket.return_value
            client.receive_message.return_value = {
                "file_path": str(path), "joints": ["hips"], "import_method": "import_model"}
            self.viewer.get_behaviours.return_value = []
            loader = Mock()
            def add_joint(_):
                self.viewer.get_behaviours.return_value = [1]
            loader.import_model.side_effect = add_joint
            self.cmd.commons.get_export_path.return_value = str(root / "result.fbx")
            loader.export_all_objects.side_effect = lambda target: Path(target).write_bytes(b"take")
            with patch.object(self.cmd, "_loader", return_value=loader), patch.object(
                    tempfile, "gettempdir", return_value=directory):
                self.cmd.import_scene(Mock())
                sent = client.send_message.call_args.args[0]
                self.assertEqual(sent, self.expected)
                self.cmd.import_scene(Mock())
                self.assertIn("error", client.send_message.call_args.args[0])
                loader.import_model.assert_called_once()
                client.receive_message.return_value = sent
                self.cmd.export_scenes(Mock())
                result = client.send_message.call_args.args[0]
                self.assertEqual(sent["session"], result["session"])
                self.assertEqual(Path(result["files"][0]).read_bytes(), b"take")

    def test_wrong_scene_prevents_export(self):
        client = self.cmd.ClientSocket.return_value
        client.receive_message.return_value = dict(self.expected, session="other")
        with patch.object(self.cmd, "_loader") as loader:
            self.cmd.export_scenes(Mock())
            loader.assert_not_called()
            self.assertIn("error", client.send_message.call_args.args[0])
