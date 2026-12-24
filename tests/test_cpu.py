"""Threads for speech recognition by the kind of processor, and the request for full speed."""
import os
import subprocess
import sys

import pytest

from localflow import cpu


@pytest.mark.parametrize("fast, every, most, want", [
    (2, 10, 3, 2),  # a 15 W laptop: 2 fast and 8 slow cores
    (2, 10, 4, 2),
    (6, 14, 3, 3),
    (8, 8, 3, 3),
    (8, 8, 4, 4),
    (2, 2, 3, 2),
    (1, 5, 3, 2),  # one fast core: a second thread still helps
    (1, 1, 3, 1),
])
def test_threads(monkeypatch, fast, every, most, want):
    monkeypatch.setattr(cpu, "cores", lambda: (fast, every))
    monkeypatch.setattr(cpu, "allowed", lambda: 16)
    assert cpu.threads(most) == want
    monkeypatch.setattr(cpu, "allowed", lambda: 1)
    assert cpu.threads(most) == 1


def record(efficiency: int, size: int = 48) -> bytes:
    return (0).to_bytes(4, "little") + size.to_bytes(4, "little") + bytes([1, efficiency]) + bytes(size - 10)


def test_cores_of_two_kinds(monkeypatch):
    raw = b"".join([record(1), record(1), *[record(0)] * 8])
    assert cpu.parse_cores(raw) == [1, 1] + [0] * 8
    assert cpu.parse_cores(raw[:-3]) == [1, 1] + [0] * 8 and cpu.parse_cores(b"") == []
    assert cpu.parse_cores(bytes(40)) == []  # never an endless loop
    monkeypatch.setattr(sys, "platform", "win32")
    for classes, want in (([1, 1] + [0] * 8, (2, 10)), ([0] * 6, (6, 6))):
        monkeypatch.setattr(cpu, "_core_classes", lambda: classes)
        assert cpu.cores.__wrapped__() == want


def test_this_computer():
    fast, every = cpu.cores()
    assert 1 <= fast <= every <= 1024


def test_full_speed_only_while_somebody_works(monkeypatch):
    asked = []
    monkeypatch.setattr(cpu, "_throttling", lambda control: asked.append(control))
    with cpu.full_speed():
        with cpu.full_speed():
            pass
        assert asked == [1]
    assert asked == [1, 0]
    with pytest.raises(ValueError):
        with cpu.full_speed():
            raise ValueError
    assert asked == [1, 0, 1, 0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_accepts_the_request():
    assert cpu._throttling(1) and cpu._throttling(0)


def test_numpy_starts_no_threads_of_its_own():
    env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
    said = subprocess.run([sys.executable, "-c", "import localflow, os, sys; "
                           "print(os.environ['OPENBLAS_NUM_THREADS'], 'numpy' in sys.modules)"],
                          env=env, capture_output=True, text=True, timeout=60)
    assert said.stdout.split() == ["1", "False"]


def test_how_busy_the_computer_is(monkeypatch):
    now, times = [100.0], [(1000, 2000)]
    monkeypatch.setattr(cpu.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(cpu, "_system_times", lambda: times[0])
    saving = [False]
    monkeypatch.setattr(cpu, "saving_battery", lambda: saving[0])
    load = cpu.Load()
    assert not load.busy()
    now[0], times[0] = 100.5, (1000, 3000)
    assert not load.busy()  # too soon to tell
    now[0] = 101.0
    assert load.busy()  # none of the thousand was idle
    now[0], times[0] = 102.5, (1900, 4000)
    assert not load.busy()
    saving[0] = True
    assert load.busy()


def test_the_real_figures_make_sense():
    idle, every = cpu._system_times()
    assert 0 <= idle <= every and cpu.saving_battery() in (True, False)
    assert cpu.Load().busy() in (True, False)
