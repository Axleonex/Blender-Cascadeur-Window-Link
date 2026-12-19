"""Cascadeur-side live protocol. Real sockets and optional installed event managers."""
import importlib.util
import json
from pathlib import Path
import socket
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / "src/cascadeur_bridge"
spec = importlib.util.spec_from_file_location("live_sync", SOURCE / "csc_files/externals/live_sync.py")
live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live)
EVENTS = Path("C:/Program Files/Cascadeur/resources/scripts/python/events")


def scene_stub():
    scene = Mock()
    scene.frame = 3
    scene.get_current_frame.side_effect = lambda: scene.frame
    scene.set_current_frame.side_effect = lambda value: setattr(scene, "frame", value)
    model = scene.model_viewer()
    model.get_object_name.return_value = "root"
    bv = model.behaviour_viewer()
    bv.get_behaviours.return_value = [1]
    bv.get_behaviour_data.side_effect = lambda tr, field: field
    dv = model.data_viewer()
    dv.get_animation_size.return_value = 30
    value = Mock()
    value.to_rotation_matrix.return_value.tolist.return_value = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    dv.get_data_value.side_effect = lambda field, frame: (
        [100, 0, 0] if field == "global_position" else value)
    return scene


class LiveTests(unittest.TestCase):
    def test_bake_batch_is_bounded_and_inclusive(self):
        scene = scene_stub()
        for request in ([0, 6], [3, 2], [27, 30], [True, 2]):
            with self.assertRaises(ValueError):
                live.response(scene, {"root"}, request, {}, None)
        scene.set_current_frame.assert_not_called()
        batch = live.response(scene, {"root"}, [10, 13], {}, None)
        self.assertEqual([row["frame"] for row in batch["samples"]], [10, 11, 12, 13])

        self.assertEqual(scene.frame, 3)
        scene.model_viewer().data_viewer().get_data_value.side_effect = RuntimeError("lost")
        with self.assertRaises(RuntimeError):
            live.response(scene, {"root"}, [10, 13], {}, None)
        self.assertEqual(scene.frame, 3)

    def test_session_changes_on_joint_replacement(self):
        scene = scene_stub()
        request = {"bones": ["root"], "frame": None}
        request["resume"] = live.handshake(scene, request)["session"]
        scene.model_viewer().behaviour_viewer().get_behaviour_owner.return_value = "other"
        with self.assertRaisesRegex(ValueError, "changed"):
            live.handshake(scene, request)

    def test_reconnect_requires_existing_scene_and_rig(self):
        scene = scene_stub()
        request = {"bones": ["root"], "frame": 9, "resume": "stale-session"}
        with self.assertRaisesRegex(ValueError, "changed"):
            live.handshake(scene, request)
        scene.set_current_frame.assert_not_called()
        request.pop("resume")
        result = live.handshake(scene, request)
        request["resume"] = result["session"]
        self.assertEqual(live.handshake(scene, request)["session"], result["session"])
        other = scene_stub()
        with self.assertRaisesRegex(ValueError, "changed"):
            live.handshake(other, request)
        other.set_current_frame.assert_not_called()

    def test_bad_targets_never_seek(self):
        scene = scene_stub()
        for names in (["root", "root"], [], [3], [""]):
            with self.assertRaises(ValueError):
                live.handshake(scene, {"bones": names, "frame": 4})
        scene.set_current_frame.assert_not_called()

    def test_sample_and_scrub(self):
        scene = scene_stub()
        self.assertEqual(live.sample(scene, {"root"}, None)["frame"], 3)
        scene.set_current_frame.assert_not_called()
        result = live.sample(scene, {"root"}, 12)
        self.assertEqual(result["frame"], 12)
        self.assertEqual(result["pose"]["root"][0], [100, 0, 0])
        scene.modify.assert_not_called()

    def test_ambiguous_missing_and_bad_frames_never_seek(self):
        scene = scene_stub()
        with self.assertRaises(ValueError):
            live.sample(scene, {"other"}, 2)
        for frame in [-1, 30, "2", True]:
            with self.assertRaises(ValueError):
                live.sample(scene, {"root"}, frame)
        scene.model_viewer().behaviour_viewer().get_behaviours.return_value = [1, 2]
        with self.assertRaises(ValueError):
            live.sample(scene, {"root"}, 2)
        scene.set_current_frame.assert_not_called()

    def setUp(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        b.settimeout(1)
        self.peer = b
        self.client = SimpleNamespace(client_socket=a, close=a.close)

    def test_split_request_and_timeout(self):
        stream = live.Stream(self.client, None, {"root"})
        scene = scene_stub()
        self.peer.sendall(b"2".ljust(64) + b"1")
        stream.tick(scene)
        scene.set_current_frame.assert_not_called()
        self.peer.sendall(b"1")
        stream.tick(scene)
        size = int(self.peer.recv(64))
        self.assertEqual(json.loads(self.peer.recv(size))["frame"], 11)
        stream.deadline = 0
        stream.tick(scene)
        self.assertTrue(stream.closed)

    @unittest.skipUnless(EVENTS.is_dir(), "Cascadeur event runtime unavailable")
    def test_command_handshake_with_blender_transport(self):
        spec = importlib.util.spec_from_file_location("server", SOURCE / "utils/server_socket.py")
        server_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server_module)
        server = server_module.ServerSocket(port=0, timeout=3)
        self.addCleanup(server.close)
        scene = scene_stub()
        replies = []
        errors = []

        def blender():
            try:
                for request in ({"bones": ["root"], "frame": None}, 7, None):
                    server.send_message(request)
                    while True:
                        server.run()
                        msg = server.receive_message()
                        if msg is not None:
                            replies.append(msg)
                            break
                        time.sleep(0.002)
            except Exception as exc:
                errors.append(exc)
            finally:
                server.close()

        # Use the real command modules, in isolation from Cascadeur's Python process.
        with patch.dict(sys.modules, {"csc": Mock()}), patch.object(
                sys, "path", [str(EVENTS.parent), str(SOURCE / "csc_files")] + sys.path):
            import events
            from externals import client_socket, live_sync
            with patch.object(client_socket.configparser.ConfigParser, "getint", return_value=server.port):
                worker = threading.Thread(target=blender)
                worker.start()
                live_sync.run(scene)
                while worker.is_alive():
                    events.scene_idle_manager.run(scene)
                    worker.join(0.002)
                events.scene_idle_manager.run(scene)
                self.assertFalse(errors, errors)
                self.assertEqual([r["frame"] for r in replies], [3, 7, 7])
                scene.set_current_frame.assert_called_once_with(7)
                self.assertFalse(events.scene_idle_manager._callbacks)

    @unittest.skipUnless(EVENTS.is_dir(), "Cascadeur event runtime unavailable")
    def test_installed_idle_manager_and_safe_unsubscribe(self):
        # Import the shipping Python event classes without starting Cascadeur.
        with patch.dict(sys.modules, {"csc": Mock()}), patch.object(
                sys, "path", [str(EVENTS.parent)] + sys.path):
            import events
            stream = live.Stream(self.client, events, {"root"})
            stream.start()
            scene = scene_stub()
            self.peer.sendall(b"4".ljust(64) + b"null")
            events.scene_idle_manager.run(scene)
            size = int(self.peer.recv(64))
            self.assertEqual(json.loads(self.peer.recv(size))["frame"], 3)
            events.scene_activated_manager.run(scene)
            events.scene_idle_manager.run(scene)
            self.assertTrue(stream.closed)
            for manager, index in stream.subscriptions:
                self.assertNotIn(index, manager._callbacks)
