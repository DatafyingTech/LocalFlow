"""Keep what is on the clipboard while a dictation is pasted, and put it back: a picture, files, a table with its layout.

Plain text is read and written with pyperclip (inject.py). This module is for everything else. A copy in Windows offers
the same thing in several formats, and only those that other programs can use are kept.
"""
from __future__ import annotations

import ctypes
import logging
import time
from contextlib import contextmanager
from ctypes import wintypes
from typing import Iterator

log = logging.getLogger("localflow.clipboard")

Formats = tuple[tuple[int, bytes], ...]

CF_DIB, CF_UNICODETEXT, CF_HDROP, CF_DIBV5 = 8, 13, 15, 17
MAX_BYTES = 256 * 1024 * 1024
_PICTURES = {"PNG", "image/png", "JFIF", "image/jpeg", "GIF", "image/gif", "image/svg+xml"}
_RICH = {"HTML Format", "Rich Text Format"}
_FILES = {"Preferred DropEffect", "Shell IDList Array"}
# a password manager marks a password with these, so that Windows does not keep it in its clipboard history
_MARKS = {"ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard",
          "Clipboard Viewer Ignore"}

_user32 = _kernel32 = None
if hasattr(ctypes, "WinDLL"):  # instances of our own: pyperclip and pynput set other types on the shared ones
    _user32, _kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    for dll, name, result, *arguments in (
            (_user32, "OpenClipboard", wintypes.BOOL, wintypes.HWND),
            (_user32, "CloseClipboard", wintypes.BOOL),
            (_user32, "EmptyClipboard", wintypes.BOOL),
            (_user32, "EnumClipboardFormats", wintypes.UINT, wintypes.UINT),
            (_user32, "GetClipboardFormatNameW", ctypes.c_int, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int),
            (_user32, "GetClipboardData", wintypes.HANDLE, wintypes.UINT),
            (_user32, "SetClipboardData", wintypes.HANDLE, wintypes.UINT, wintypes.HANDLE),
            (_user32, "CreateWindowExW", wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
             ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID),
            (_user32, "DestroyWindow", wintypes.BOOL, wintypes.HWND),
            (_kernel32, "GlobalAlloc", wintypes.HGLOBAL, wintypes.UINT, ctypes.c_size_t),
            (_kernel32, "GlobalFree", wintypes.HGLOBAL, wintypes.HGLOBAL),
            (_kernel32, "GlobalLock", wintypes.LPVOID, wintypes.HGLOBAL),
            (_kernel32, "GlobalUnlock", wintypes.BOOL, wintypes.HGLOBAL),
            (_kernel32, "GlobalSize", ctypes.c_size_t, wintypes.HGLOBAL)):
        function = getattr(dll, name)
        function.restype, function.argtypes = result, arguments


@contextmanager
def _open(window: int | None = None) -> Iterator[bool]:
    for _ in range(5):  # another program may have it open for a moment
        if _user32.OpenClipboard(window):
            break
        time.sleep(0.02)
    else:
        yield False
        return
    try:
        yield True
    finally:
        _user32.CloseClipboard()


def _name(number: int) -> str:
    buffer = ctypes.create_unicode_buffer(128)
    return buffer.value if _user32.GetClipboardFormatNameW(number, buffer, 128) else ""


def _offered() -> list[int]:
    out, number = [], 0
    while number := _user32.EnumClipboardFormats(number):
        out.append(number)
    return out


def _wanted(offered: list[int]) -> list[int]:
    """Which formats to keep, () when it is only text. Windows lists what it would convert itself last."""
    names = {n: _name(n) for n in offered if n >= 0xC000}
    text = CF_UNICODETEXT in offered
    picture = next((n for n in offered if n in (CF_DIB, CF_DIBV5)), None)
    keep = {n for n, name in names.items() if name in _RICH | _FILES | _MARKS or name in _PICTURES and not text}
    if CF_HDROP in offered:
        keep.add(CF_HDROP)
    if picture is not None and not text:  # a program that offers text as well makes the picture of it only when asked
        keep.add(picture)
    if keep and text:
        keep.add(CF_UNICODETEXT)
    return [n for n in offered if n in keep]


def _bytes(handle: int) -> bytes | None:
    size = _kernel32.GlobalSize(handle)
    where = _kernel32.GlobalLock(handle) if size else None
    if not where:
        return None
    try:
        return ctypes.string_at(where, size)
    finally:
        _kernel32.GlobalUnlock(handle)


def keep() -> Formats | None:
    """What is on the clipboard, or None when it is empty, only text, or nothing that can be kept."""
    if _user32 is None:
        return None
    out, total = [], 0
    try:
        with _open() as opened:
            for number in _wanted(_offered()) if opened else ():
                handle = _user32.GetClipboardData(number)
                data = _bytes(handle) if handle else None
                if not data:
                    continue
                total += len(data)
                if total > MAX_BYTES:
                    log.info("what is on the clipboard is too big to be kept")
                    return None
                out.append((number, data))
    except OSError as e:
        log.debug("clipboard not kept: %s", e)
        return None
    return tuple(out) or None


def put_back(formats: Formats) -> bool:
    if _user32 is None or not formats:
        return False
    window = _user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)  # never shown: Windows wants an owner
    if not window:
        return False
    done = 0
    try:
        with _open(window) as opened:
            if not opened or not _user32.EmptyClipboard():
                return False
            for number, data in formats:
                handle = _kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
                where = _kernel32.GlobalLock(handle) if handle else None
                if where:
                    ctypes.memmove(where, data, len(data))
                    _kernel32.GlobalUnlock(handle)
                    if _user32.SetClipboardData(number, handle):
                        done += 1  # it belongs to Windows now
                        continue
                if handle:
                    _kernel32.GlobalFree(handle)
    finally:
        _user32.DestroyWindow(window)
    return done == len(formats)
