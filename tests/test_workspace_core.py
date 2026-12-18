"""Real loopback TCP and geometry regressions; no Blender dependency."""
from pathlib import Path
import importlib.util
import json
import socket
import tempfile
import time
import unittest
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / "src" / "cascadeur_bridge"


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, SOURCE / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


protocol = load("cbb_test_protocol", "utils/server_socket.py")
geometry = load("cbb_test_geometry", "workspace/geometry.py")
files = load("cbb_test_files", "utils/file_handling.py")


def frame(message):
    data = json.dumps(message, ensure_ascii=False).encode("utf-8")
    return str(len(data)).encode().ljust(64, b" ") + data


class DispatchTests(unittest.TestCase):
    def test_only_retry_before_accept_and_send_one_request(self):
        for missed in (True, False):
            server = protocol.ServerSocket(port=0, timeout=10)
            self.addCleanup(server.close)
            calls = []
            server.send_message({"take": 1})
            def launch():
                calls.append(1)
                return Mock(poll=lambda: 0)
            server.request_peer(launch)
            server._retry_at = 0
            if missed:
                server.run()
                server.run()
            with socket.create_connection(("127.0.0.1", server.port), 1) as peer:
                server.run()
                server.run()
                self.assertEqual(peer.recv(1024), frame({"take": 1}))
            self.assertEqual(len(calls), 2 if missed else 1)

    def test_limit_notifications_and_never_duplicate_running_editor(self):
        for code, expected in ((None, 1), (1, 1), (0, 4)):
            server = protocol.ServerSocket(port=0, timeout=20)
            self.addCleanup(server.close)
            launch = Mock(return_value=Mock(poll=lambda: code))
            server.request_peer(launch)
            for _ in range(12):
                server._retry_at = 0
                server.run()
            self.assertEqual(launch.call_count, expected)


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.server = protocol.ServerSocket(port=0, timeout=10)
        self.port = self.server.port
        self.peer = socket.create_connection(("127.0.0.1", self.port), timeout=1)
        self.server.run()

    def tearDown(self):
        self.peer.close()
        self.server.close()

    def test_fragmented_header_and_unicode_payload(self):
        response = ["ação/走る.fbx"]
        wire = frame(response)
        for i in range(len(wire)):
            self.peer.sendall(wire[i:i+1])
            self.server.run()
            received = self.server.receive_message()
            if i < len(wire) - 1:
                self.assertIsNone(received)
        self.assertEqual(received, response)

    def test_silent_peer_does_not_block(self):
        start = time.monotonic()
        for _ in range(1000):
            self.server.run()
            self.assertIsNone(self.server.receive_message())
        self.assertLess(time.monotonic() - start, 0.5)

    def test_outbound_message_and_complete_then_closed_peer(self):
        self.server.send_message({"test": "ação"})
        self.server.run()
        data = self.peer.recv(1000)
        self.assertEqual(json.loads(data[64:].decode()), {"test": "ação"})
        self.peer.sendall(frame("SUCCESS"))
        self.peer.shutdown(socket.SHUT_WR)
        self.server.run()
        self.assertEqual(self.server.receive_message(), "SUCCESS")

    def test_partial_payload_disconnect(self):
        self.peer.sendall(frame("SUCCESS")[:-2])
        self.server.run()
        self.peer.shutdown(socket.SHUT_WR)
        with self.assertRaises(ConnectionError):
            self.server.run()

    def test_message_size_and_invalid_header(self):
        self.peer.sendall(b"999999999".ljust(64, b" "))
        with self.assertRaises(ValueError):
            self.server.run()

    def test_invalid_json(self):
        self.peer.sendall(b"1".ljust(64, b" ") + b"{")
        self.server.run()
        with self.assertRaises(json.JSONDecodeError):
            self.server.receive_message()

    def test_deadline_and_idempotent_close(self):
        self.server.deadline = 0
        with self.assertRaises(TimeoutError):
            self.server.run()
        self.server.close()
        self.server.close()
        with self.assertRaises(ConnectionError):
            self.server.run()

    def test_port_is_exclusive(self):
        with self.assertRaises(OSError):
            protocol.ServerSocket(port=self.port)


class GeometryTests(unittest.TestCase):
    def test_bottom_left_to_screen_top_left(self):
        self.assertEqual(geometry.viewport_rectangle((0, 100, 800, 700), [],
            (1000, 900), (20, 30, 1000, 900)), (22, 132, 796, 696))

    def test_overlapping_sidebar_and_toolbar(self):
        self.assertEqual(geometry.viewport_rectangle((0, 0, 1000, 800),
            [(0, 0, 40, 800), (700, 0, 300, 800)],
            (1000, 900), (0, 0, 1000, 900)), (42, 102, 656, 796))

    def test_mixed_dpi_negative_monitor_origin(self):
        self.assertEqual(geometry.viewport_rectangle((0, 100, 800, 700), [],
            (1000, 900), (-1500, -300, 1500, 1350)), (-1497, -147, 1194, 1044))

    def test_collapsed_and_invalid_dimensions(self):
        self.assertIsNone(geometry.viewport_rectangle((0, 0, 100, 100), [],
            (1000, 900), (0, 0, 1000, 900)))
        self.assertIsNone(geometry.viewport_rectangle((0, 0, 800, 700), [],
            (0, 900), (0, 0, 1000, 900)))

    def test_overlapping_header_and_tool_header_remain_clickable(self):
        self.assertEqual(geometry.viewport_rectangle((2, 95, 1574, 888),
            [(2, 957, 1574, 26), (2, 931, 1574, 26), (1296, 95, 280, 836)],
            (1920, 1009), (0, 23, 1920, 1009)), (4, 103, 1290, 832))


class FileTests(unittest.TestCase):
    def test_temp_paths_are_unique_and_confined(self):
        a, b = files.get_export_path(), files.get_export_path()
        self.assertNotEqual(a, b)
        Path(a).write_bytes(b"fixture")
        try:
            self.assertEqual(files.validate_transfer_file(a), str(Path(a).resolve()))
        finally:
            Path(a).unlink()

    def test_outside_file_is_rejected_without_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "keep.fbx"
            p.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                files.validate_transfer_file(str(p))
            self.assertTrue(p.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
