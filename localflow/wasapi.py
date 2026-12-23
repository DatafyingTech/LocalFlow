"""Audio capture through WASAPI (shared mode) in plain ctypes: a microphone, or what an output plays.

Windows converts both to 16 kHz mono float32 itself. Loopback capture delivers no packets at all
while nothing is playing. Packet timestamps are on the clock of time.perf_counter_ns() // 100.

Call co_init() once on the thread that uses this module, and use each Capture on that thread only.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import POINTER, byref, c_int, c_int64, c_uint32, c_uint64, c_void_p
from ctypes import wintypes as w
from dataclasses import dataclass

import numpy as np

RATE = 16000
BUFFER_S = 10  # audio Windows keeps while nobody reads, such as during a slow write to disk
CONSOLE, COMMUNICATIONS = 0, 2  # ERole
_RENDER, _CAPTURE = 0, 1  # EDataFlow
_CLSCTX_ALL = 23
_FLAG_SILENT, _FLAG_BAD_TIMESTAMP = 2, 4
_NOT_FOUND = 0x80070490  # there is no default device
_VT_LPWSTR = 31

# private DLL instance: argtypes set here must not leak into other users of ctypes.windll
_ole32 = ctypes.WinDLL("ole32") if hasattr(ctypes, "WinDLL") else None


class WasapiError(OSError):
    def __init__(self, hresult: int, what: str):
        super().__init__(f"{what} failed: 0x{hresult & 0xFFFFFFFF:08X}")
        self.hresult = hresult & 0xFFFFFFFF


class _GUID(ctypes.Structure):
    _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    import uuid

    return _GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


class _WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD), ("bytes_per_s", w.DWORD),
                ("align", w.WORD), ("bits", w.WORD), ("extra", w.WORD)]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", w.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", w.WORD), ("reserved", w.WORD * 3), ("p", c_void_p), ("p2", c_void_p)]


_CLSID_ENUMERATOR = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_ENUMERATOR = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_AUDIO_CLIENT = _guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
_IID_CAPTURE_CLIENT = _guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
_FRIENDLY_NAME = _PROPERTYKEY(_guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14)

if _ole32 is not None:
    _ole32.CoInitializeEx.argtypes = [c_void_p, w.DWORD]
    _ole32.CoCreateInstance.argtypes = [POINTER(_GUID), c_void_p, w.DWORD, POINTER(_GUID), POINTER(c_void_p)]
    _ole32.CoTaskMemFree.argtypes = [c_void_p]
    _ole32.CoTaskMemFree.restype = None
    _ole32.PropVariantClear.argtypes = [POINTER(_PROPVARIANT)]


# ---------------------------------------------------------------- COM plumbing
def _call(obj: c_void_p, method: int, what: str, types: tuple = (), *args) -> None:
    """Call a COM method by its position in the object's method table."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
    hr = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, *types)(table[method])(obj, *args)
    if hr < 0:
        raise WasapiError(hr, what)


def _release(obj: c_void_p) -> None:
    if obj:
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
        ctypes.WINFUNCTYPE(w.ULONG, c_void_p)(table[2])(obj)


def co_init() -> None:
    """Set up COM on this thread. Doing it twice is harmless."""
    _ole32.CoInitializeEx(None, 0)


def _enumerator() -> c_void_p:
    p = c_void_p()
    hr = _ole32.CoCreateInstance(byref(_CLSID_ENUMERATOR), None, _CLSCTX_ALL, byref(_IID_ENUMERATOR), byref(p))
    if hr < 0:
        raise WasapiError(hr, "audio device list")
    return p


# ---------------------------------------------------------------- devices
@dataclass(frozen=True)
class Endpoint:
    id: str
    name: str


def _describe(device: c_void_p) -> Endpoint:
    p, store, value = c_void_p(), c_void_p(), _PROPVARIANT()
    _call(device, 5, "device id", (POINTER(c_void_p),), byref(p))
    try:
        ident = ctypes.wstring_at(p.value)
    finally:
        _ole32.CoTaskMemFree(p)
    _call(device, 4, "device properties", (w.DWORD, POINTER(c_void_p)), 0, byref(store))
    try:
        _call(store, 5, "device name", (POINTER(_PROPERTYKEY), POINTER(_PROPVARIANT)),
              byref(_FRIENDLY_NAME), byref(value))
        name = ctypes.wstring_at(value.p) if value.vt == _VT_LPWSTR else ""
        _ole32.PropVariantClear(byref(value))
    finally:
        _release(store)
    return Endpoint(ident, name)


