"""Regression: a busy foreign window must never block Blender's timer thread."""
from pathlib import Path
import ctypes
from ctypes import wintypes as W
import importlib.util
import subprocess
import sys
import time
import unittest


def busy_child():
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
    user.CreateWindowExW.restype = W.HWND
    hwnd = user.CreateWindowExW(0, "STATIC", "CBB busy-window fixture", 0x80000000,
                                0, 0, 200, 200, None, None, None, None)
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    print(int(hwnd), flush=True)
    # Deliberately do not service window messages. A synchronous cross-process
    # SetWindowPos/ShowWindow would wait for this simulated busy app.
    time.sleep(4)
    user.DestroyWindow.argtypes = [W.HWND]
    user.DestroyWindow(hwnd)


@unittest.skipUnless(sys.platform == "win32", "Windows native docking")
class NativeTests(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / "src/cascadeur_bridge/workspace/window_dock.py"
        spec = importlib.util.spec_from_file_location("cbb_native_test", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.native = module.NativeWindows()

    def test_preview_preserves_aspect_ratio(self):
        folder = Path(__file__).resolve().parents[1] / "src/cascadeur_bridge"
        sys.path.insert(0, str(folder))
        try:
            from workspace.preview import fit
            self.assertEqual(fit(900, 600, 1600, 800), (0, 75, 900, 525))
            self.assertEqual(fit(900, 600, 500, 500), (150, 0, 750, 600))
            self.assertEqual(fit(900, 600, 300, 200), (0, 0, 900, 600))
        finally:
            sys.path.pop(0)

    def test_splash_is_never_attached(self):
        native = self.native
        native.windows = lambda: [101, 102]
        native.text = lambda hwnd: "Cascadeur"
        native.get_long = lambda hwnd, index: 0x96000000 if hwnd == 101 else 0x97cf0000
        native.pid = lambda hwnd: 103
        native.process_identity = lambda pid: {"path": str(Path("cascadeur.exe").resolve()).lower()}
        self.assertEqual(native.cascadeur_windows("cascadeur.exe"), [(102, "Cascadeur")])

    def test_foreground_app_stays_above_dock_and_host(self):
        native = self.native
        u = native.u
        u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
        u.CreateWindowExW.restype = W.HWND
        u.DestroyWindow.argtypes = [W.HWND]
        rect = (-30000, -30000, 50, 50)
        def fixture():
            hwnd = u.CreateWindowExW(0x08000080, "STATIC", "CBB stacking fixture",
                                     0x80000000, *rect, None, None, None, None)
            self.assertTrue(hwnd)
            self.addCleanup(u.DestroyWindow, hwnd)
            return hwnd
        host, overlay, other = fixture(), fixture(), fixture()
        def above(hwnd):
            # Windows can insert hidden IME helper windows between siblings.
            for _ in range(64):
                hwnd = u.GetWindow(hwnd, 3)
                if not hwnd or u.IsWindowVisible(hwnd):
                    return hwnd
            self.fail("No visible sibling found")
        native.check(u.SetWindowPos(other, None, *rect, 0x0050))
        native.check(u.SetWindowPos(host, other, *rect, 0x0050))
        self.assertEqual(above(host), other)
        native.place(overlay, rect, host)
        self.assertTrue(u.IsWindowVisible(overlay))
        self.assertEqual(above(host), overlay)
        self.assertEqual(above(overlay), other)
        self.assertFalse(native.get_long(overlay, -20) & 8)
        # Bring the host back and check the dock follows without topmost.
        native.check(u.SetWindowPos(host, other, *rect, 0x0050))
        native.place(overlay, rect, host, moved=False)
        self.assertEqual(above(host), overlay)
        self.assertFalse(native.get_long(overlay, -20) & 8)

    def test_busy_foreign_window_does_not_block_host(self):
        child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--busy-child"],
            stdout=subprocess.PIPE, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            hwnd = int(child.stdout.readline().strip())
            native = self.native
            start = time.monotonic()
            native.place(hwnd, (0, 0, 200, 200), native.u.GetForegroundWindow())
            native.hide(hwnd)
            self.assertLess(time.monotonic() - start, 0.5,
                            "A busy Cascadeur window would block Blender")
            self.assertIsNone(child.poll(), "fixture exited before testing the busy state")
            child.wait(timeout=7)
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=3)
            child.stdout.close()


if __name__ == "__main__":
    if "--busy-child" in sys.argv:
        busy_child()
    else:
        unittest.main(verbosity=2)
