"""Switching the speech model between compact and full precision: nothing is given up before the
other model is there."""
import threading
import time
import types

import pytest

from .test_load_failure import app  # noqa: F401 - the fixture: a real App without hardware

lf = pytest.importorskip("localflow.__main__")
Thread = threading.Thread  # the real one: `ready` replaces it


class Engine:
    def __init__(self, quant, broken): self.quant, self.broken, self.loaded = quant, broken, False
    def unload(self): self.loaded = False
    def warmup(self): return 0.0
    def on_gpu(self): return False
    def transcribe(self, audio): return self.quant or "fp32"

    def load(self):
        if self.quant in self.broken:
            raise RuntimeError("cannot load this one")
        self.loaded = True


@pytest.fixture
def ready(app, monkeypatch):  # noqa: F811
    """`on_disk`: the precisions that need no download. `fetched`: those that were downloaded."""
    app.on_disk, app.fetched, app.broken, app.online = set(), [], set(), True

    def fetch(cfg, model):
        quant = next(q for q, m in lf.modelfetch.SPEECH.items() if m is model)
        assert app.engine.loaded and app.state == "idle", "dictation has to work during the download"
        app.fetched.append(quant)
        if app.online:
            app.on_disk.add(quant)
        return app.online

    monkeypatch.setattr(lf.modelfetch, "fetch", fetch)
    monkeypatch.setattr(lf, "model_is_cached", lambda cfg: lf.parakeet_quantization(cfg) in app.on_disk)
    monkeypatch.setattr(lf, "create_engine", lambda cfg: Engine(lf.parakeet_quantization(cfg), app.broken))
    monkeypatch.setattr(lf.threading, "Thread", lambda target, args=(), **k: types.SimpleNamespace(start=lambda: target(*args)))
    app.cfg["asr"]["engine"] = "parakeet"
    app.ready, app.state = True, "idle"
    return app


def start_with(app, quant):  # noqa: F811
    app.on_disk.add(quant)
    app.engine = lf.create_engine(app.cfg)
    app.engine.load()
    assert app.engine.quant == quant


def saved(app):  # noqa: F811
    return lf.config.load(app.cfg_path)["asr"]["parakeet_quantization"]


@pytest.mark.parametrize("has_nvidia, first, setting, second", [(True, None, "int8", "int8"), (False, "int8", "fp32", None)])
def test_the_other_model_is_downloaded_before_the_old_one_is_unloaded(ready, nvidia, has_nvidia, first, setting, second):
    nvidia(has_nvidia)
    start_with(ready, first)
    ready.toggle_low_vram()
    assert ready.fetched == [second] and ready.engine.quant == second and ready.engine.loaded
    assert saved(ready) == setting and ready.state == "idle"
    ready.toggle_low_vram()  # and back, without a download
    assert ready.fetched == [second] and ready.engine.quant == first and ready.engine.loaded


@pytest.mark.parametrize("has_nvidia, first", [(True, None), (False, "int8")])
def test_a_failed_download_changes_nothing_and_says_so(ready, nvidia, has_nvidia, first):
    nvidia(has_nvidia)
    start_with(ready, first)
    before, ready.online = ready.engine, False
    ready.toggle_low_vram()
    assert ready.engine is before and before.loaded and ready.state == "idle"
    assert ready.cfg["asr"]["parakeet_quantization"] is None and saved(ready) is None
    assert "nothing was changed" in ready.tray.notes[-1][1]
    ready.online = True
    ready.toggle_low_vram()
    assert ready.engine.quant != first


def test_a_model_that_does_not_load_brings_the_old_one_back(ready):
    start_with(ready, None)
    ready.on_disk.add("int8")
    ready.broken = {"int8"}
    ready.toggle_low_vram()
    assert ready.engine.quant is None and ready.engine.loaded and ready.state == "idle"
    assert ready.cfg["asr"]["parakeet_quantization"] is None and "nothing was changed" in ready.tray.notes[-1][1]


def test_a_second_click_during_the_download_starts_nothing(ready, monkeypatch):
    start_with(ready, None)
    clicks = []
    real = lf.modelfetch.fetch
    monkeypatch.setattr(lf.modelfetch, "fetch", lambda *a: clicks.append(ready.toggle_low_vram()) or real(*a))
    ready.toggle_low_vram()
    assert ready.fetched == ["int8"] and any("still being downloaded" in m for _, m in ready.tray.notes)


def test_the_switch_waits_for_the_dictations_that_are_running(ready):
    start_with(ready, None)
    ready.on_disk.add("int8")
    before = ready.engine
    with ready._pipe_lock:  # held while a dictation is transcribed
        switch = Thread(target=ready._switch_precision, args=(True,), daemon=True)
        switch.start()
        deadline = time.time() + 5
        while not ready._pipe_lock.waiting() and switch.is_alive() and time.time() < deadline:
            time.sleep(0.01)
        assert ready.engine is before and before.loaded
    switch.join(5)
    assert ready.engine.quant == "int8"


def test_a_switch_while_paused_applies_on_resume(ready):
    start_with(ready, None)
    ready.on_disk.add("int8")
    ready.pause()
    ready.toggle_low_vram()
    assert "next time" in ready.tray.notes[-1][1] and saved(ready) == "int8" and ready.state == "paused"
    ready.resume()
    assert ready.engine.quant == "int8" and ready.engine.loaded and ready.state == "idle"


@pytest.mark.parametrize("broken", [set(), {"int8"}])
def test_pausing_during_the_switch_leaves_the_dot_on_paused(ready, broken):
    start_with(ready, None)
    ready.on_disk.add("int8")
    ready.broken = broken
    real = ready.replace_engine

    def replace(**kw):
        real(**kw)
        ready.pause()

    ready.replace_engine = replace
    ready.toggle_low_vram()
    assert ready.paused and ready.state == "paused" and not ready.engine.loaded


def test_a_recording_that_goes_on_during_the_switch_is_kept(ready):
    start_with(ready, None)
    ready.on_disk.add("int8")
    ready.recorder.recording, ready.state = False, "idle"
    real = ready.replace_engine

    def replace(**kw):
        ready.recorder.recording, ready.state = True, "listening"  # the key goes down now
        real(**kw)

    ready.replace_engine = replace
    ready.toggle_low_vram()
    assert ready.engine.quant == "int8" and ready.state == "listening"