def _active(flow: int) -> list[Endpoint]:
    enum, devices, count = _enumerator(), c_void_p(), w.UINT()
    try:
        _call(enum, 3, "device list", (c_int, w.DWORD, POINTER(c_void_p)), flow, 1, byref(devices))
        _call(devices, 3, "device count", (POINTER(w.UINT),), byref(count))
        found = []
        for i in range(count.value):
            device = c_void_p()
            try:
                _call(devices, 4, "device", (w.UINT, POINTER(c_void_p)), i, byref(device))
                found.append(_describe(device))
            except WasapiError:
                continue  # unplugged while the list was being read
            finally:
                _release(device)
        return found
    finally:
        _release(devices)
        _release(enum)


def outputs() -> list[Endpoint]:
    """Every output device that is switched on and plugged in."""
    return _active(_RENDER)


def inputs() -> list[Endpoint]:
    return _active(_CAPTURE)


def default_input(role: int = COMMUNICATIONS) -> Endpoint | None:
    enum, device = _enumerator(), c_void_p()
    try:
        _call(enum, 4, "default microphone", (c_int, c_int, POINTER(c_void_p)), _CAPTURE, role, byref(device))
        return _describe(device)
    except WasapiError as e:
        if e.hresult == _NOT_FOUND:
            return None
        raise
    finally:
        _release(device)
        _release(enum)


# ---------------------------------------------------------------- capture
class Capture:
    """One open device. `loopback` records what an output device is playing."""

    def __init__(self, endpoint_id: str, loopback: bool):
        self._client, self._capture = c_void_p(), c_void_p()
        enum, device = _enumerator(), c_void_p()
        try:
            _call(enum, 5, "device", (w.LPCWSTR, POINTER(c_void_p)), endpoint_id, byref(device))
            _call(device, 3, "audio client", (POINTER(_GUID), w.DWORD, c_void_p, POINTER(c_void_p)),
                  byref(_IID_AUDIO_CLIENT), _CLSCTX_ALL, None, byref(self._client))
            fmt = _WAVEFORMATEX(3, 1, RATE, RATE * 4, 4, 32, 0)  # 3 = IEEE float
            flags = 0x80000000 | 0x08000000 | (0x00020000 if loopback else 0)  # AUTOCONVERTPCM | SRC_QUALITY | LOOPBACK
            _call(self._client, 3, "opening the device",
                  (c_int, w.DWORD, c_int64, c_int64, POINTER(_WAVEFORMATEX), c_void_p),
                  0, flags, BUFFER_S * 10_000_000, 0, byref(fmt), None)  # shared mode
            _call(self._client, 14, "capture client", (POINTER(_GUID), POINTER(c_void_p)),
                  byref(_IID_CAPTURE_CLIENT), byref(self._capture))
            _call(self._client, 10, "starting the device")
        except BaseException:
            self.close()
            raise
        finally:
            _release(device)
            _release(enum)

    def read(self) -> list[tuple[int, int, np.ndarray]]:
        """Everything recorded since the last read: (time in 100 ns units, flags, samples)."""
        out = []
        while True:
            size = c_uint32()
            _call(self._capture, 5, "reading audio", (POINTER(c_uint32),), byref(size))
            if not size.value:
                return out
            data, frames, flags, position, when = c_void_p(), c_uint32(), w.DWORD(), c_uint64(), c_uint64()
            _call(self._capture, 3, "reading audio",
                  (POINTER(c_void_p), POINTER(c_uint32), POINTER(w.DWORD), POINTER(c_uint64), POINTER(c_uint64)),
                  byref(data), byref(frames), byref(flags), byref(position), byref(when))
            n = frames.value
            if flags.value & _FLAG_SILENT:
                samples = np.zeros(n, np.float32)
            else:
                samples = np.ctypeslib.as_array(ctypes.cast(data, POINTER(ctypes.c_float)), (n,)).copy()
            _call(self._capture, 4, "reading audio", (c_uint32,), n)
            t = when.value
            if flags.value & _FLAG_BAD_TIMESTAMP:
                t = time.perf_counter_ns() // 100 - n * 10_000_000 // RATE
            out.append((t, flags.value, samples))

    def close(self) -> None:
        if self._capture:  # only then was the stream started
            try:
                _call(self._client, 11, "stopping the device")
            except WasapiError:
                pass  # the device is already gone
        _release(self._capture)
        _release(self._client)
        self._client, self._capture = c_void_p(), c_void_p()
