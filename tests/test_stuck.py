"""A dictation that never ends: the dots stop, the recording is kept, and a call still gets its transcript."""
from __future__ import annotations

import logging
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
for name in ("pynput", "pyperclip", "sounddevice", "pystray", "PIL"):
    pytest.importorskip(name)

from localflow import __main__ as main  # noqa: E402
from localflow.callasr import SharedEngine  # noqa: E402
from localflow.locks import FairLock  # noqa: E402

ROOT = Path(main.__file__).resolve().parent.parent


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STUCK_S", 0.2)
    monkeypatch.setattr(main, "STUCK_PER_S", 0.0)
    monkeypatch.setattr(main, "FAILED_AUDIO_DIR", tmp_path)
    a = main.App.__new__(main.App)
    a._queue, a._pipe_lock, a.states, a.told = queue.Queue(), FairLock(), [], []
    a.recorder = SimpleNamespace(sr=16000, recording=False)
    a.set_state = a.states.append
    a.tray = SimpleNamespace(notify=lambda text, title="": a.told.append(text))
    a.free = threading.Event()
    return a


def until(ok, seconds=5.0):
    end = time.monotonic() + seconds
    while not ok():
        assert time.monotonic() < end, "never happened"
        time.sleep(0.01)


def test_a_stuck_dictation_is_told_and_kept(app, tmp_path, caplog):
    app._process = lambda *a: app.free.wait(10)
    threading.Thread(target=app._worker_loop, daemon=True).start()
    with caplog.at_level(logging.ERROR):
        app._queue.put((np.zeros(1600, np.float32), False, False, None))
        until(lambda: app.told)
    assert app.states == ["error"] and "Restart LocalFlow" in app.told[0]
    assert len(list(tmp_path.glob("*.wav"))) == 1
    assert "test_stuck.py" in caplog.text and "threading.py" in caplog.text, "the log says where it waits"
    app.free.set()
    until(lambda: not app.stuck)


def test_a_normal_dictation_is_never_called_stuck(app):
    app._process = lambda *a: None
    threading.Thread(target=app._worker_loop, daemon=True).start()
    app._queue.put((np.zeros(1600, np.float32), False, False, None))
    app._queue.join()
    time.sleep(0.4)
    assert not app.told and not app.states


def test_a_call_does_not_wait_for_a_stuck_dictation(app):
    engine = SharedEngine(app)
    app._queue.put("one that waits")
    assert engine.dictation_waiting() and not engine.stuck()
    app.stuck = True
    assert not engine.dictation_waiting() and not engine.stuck()  # stuck elsewhere: the engine is free
    app.engine_lock().acquire()
    assert engine.stuck()


LINKS_ARE_REFUSED = r'''
import os, sys, tempfile
from pathlib import Path
from localflow import asr, config
folder = Path(tempfile.mkdtemp())
asr.setup_hf_cache({**config.DEFAULTS, "asr": {**config.DEFAULTS["asr"], "models_dir": str(folder)}})
from huggingface_hub import file_download as f

class Yes(dict):  # what the library believes for a moment, before it has tried
    def __contains__(self, key): return True
    def __getitem__(self, key): return True

def refused(*a, **k):
    raise OSError(22, "A required privilege is not held by the client", None, 1314)

f._are_symlinks_supported_in_dir, os.symlink = Yes(), refused
blob = folder / "blob"
blob.write_text("words")
f._create_symlink(str(blob), str(folder / "vocab.txt"), new_blob=True)
print((folder / "vocab.txt").read_text())
'''


def test_the_model_is_downloaded_without_links():
    """Without administrator rights Windows refuses them."""
    pytest.importorskip("huggingface_hub")
    done = subprocess.run([sys.executable, "-c", LINKS_ARE_REFUSED], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip().endswith("words"), done.stdout + done.stderr
