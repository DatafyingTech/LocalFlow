"""Paints a picture with real transparency onto a window (win32 layered windows).

Tk can only make one colour see-through, which leaves hard, stepped edges. A layered window takes an
alpha value for every pixel, so round shapes, shadows and glows blend with whatever is behind them.
Fully transparent pixels also let the mouse through to the window below.
"""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes as w

from PIL import Image

log = logging.getLogger("localflow.layered")

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
ULW_ALPHA = 2
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
MONITOR_DEFAULTTONULL = 0
SPI_GETCLIENTAREAANIMATION = 0x1042


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD),
                ("compression", w.DWORD), ("image_size", w.DWORD), ("xppm", w.LONG), ("yppm", w.LONG),
                ("used", w.DWORD), ("important", w.DWORD), ("colours", w.DWORD)]


class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]


if hasattr(ctypes, "WinDLL"):
    # own DLL instances: these argument types must not leak into pynput or pystray
    _u32, _gdi = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
    for _f, _args, _result in (
        (_u32.GetDC, [w.HWND], w.HDC),
        (_u32.ReleaseDC, [w.HWND, w.HDC], ctypes.c_int),
        (_u32.GetWindowLongW, [w.HWND, ctypes.c_int], w.LONG),
        (_u32.SetWindowLongW, [w.HWND, ctypes.c_int, w.LONG], w.LONG),
        (_u32.ShowWindow, [w.HWND, ctypes.c_int], w.BOOL),
        (_u32.SystemParametersInfoW, [w.UINT, w.UINT, ctypes.c_void_p, w.UINT], w.BOOL),
        (_u32.MonitorFromPoint, [w.POINT, w.DWORD], w.HANDLE),
        (_u32.UpdateLayeredWindow, [w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE), w.HDC,
                                    ctypes.POINTER(w.POINT), w.DWORD, ctypes.POINTER(_Blend), w.DWORD], w.BOOL),
        (_gdi.CreateCompatibleDC, [w.HDC], w.HDC),
        (_gdi.CreateDIBSection, [w.HDC, ctypes.POINTER(_BitmapInfo), w.UINT, ctypes.POINTER(ctypes.c_void_p),
                                 w.HANDLE, w.DWORD], w.HBITMAP),
        (_gdi.SelectObject, [w.HDC, w.HGDIOBJ], w.HGDIOBJ),
        (_gdi.DeleteObject, [w.HGDIOBJ], w.BOOL),
        (_gdi.DeleteDC, [w.HDC], w.BOOL),
    ):
        _f.argtypes, _f.restype = _args, _result


def animations_wanted() -> bool:
    """The Windows setting "Animation effects" (Accessibility, Visual effects)."""
    wanted = w.BOOL(True)
    _u32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(wanted), 0)
    return bool(wanted.value)


def on_a_monitor(x: int, y: int) -> bool:
    return bool(_u32.MonitorFromPoint(w.POINT(x, y), MONITOR_DEFAULTTONULL))


class LayeredWindow:
    """A picture of a fixed size on the window `hwnd`. Use it from the thread that owns the window."""

    def __init__(self, hwnd: int, width: int, height: int):
        self.hwnd = hwnd
        self._failed = False
        self._prepare()
        self._allocate(width, height)

    def resize(self, width: int, height: int) -> None:
        """For the next picture. What is on the screen stays until then."""
        if (width, height) != (self.width, self.height):
            self.close()
            self._allocate(width, height)

    def _allocate(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self._dc = _gdi.CreateCompatibleDC(None)
        self._bits = ctypes.c_void_p()
        info = _BitmapInfo(ctypes.sizeof(_BitmapInfo), width, -height, 1, 32)  # negative height: top row first
        self._bitmap = _gdi.CreateDIBSection(self._dc, ctypes.byref(info), 0, ctypes.byref(self._bits), None, 0)
        if not self._bitmap:
            raise OSError("no memory for the picture of the dot")
        self._before = _gdi.SelectObject(self._dc, self._bitmap)

    def _prepare(self) -> None:
        """Tk gives its windows one transparency for the whole window, and Windows refuses pictures with
        their own until that is gone. Only taking the style away and setting it again removes it."""
        style = _u32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        _u32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style & ~WS_EX_LAYERED)
        _u32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED)

    def paint(self, picture: Image.Image, x: int, y: int) -> bool:
        """Show `picture` (RGBA, `width` x `height`) with its top left corner at x, y on the screen."""
        pixels = picture.convert("RGBa").tobytes("raw", "BGRa")
        ctypes.memmove(self._bits, pixels, len(pixels))
        for _ in range(2):
            if _u32.UpdateLayeredWindow(
                    self.hwnd, None, w.POINT(x, y), w.SIZE(self.width, self.height), self._dc, w.POINT(0, 0), 0,
                    _Blend(0, 0, 255, 1), ULW_ALPHA):
                self._failed = False
                return True
            error = ctypes.get_last_error()
            self._prepare()
        if not self._failed:  # said once, not for every frame
            self._failed = True
            log.warning("the dot could not be drawn (Windows error %s)", error)
        return False

    def show(self) -> None:
        _u32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)

    def hide(self) -> None:
        _u32.ShowWindow(self.hwnd, SW_HIDE)

    def close(self) -> None:
        _gdi.SelectObject(self._dc, self._before)
        _gdi.DeleteObject(self._bitmap)
        _gdi.DeleteDC(self._dc)
