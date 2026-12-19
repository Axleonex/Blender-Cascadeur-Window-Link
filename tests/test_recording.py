"""Capture invariants that do not need an installed Blender."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "src/cascadeur_bridge/workspace"
spec = importlib.util.spec_from_file_location("recording", SOURCE / "recording.py")
recording = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recording)


class TestCapture(unittest.TestCase):
    def setUp(self):
        self.rig = SimpleNamespace(pose=SimpleNamespace(bones={"root": None}))
        self.pose = {"root": [[1., 0., 0., 0.], [0., 1., 0., 0.],
                             [0., 0., 1., 0.], [0., 0., 0., 1.]]}

    def test_pass_counts_missing_frames_and_revisits(self):
        capture = recording.Capture(self.rig, -1)
        self.assertEqual(capture.gaps, 0)
        for frame in [6, 2, 6, 5]:
            capture.add(frame, self.pose)
        self.assertEqual((capture.count, capture.gaps, capture.repeats), (3, 2, 1))

    def test_bake_never_accepts_a_gap_duplicate_or_late_reply(self):
        bake = recording.Capture(self.rig, 1, 0, 123)
        self.assertEqual(bake.next_frame, 0)
        bake.add(0, self.pose)
        for frame in [0, 2, 123]:
            with self.assertRaises(ValueError):
                bake.add(frame, self.pose)
        self.assertEqual(bake.next_frame, 1)
        with self.assertRaises(ValueError):
            bake.commit(None)
        for frame in range(1, 124):
            bake.add(frame, self.pose)
        self.assertIsNone(bake.next_frame)
        self.assertEqual((bake.count, bake.gaps, bake.repeats), (124, 0, 0))
        with self.assertRaises(ValueError):
            bake.add(124, self.pose)

    def test_invalid_input_never_changes_capture(self):
        for bounds in [(-1, 3), (8, 5), (0, None), (0, 1048574)]:
            with self.assertRaises(ValueError):
                recording.Capture(self.rig, 1, *bounds)
        capture = recording.Capture(self.rig, 1)
        for frame in [False, 1.5, -1, 1048574]:
            with self.assertRaises(ValueError):
                capture.add(frame, self.pose)
        for pose in [{}, {"pelvis": self.pose["root"]}, {"root": [[0.]]},
                     {"root": [[float("nan")] * 4] * 4}]:
            with self.assertRaises(ValueError):
                capture.add(1, pose)
        self.assertEqual(capture.count, 0)
        with self.assertRaises(ValueError):
            capture.commit(None)

    def test_memory_limit_allows_revisit_but_never_silent_truncation(self):
        previous = recording.MAX_JOINT_SAMPLES
        self.addCleanup(setattr, recording, "MAX_JOINT_SAMPLES", previous)
        recording.MAX_JOINT_SAMPLES = 1
        with self.assertRaises(ValueError):
            recording.Capture(self.rig, 0, 0, 1)
        capture = recording.Capture(self.rig, 0)
        capture.add(0, self.pose)
        capture.add(0, self.pose)
        with self.assertRaises(ValueError):
            capture.add(1, self.pose)
        self.assertEqual(capture.count, 1)
