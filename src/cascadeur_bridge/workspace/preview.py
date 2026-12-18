"""Read-only Windows compositor view of a separate, editable Cascadeur window."""
import ctypes as ct
from ctypes import wintypes as W

from .window_dock import RECT


class Properties(ct.Structure):
    _fields_ = [("flags", W.DWORD), ("destination", RECT), ("source", RECT),
                ("opacity", ct.c_ubyte), ("visible", W.BOOL), ("client_only", W.BOOL)]


def fit(width, height, source_width, source_height):
    """Center the entire client image without stretching or cropping it."""
    scale = min(width / source_width, height / source_height)
    w, h = max(1, round(source_width * scale)), max(1, round(source_height * scale))
    x, y = (width - w) // 2, (height - h) // 2
    return x, y, x + w, y + h


def _check(hr):
    if hr < 0:
        raise RuntimeError(f"Windows live preview unavailable (0x{hr & 0xffffffff:08X}). "
                           "Use Docked mode or work in Cascadeur on the desktop.")


class DesktopPreview:
    """Own only the preview surface. Never move, resize, hide or close the source."""
    def __init__(self, native, host, source):
        self.native, self.host, self.source = native, host, source
        self.thumbnail = W.HANDLE()
        self.last_size = None
        self.last_rect = None
        self.dwm = ct.WinDLL("dwmapi")
        self.dwm.DwmRegisterThumbnail.argtypes = [W.HWND, W.HWND, ct.POINTER(W.HANDLE)]
        self.dwm.DwmUpdateThumbnailProperties.argtypes = [W.HANDLE, ct.POINTER(Properties)]
        self.dwm.DwmUnregisterThumbnail.argtypes = [W.HANDLE]
        u = native.u
        u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
            ct.c_int, ct.c_int, ct.c_int, ct.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
        u.CreateWindowExW.restype = W.HWND
        u.DestroyWindow.argtypes = [W.HWND]
        # An owned nonactivating tool window gives DWM a top-level destination.
        # SS_NOTIFY keeps the static surface hit-testable so clicks on the
        # preview cannot select or manipulate Blender objects behind it.
        self.hwnd = native.check(u.CreateWindowExW(
            0x08000080, "STATIC", "Cascadeur preview", 0x80000104,
            0, 0, 1, 1, host, None, None, None))
        try:
            _check(self.dwm.DwmRegisterThumbnail(self.hwnd, source, ct.byref(self.thumbnail)))
        except Exception:
            self.close()
            raise

    def show(self, rect):
        if not self.native.u.IsWindow(self.hwnd):
            raise RuntimeError("The desktop preview was closed. Attach again.")
        _, _, sw, sh = self.native.client_rect(self.source)
        if sw <= 0 or sh <= 0:
            self.hide()
            return
        self.native.place(self.hwnd, rect, self.host, moved=self.last_rect != rect)
        self.last_rect = rect
        size = (*rect[2:], sw, sh)
        if size != self.last_size:
            props = Properties()
            props.flags = 0x01 | 0x04 | 0x08 | 0x10  # destination, opacity, visible, client only
            props.destination = RECT(*fit(*size))
            props.opacity = 255
            props.visible = props.client_only = True
            _check(self.dwm.DwmUpdateThumbnailProperties(self.thumbnail, ct.byref(props)))
            self.last_size = size

    def hide(self):
        if self.hwnd and self.native.u.IsWindowVisible(self.hwnd):
            self.native.u.ShowWindow(self.hwnd, 0)

    def close(self):
        if self.thumbnail.value:
            self.dwm.DwmUnregisterThumbnail(self.thumbnail)
            self.thumbnail = W.HANDLE()
        if self.hwnd:
            if self.native.u.IsWindow(self.hwnd):
                self.native.u.DestroyWindow(self.hwnd)
            self.hwnd = None
