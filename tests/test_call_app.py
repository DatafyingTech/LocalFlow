"""Call mode inside the app: menu and dot, and what a call allows while it runs."""
import types

import pytest

from .test_load_failure import app  # noqa: F401 - the fixture: a real App without hardware

lf = pytest.importorskip("localflow.__main__")


class Engine:
    name = "parakeet"

    def __init__(self, log): self.log = log
    def load(self): self.log.append("load")
    def unload(self): self.log.append("unload")
    def warmup(self): return 0.0
    def on_gpu(self): return False
    def transcribe(self, audio): return "text"


class Calls:
    """Stands in for the CallManager; test_call.py covers the real one."""

    active = busy = False
    last_transcript = None

    def __init__(self, log): self.log = log
    def start(self): self.active = self.busy = True; self.log.append("call start")  # noqa: E702
    def stop(self, reason=""): self.active = self.busy = False; self.log.append("call stop")  # noqa: E702
    def shutdown(self): self.log.append("call shutdown")
    def recover(self): self.log.append("recover")
    def show_captions(self): self.log.append("captions")
    def open_last(self): self.log.append("open last")
    def open_folder(self): self.log.append("open folder")


@pytest.fixture
def ready(app, monkeypatch):  # noqa: F811
    log = []
    monkeypatch.setattr(lf, "create_engine", lambda cfg: Engine(log))
    monkeypatch.setattr(lf, "model_is_cached", lambda cfg: True)
    monkeypatch.setattr(lf, "beep", lambda *a: None)
    app.llm.available = lambda: False
    app.calls = Calls(log)
    app.load_models()
    assert app.ready
    app.log = log
    return app


def labels(app):  # noqa: F811
    return {i[1]: i[2] for i in app.menu_spec() if i[0] == "cmd"}


def test_the_real_parts_fit_together(app):  # noqa: F811
    assert isinstance(app.calls, lf.CallManager)
    assert [b[0] for b in app.call_spec()] == ["Call"]
    app.calls._on_active(True)
    assert app.pill.in_call is True


def test_menu_and_dot_start_and_stop_a_call(ready):
    assert ready.log == ["load", "recover"]
    assert "Stop call transcript" not in labels(ready)
    labels(ready)["Start call transcript"]()
    assert [b[0] for b in ready.call_spec()] == ["Stop", "Captions"]
    assert "Start call transcript" not in labels(ready)
    labels(ready)["Show captions"]()
    ready.call_spec()[0][1]()
    ready.calls.last_transcript = "a file"
    assert [b[0] for b in ready.call_spec()] == ["Call", "Last transcript"]
    ready.call_spec()[1][1]()
    labels(ready)["Open transcripts folder"]()
    assert ready.log[2:] == ["call start", "captions", "call stop", "open last", "open folder"]


def test_the_engine_stays_loaded_during_a_call(ready):
    ready.start_call()
    ready.pause(auto=True)
    assert not ready.paused and ready.tray.notes == []
    ready.pause()
    ready.cfg["asr"]["engine"] = "parakeet"
    before = ready.cfg["asr"]["parakeet_quantization"]
    ready.toggle_low_vram()
    assert not ready.paused and "unload" not in ready.log
    assert ready.cfg["asr"]["parakeet_quantization"] == before
    assert [m for _, m in ready.tray.notes] == ["Stop the call transcript first."] * 2
    ready.calls.active = False  # stopped, but its last words are still being decoded
    ready.pause()
    assert not ready.paused and "still being written" in ready.tray.notes[-1][1]
    ready.calls.busy = False
    ready.pause()
    assert ready.paused


def test_a_call_started_while_paused_loads_the_engine_again(ready, monkeypatch):
    monkeypatch.setattr(lf.threading, "Thread", lambda target, **k: types.SimpleNamespace(start=target))
    ready.pause()
    ready.start_call()
    assert ready.calls.active and not ready.paused
    assert ready.log[-3:] == ["unload", "call start", "load"]


def test_a_call_can_start_while_the_engine_loads_but_not_after_it_failed(app):  # noqa: F811
    app.calls = Calls([])
    app.start_call()
    assert app.calls.active
    app.calls.stop()
    app.load_error = "The speech model could not be loaded."
    app.start_call()
    assert not app.calls.active and app.load_error in app.tray.notes[-1][1]


def test_escape_does_not_end_a_call(ready):
    ready.start_call()
    ready.cancel()
    assert ready.calls.active


def test_quit_saves_the_call_before_the_dot_goes_away(ready):
    ready.pill.stop = lambda: ready.log.append("pill stop")
    ready.quit()
    assert ready.log[-2:] == ["call shutdown", "pill stop"]


def test_restart_saves_the_call_before_the_hard_exit_is_armed(ready, monkeypatch):
    monkeypatch.setattr(lf.subprocess, "Popen", lambda *a, **k: ready.log.append("helper"))
    monkeypatch.setattr(lf.threading, "Timer", lambda *a: types.SimpleNamespace(start=lambda: ready.log.append("timer")))
    monkeypatch.setattr(lf.time, "sleep", lambda s: None)
    ready.restart()
    assert ready.log[2:5] == ["call shutdown", "helper", "timer"]


def test_the_caption_window_position_is_saved(ready):
    ready._captions_moved(10, 20, 700, 210)
    saved = lf.config.load(ready.cfg_path)["call"]
    assert [saved[f"caption_{k}"] for k in "xywh"] == [10, 20, 700, 210]


@pytest.mark.parametrize("has_nvidia, off", [(True, None), (False, "fp32")])
def test_switching_the_compact_model_off_is_remembered(ready, monkeypatch, nvidia, has_nvidia, off):
    nvidia(has_nvidia)
    monkeypatch.setattr(lf.threading, "Thread", lambda target, args, **k: types.SimpleNamespace(start=lambda: None))
    ready.cfg["asr"].update(engine="parakeet", parakeet_quantization="int8")
    ready.toggle_low_vram()
    assert ready.cfg["asr"]["parakeet_quantization"] == off and not ready.low_vram_on()


def test_pressing_the_key_again_before_the_text_appears_keeps_both_dictations(ready, monkeypatch):
    np = pytest.importorskip("numpy")
    app = ready
    app.load_models()
    app.cfg["cleanup"]["level"] = "none"
    app._start_level_feed = lambda: None
    rec = app.recorder
    rec.is_usable = lambda audio: (True, "")
    rec.prepare = lambda audio: audio
    rec.start = lambda **k: setattr(rec, "recording", True)
    rec.stop = lambda: setattr(rec, "recording", False) or np.ones(16000, dtype=np.float32)
    pasted = []
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "Notes")
    monkeypatch.setattr(lf.inject, "resolve_method", lambda *a, **k: "paste")
    monkeypatch.setattr(lf.inject, "inject", lambda text, **k: pasted.append(text) or True)

    app.start_recording()
    app.stop_recording()
    first = app._queue.get_nowait()
    app.engine.transcribe = lambda audio: app.start_recording() or "one"  # the key goes down meanwhile
    app._process(*first)
    assert app.state == "listening"

    app.stop_recording()
    app.engine.transcribe = lambda audio: "two"
    app._process(*app._queue.get_nowait())
    assert [t.strip().lower().rstrip(".") for t in pasted] == ["one", "two"] and app.state == "done"
