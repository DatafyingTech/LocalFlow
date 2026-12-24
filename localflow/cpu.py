"""The processor: how many fast cores it has, and leave to use them.

Windows 11 may run a program without a window in front at low speed and on the slow cores of a laptop,
above all on battery. `full_speed` asks it not to, only while speech is being transcribed.
"""
from __future__ import annotations

import contextlib
import ctypes
import functools
import os
import sys
import threading
from typing import Iterator

_lock = threading.Lock()
_users = 0


@functools.lru_cache(maxsize=None)
def cores() -> tuple[int, int]:
    """(fast cores, all cores), without hyperthreads. Both are the same on a processor of one kind."""
    found = _core_classes() if sys.platform == "win32" else []
    if not found:
        n = max(1, (os.cpu_count() or 2) // 2)
        return n, n
    return found.count(max(found)), len(found)


def _core_classes() -> list[int]:
    """The efficiency class of every core; the fast ones have the highest."""
    try:
        ask = ctypes.WinDLL("kernel32").GetLogicalProcessorInformationEx
        size = ctypes.c_ulong(0)
        ask(0, None, ctypes.byref(size))  # 0 = cores
        data = ctypes.create_string_buffer(size.value)
        if not size.value or not ask(0, data, ctypes.byref(size)):
            return []
    except (OSError, AttributeError):
        return []
    return parse_cores(data.raw[: size.value])


def parse_cores(raw: bytes) -> list[int]:
    out, at = [], 0
    while at + 10 <= len(raw):
        length = int.from_bytes(raw[at + 4: at + 8], "little")
        if length < 10:
            break
        out.append(raw[at + 9])
        at += length
    return out


def threads(most: int) -> int:
    """Threads for speech recognition. More than there are fast cores make it slower: the others wait
    for the one on a slow core. Measured on an i7-1355U (2 fast, 8 slow): 2 threads 367 ms, 4 397, 8 917.
    More than this process may use are worse still: with transcribe-cpp three on two cores took four times
    as long as two."""
    fast, every = cores()
    return max(1, min(most, max(2, fast), every, allowed()))


def allowed() -> int:
    """How many processors Windows lets this process use (all of them, unless somebody limited it)."""
    if sys.platform == "win32":
        try:
            mine, all_ = ctypes.c_size_t(), ctypes.c_size_t()
            if ctypes.WinDLL("kernel32").GetProcessAffinityMask(ctypes.c_void_p(-1), ctypes.byref(mine), ctypes.byref(all_)):
                return mine.value.bit_count() or 1
        except (OSError, AttributeError):
            pass
    return os.cpu_count() or 1


@contextlib.contextmanager
def full_speed() -> Iterator[None]:
    global _users
    with _lock:
        _users += 1
        if _users == 1:
            _throttling(control=1)
    try:
        yield
    finally:
        with _lock:
            _users -= 1
            if _users == 0:
                _throttling(control=0)


def _throttling(control: int) -> bool:
    """control 1: this process is not to be slowed down; 0: Windows decides, as usual."""
    if sys.platform != "win32":
        return False
    try:
        kernel = ctypes.WinDLL("kernel32")
        state = (ctypes.c_ulong * 3)(1, control, 0)  # version, what is set, to what
        return bool(kernel.SetProcessInformation(ctypes.c_void_p(-1), 4, ctypes.byref(state), ctypes.sizeof(state)))
    except (OSError, AttributeError):  # Windows before 10 1709
        return False
