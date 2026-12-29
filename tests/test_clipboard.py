"""What was copied before a dictation is there again after it: pictures, files and tables too.

The real clipboard belongs to whoever uses this computer. Windows gives every window station a clipboard of its own, so the
test runs in a program with its own station.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("the clipboard of Windows", allow_module_level=True)
pytest.importorskip("pyperclip")
pytest.importorskip("pynput")

from localflow import inject  # noqa: E402

IN_A_STATION_OF_ITS_OWN = r'''
import ctypes, struct, sys
from ctypes import wintypes
user32 = ctypes.WinDLL("user32", use_last_error=True)
for name, result in (("CreateWindowStationW", wintypes.HANDLE), ("CreateDesktopW", wintypes.HANDLE)):
    getattr(user32, name).restype = result
user32.SetProcessWindowStation.argtypes = user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
station = user32.CreateWindowStationW(None, 0, 0x37F, None)
if not station or not user32.SetProcessWindowStation(station):
    print("no station"); sys.exit(0)
desktop = user32.CreateDesktopW("clip", None, None, 0, 0x1FF, None)
if not desktop or not user32.SetThreadDesktop(desktop):
    print("no desktop"); sys.exit(0)

name = ctypes.create_unicode_buffer(256)
user32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID]
if not user32.GetUserObjectInformationW(station, 2, name, 512, None) or name.value.lower() in ("", "winsta0"):
    print("no station"); sys.exit(0)  # never the clipboard of the user

from localflow import clipboard as c, inject
assert inject._clip_set("words") and c.keep() is None, "only text"
number = lambda name: user32.RegisterClipboardFormatW(name)
text = lambda s: (s + "\0").encode("utf-16-le")

def there():
    assert c._user32.OpenClipboard(None)
    try:
        return {n: c._bytes(c._user32.GetClipboardData(n)) for n in c._offered() if n in (8, 13, 15) or n >= 0xC000}
    finally:
        c._user32.CloseClipboard()

picture = struct.pack("<IiiHHIIiiII", 40, 64, 64, 1, 32, 0, 64 * 64 * 4, 0, 0, 0, 0) + bytes(range(256)) * 64
files = struct.pack("<IiiII", 20, 0, 0, 0, 1) + text("C:\\one.txt") + text("C:\\two.txt") + text("")
cases = {
    "picture": ((8, picture),),
    "files": ((15, files), (number("Preferred DropEffect"), struct.pack("<I", 5))),
    "table": ((13, text("a\tb")), (number("HTML Format"), b"<table><tr><td>a<td>b</table>\0")),
    "password": ((13, text("secret")), (number("ExcludeClipboardContentFromMonitorProcessing"), b"\1\0\0\0")),
}
for name, formats in cases.items():
    assert c.put_back(formats), name
    before = inject._clip_read()
    assert not isinstance(before, str) and before, name
    assert inject._clip_set("dictated") and inject._clip_get() == "dictated", name
    assert c.keep() is None, "only text"
    assert inject._clip_restore(before), name
    now = there()
    for n, data in formats:
        assert now[n][:len(data)] == data, (name, n)
assert inject._clip_set("words") and inject._clip_read() == "words"
print("fine")
'''


@pytest.mark.skipif(sys.platform != "win32", reason="the clipboard of Windows")
def test_pictures_files_and_tables_come_back():
    root = Path(inject.__file__).resolve().parent.parent
    done = subprocess.run([sys.executable, "-c", IN_A_STATION_OF_ITS_OWN], cwd=root, capture_output=True, text=True, timeout=60)
    if done.stdout.strip() in ("no station", "no desktop"):
        pytest.skip("this session may not make a window station")
    assert done.stdout.strip() == "fine", done.stdout + done.stderr


def test_a_picture_is_put_back_after_a_paste(monkeypatch):
    import time

    picture, back, on_it = ((8, b"picture"),), [], []
    monkeypatch.setattr(inject.clipboard, "keep", lambda: picture)
    monkeypatch.setattr(inject.clipboard, "put_back", lambda formats: back.append(formats) or True)
    monkeypatch.setattr(inject, "_clip_set", lambda text: on_it.append(text) or True)
    monkeypatch.setattr(inject, "_clip_get", lambda: on_it[-1])
    monkeypatch.setattr(inject, "_seen", None)
    monkeypatch.setattr(inject, "wait_modifiers_released", lambda: True)
    monkeypatch.setattr(inject, "_kb", type("Keys", (), {"press": lambda *a: None, "release": lambda *a: None})())
    assert inject.inject("dictated", restore_ms=50)
    time.sleep(0.3)
    assert on_it == ["dictated"] and back == [picture]


OWN_STATION = IN_A_STATION_OF_ITS_OWN.split("from localflow import clipboard as c, inject")[0]
SOMEBODY_ELSE = OWN_STATION + r'''
import time
user32.CreateWindowExW.restype = wintypes.HWND
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.OpenClipboard.argtypes = [wintypes.HWND]
window = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
assert user32.OpenClipboard(window) and user32.EmptyClipboard()
user32.SetClipboardData(8, None)  # a picture, to be made when somebody asks for it ...
user32.CloseClipboard()
print("offered", flush=True)
time.sleep(60)  # ... and never made
'''
A_DICTATION = OWN_STATION + r'''
import os, subprocess, time
owner = subprocess.Popen([sys.executable, "-c", sys.argv[1]], stdout=subprocess.PIPE, text=True)
try:
    assert owner.stdout.readline().strip() == "offered"
    from localflow import inject
    typed = []
    inject.type_out = lambda text: typed.append(text) or True
    inject.wait_modifiers_released = lambda: True
    inject.look_at_clipboard()
    t = time.perf_counter()
    assert inject.inject("dictated") and typed == ["dictated"]
    assert time.perf_counter() - t < 5
    print("fine", flush=True)
finally:
    owner.kill()
sys.stdout.flush()
os._exit(0)  # the look that is still under way would hold up a normal end
'''


def test_a_program_that_never_delivers_does_not_hold_up_a_dictation():
    root = Path(inject.__file__).resolve().parent.parent
    done = subprocess.run([sys.executable, "-c", A_DICTATION, SOMEBODY_ELSE], cwd=root, capture_output=True, text=True, timeout=60)
    if done.stdout.strip() in ("no station", "no desktop"):
        pytest.skip("this session may not make a window station")
    assert done.stdout.strip() == "fine", done.stdout + done.stderr
