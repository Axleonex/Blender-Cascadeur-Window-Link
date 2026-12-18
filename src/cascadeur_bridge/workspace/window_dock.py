"""Reversible Windows window docking; no bpy, input injection or UI thread hooks.

The foreign Qt/OpenGL window stays top-level. In particular, do not SetParent
or attach input queues: those can change DPI contexts or couple app lifetimes.
"""
import ctypes
from ctypes import wintypes as W
import os
from pathlib import Path
import sys


class POINT(ctypes.Structure):
    _fields_ = [("x", W.LONG), ("y", W.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [("left", W.LONG), ("top", W.LONG),
                ("right", W.LONG), ("bottom", W.LONG)]


class PLACEMENT(ctypes.Structure):
    _fields_ = [("length", W.UINT), ("flags", W.UINT), ("showCmd", W.UINT),
                ("ptMinPosition", POINT), ("ptMaxPosition", POINT),
                ("rcNormalPosition", RECT)]


class NativeWindows:
    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("Live workspace docking is available on Windows only.")
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "GetForegroundWindow": ([], W.HWND),
            "SetForegroundWindow": ([W.HWND], W.BOOL),
            "IsWindow": ([W.HWND], W.BOOL),
            "IsWindowVisible": ([W.HWND], W.BOOL),
            "IsIconic": ([W.HWND], W.BOOL),
            "GetWindowThreadProcessId": ([W.HWND, ctypes.POINTER(W.DWORD)], W.DWORD),
            "GetWindowTextW": ([W.HWND, W.LPWSTR, ctypes.c_int], ctypes.c_int),
            "GetClassNameW": ([W.HWND, W.LPWSTR, ctypes.c_int], ctypes.c_int),
            "GetWindow": ([W.HWND, W.UINT], W.HWND),
            "GetWindowRect": ([W.HWND, ctypes.POINTER(RECT)], W.BOOL),
            "GetClientRect": ([W.HWND, ctypes.POINTER(RECT)], W.BOOL),
            "ClientToScreen": ([W.HWND, ctypes.POINTER(POINT)], W.BOOL),
            "GetWindowPlacement": ([W.HWND, ctypes.POINTER(PLACEMENT)], W.BOOL),
            "SetWindowPlacement": ([W.HWND, ctypes.POINTER(PLACEMENT)], W.BOOL),
            "ShowWindow": ([W.HWND, ctypes.c_int], W.BOOL),
            "ShowWindowAsync": ([W.HWND, ctypes.c_int], W.BOOL),
            "SetWindowPos": ([W.HWND, W.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, W.UINT], W.BOOL),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(self.u, name)
            fn.argtypes, fn.restype = args, result
        self.get_long = getattr(self.u, "GetWindowLongPtrW", self.u.GetWindowLongW)
        self.set_long = getattr(self.u, "SetWindowLongPtrW", self.u.SetWindowLongW)
        self.get_long.argtypes = [W.HWND, ctypes.c_int]
        self.get_long.restype = ctypes.c_ssize_t
        self.set_long.argtypes = [W.HWND, ctypes.c_int, ctypes.c_ssize_t]
        self.set_long.restype = ctypes.c_ssize_t
        self.k.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        self.k.OpenProcess.restype = W.HANDLE
        self.k.CloseHandle.argtypes = [W.HANDLE]
        self.k.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR,
                                                     ctypes.POINTER(W.DWORD)]
        self.k.QueryFullProcessImageNameW.restype = W.BOOL
        self.k.GetProcessTimes.argtypes = [W.HANDLE] + [ctypes.POINTER(W.FILETIME)] * 4
        self.k.GetProcessTimes.restype = W.BOOL

    @staticmethod
    def check(result):
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
        return result

    def pid(self, hwnd):
        pid = W.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def process_identity(self, pid):
        handle = self.k.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            path = ctypes.create_unicode_buffer(32768)
            size = W.DWORD(len(path))
            if not self.k.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                return None
            times = [W.FILETIME() for _ in range(4)]
            if not self.k.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None
            created = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
            return {"pid": pid, "path": os.path.normcase(os.path.realpath(path.value)),
                    "created": created}
        finally:
            self.k.CloseHandle(handle)

    def text(self, hwnd, class_name=False):
        buf = ctypes.create_unicode_buffer(1024)
        (self.u.GetClassNameW if class_name else self.u.GetWindowTextW)(hwnd, buf, len(buf))
        return buf.value

    def windows(self):
        windows = []
        callback_type = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

        @callback_type
        def collect(hwnd, _):
            if self.u.IsWindowVisible(hwnd) and not self.u.GetWindow(hwnd, 4):
                windows.append(int(hwnd))
            return True

        self.u.EnumWindows.argtypes = [callback_type, W.LPARAM]
        self.u.EnumWindows.restype = W.BOOL
        self.check(self.u.EnumWindows(collect, 0))
        return windows

    def cascadeur_windows(self, executable):
        expected = os.path.normcase(os.path.realpath(executable))
        result = []
        for hwnd in self.windows():
            title = self.text(hwnd)
            if "cascadeur" not in title.lower():
                continue
            # Cascadeur's splash uses the same title and process as the editor.
            # Wait for its resizable main window before taking a restore snapshot.
            if not self.get_long(hwnd, -16) & 0x00040000:  # WS_THICKFRAME
                continue
            identity = self.process_identity(self.pid(hwnd))
            if identity and identity["path"] == expected:
                result.append((hwnd, title))
        return result

    def blender_window(self):
        candidates = [h for h in self.windows() if self.pid(h) == os.getpid()
                      and self.text(h, True).startswith("GHOST")]
        foreground = int(self.u.GetForegroundWindow() or 0)
        if foreground in candidates:
            return foreground
        if len(candidates) == 1:
            return candidates[0]
        raise RuntimeError("Click the intended Blender window and attach again.")

    def snapshot(self, hwnd):
        placement = PLACEMENT()
        placement.length = ctypes.sizeof(placement)
        self.check(self.u.GetWindowPlacement(hwnd, ctypes.byref(placement)))
        identity = self.process_identity(self.pid(hwnd))
        if not identity:
            raise RuntimeError("Cannot inspect Cascadeur. Run both applications as the same user.")
        return {"hwnd": hwnd, "identity": identity, "style": self.get_long(hwnd, -16),
                "exstyle": self.get_long(hwnd, -20),
                "placement": list(bytes(placement))}

    def valid(self, snapshot):
        hwnd = snapshot["hwnd"]
        return (bool(self.u.IsWindow(hwnd)) and self.pid(hwnd) == snapshot["identity"]["pid"]
                and self.process_identity(self.pid(hwnd)) == snapshot["identity"])

    def _style(self, hwnd, index, value):
        ctypes.set_last_error(0)
        old = self.set_long(hwnd, index, value)
        if old == 0 and ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error())

    def dock(self, snapshot):
        if not self.valid(snapshot):
            raise RuntimeError("The selected Cascadeur window has closed.")
        hwnd = snapshot["hwnd"]
        self.u.ShowWindowAsync(hwnd, 9)
        frame = 0x00C00000 | 0x00040000 | 0x00020000 | 0x00010000 | 0x00080000
        self._style(hwnd, -16, snapshot["style"] & ~(frame | 0x21000000))
        # Clear existing topmost state, without making it an owned or child window.
        self.check(self.u.SetWindowPos(hwnd, W.HWND(-2), 0, 0, 0, 0, 0x4033))

    def hide(self, hwnd):
        self.u.ShowWindowAsync(hwnd, 0)

    def show_editor(self, hwnd):
        # Only on explicit request. SW_SHOW preserves an existing maximized view.
        self.u.ShowWindowAsync(hwnd, 9 if self.u.IsIconic(hwnd) else 5)
        self.u.SetForegroundWindow(hwnd)

    def place(self, hwnd, rect, host, moved=True):
        """Keep Cascadeur just above its host, below any application covering it."""
        previous = self.u.GetWindow(host, 3)  # GW_HWNDPREV
        foreground = self.u.GetForegroundWindow()
        # Don't send an active Cascadeur window behind other desktop windows.
        keep_order = previous == hwnd or foreground == hwnd
        if keep_order and not moved and self.u.IsWindowVisible(hwnd):
            return
        flags = 0x4000 | 0x0010 | 0x0040 | 0x0200  # async, no activation, show, no owner reorder
        if keep_order:
            flags |= 0x0004  # SWP_NOZORDER
        # Inserting after a topmost window would make Cascadeur globally topmost.
        # HWND_TOP (0) instead puts it first among ordinary windows.
        anchor = None
        if previous and not keep_order and not (self.get_long(previous, -20) & 8):
            anchor = previous
        if not self.u.SetWindowPos(hwnd, anchor, *rect, flags):
            error = ctypes.get_last_error()
            if anchor and not self.u.IsWindow(anchor):
                return  # A popup closed between queries. Retry next timer tick.
            raise ctypes.WinError(error)

    def client_rect(self, hwnd):
        r, p = RECT(), POINT()
        self.check(self.u.GetClientRect(hwnd, ctypes.byref(r)))
        self.check(self.u.ClientToScreen(hwnd, ctypes.byref(p)))
        return p.x, p.y, r.right - r.left, r.bottom - r.top

    def restore(self, snapshot):
        if not self.valid(snapshot):
            return False
        hwnd = snapshot["hwnd"]
        # Let SetWindowPlacement restore maximize/minimize state after the
        # normal frame is back. Copying those flags can strand a viewport-sized window.
        self._style(hwnd, -16, snapshot["style"] & ~0x21000000)
        self._style(hwnd, -20, snapshot["exstyle"])
        self.check(self.u.SetWindowPos(hwnd, W.HWND(-1 if snapshot["exstyle"] & 8 else -2),
                                       0, 0, 0, 0, 0x4033))
        placement = PLACEMENT.from_buffer_copy(bytes(snapshot["placement"]))
        # Always leave a visible window, even if it was minimized before attachment.
        if placement.showCmd in (0, 2, 6, 7, 11):
            placement.showCmd = 1
        self.check(self.u.SetWindowPlacement(hwnd, ctypes.byref(placement)))
        self.u.ShowWindowAsync(hwnd, int(placement.showCmd))
        return True
