"""When the app contacts Ollama, and when it must leave it alone."""
import json
from types import SimpleNamespace

import pytest

from .test_load_failure import app  # noqa: F401 - the fixture: a real App without hardware

lf = pytest.importorskip("localflow.__main__")
from localflow import llmtrial  # noqa: E402


class Session:
    """Counts every request that would have gone to Ollama."""

    def __init__(self): self.urls = []

    def get(self, url, **kw):
        self.urls.append(url)
        return SimpleNamespace(ok=True, status_code=200, raise_for_status=lambda: None,
                               json=lambda: {"models": [{"name": "gemma3:4b"}]})

    post = get


@pytest.fixture
def ready(app, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lf, "create_engine", lambda cfg: SimpleNamespace(
        name="parakeet", load=lambda: None, warmup=lambda: 0.0, unload=lambda: None, on_gpu=lambda: False))
    monkeypatch.setattr(lf, "model_is_cached", lambda cfg: True)
    monkeypatch.setattr(lf.sounds, "play", lambda *a: None)
    monkeypatch.setattr(lf.modelfetch, "fetch_missing", lambda cfg: None)
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "Notes")
    monkeypatch.setattr(lf.threading, "Thread", lambda target, args=(), kwargs=None, **k: SimpleNamespace(
        start=lambda: target(*args, **(kwargs or {}))))
    app._start_level_feed = lambda: None
    app.recorder.start = app.recorder.stop = lambda **k: None
    del app.llm_mon.start  # the fixture's stub: the real monitor is wanted here
    app.llm_mon._timer_factory = lambda s, fn: SimpleNamespace(start=lambda: None, cancel=lambda: None)
    app.llm_mon.launcher = SimpleNamespace(installed=lambda: False)
    app.llm.session = Session()
    app.warmed, app.trials = [], []
    app.llm.warmup = lambda level="light", **k: app.warmed.append(level) or 1.0
    app.llm_trial = llmtrial.LlmTrial(app.cfg["llm"], app.llm, tmp_path / "trial.json")
    app.llm_trial.run = lambda level, idle: app.trials.append(level) or ""
    return app


def use_everything(app):  # noqa: F811
    """Start, dictate, pause and resume, ask from the phone."""
    app.load_models()
    assert app.ready
    app.start_recording()
    app.set_state("idle")
    app.server_status()
    app.warm_remote()
    app.pause()
    app.resume()


def too_slow(app, tmp_path):  # noqa: F811
    (tmp_path / "trial.json").write_text(json.dumps({**app.llm_trial._key(), "fast": False, "ms": 1500}))
    app.llm_trial = llmtrial.LlmTrial(app.cfg["llm"], app.llm, tmp_path / "trial.json")


def test_with_an_nvidia_card_nothing_changes(ready):
    use_everything(ready)
    assert ready.llm_ok and ready.warmed and not ready.trials


def test_a_model_that_is_too_slow_is_never_contacted(ready, tmp_path, nvidia):
    nvidia(False)
    too_slow(ready, tmp_path)
    use_everything(ready)
    ready.toggle_handsfree()
    ready.set_level("medium")
    ready.llm_mon._tick()
    assert ready.llm.session.urls == [] and ready.warmed == [] and not ready.llm_ok
    assert ("label", "AI cleanup is off: gemma3:4b is too slow on this computer") in ready.menu_spec()


def test_level_none_leaves_ollama_alone(ready):
    ready.cfg["cleanup"]["level"] = "none"
    ready.load_models()
    ready.start_recording()
    ready.set_state("idle")
    ready.pause()
    ready.resume()
    ready.llm_mon._tick()
    assert ready.llm.session.urls == [] and ready.warmed == []
    ready.toggle_handsfree()  # cleanup.handsfree_level is still "high"
    assert ready.llm_ok and ready.warmed


def test_per_app_and_polish_levels_still_get_their_model(ready):
    ready.cfg["cleanup"].update(level="none", per_app={"notes": "medium"})
    ready.load_models()
    assert not ready.llm.session.urls
    ready.start_recording()
    assert ready.llm_ok
    ready.set_state("idle")
    ready.cfg["cleanup"]["per_app"] = {}
    ready.llm.session.urls.clear()
    ready.llm.last_ok = 0.0
    ready.warmed.clear()
    ready.start_recording(polish=True)
    assert ready.warmed == ["high"]


def test_choosing_a_level_again_finds_ollama(ready):
    ready.cfg["cleanup"]["level"] = "none"
    ready.load_models()
    ready.set_level("medium")
    assert ready.llm_ok and "medium" in ready.warmed


def test_the_trial_runs_first_and_dictation_does_not_wait_for_it(ready, nvidia):
    nvidia(False)
    ready.load_models()
    assert ready.trials == [ready.cfg["cleanup"]["level"]] and ready.warmed == []
    assert not ready.llm_ok  # rules only until the result is there
    ready.llm_trial._save(True, 500)
    assert ready.llm_ok


def test_the_trial_waits_for_dictations_from_the_phone_and_calls_too(ready, nvidia):
    nvidia(False)
    idles = []
    ready.llm_trial.run = lambda level, idle: idles.append(idle) or ""
    ready.load_models()
    (idle,) = idles
    assert idle()
    with ready._pipe_lock:  # held while a dictation is transcribed, wherever it comes from
        assert not idle()
    ready.set_state("listening")
    assert not idle()
    ready.set_state("done")
    assert idle()
    ready.calls = SimpleNamespace(busy=True, active=True)
    assert not idle()


def test_a_trial_that_lost_ollama_is_repeated_when_it_is_back(ready, nvidia):
    nvidia(False)
    ready.llm_trial.run = lambda level, idle: ready.trials.append(level) or "error ConnectTimeout"
    ready.load_models()
    assert not ready.llm_mon.ok
    ready.llm_trial.run = lambda level, idle: ready.trials.append(level) or ""
    ready.llm_mon._tick()
    assert len(ready.trials) == 2


def test_no_warm_up_during_a_call(ready, nvidia):
    nvidia(False)
    ready.load_models()
    ready.warmed.clear()
    ready.calls = SimpleNamespace(busy=True, active=True)
    ready.start_recording()
    ready.set_level("high")
    assert ready.llm.warm_now() is False and ready.warmed == []


def test_doctor_says_why_ai_cleanup_is_off(ready, tmp_path, nvidia, monkeypatch):
    from localflow import doctor

    monkeypatch.setattr(llmtrial, "RESULT_PATH", tmp_path / "trial.json")
    cfg = ready.cfg
    assert doctor._c_ai_cleanup(cfg)[1] == "on"
    nvidia(False)
    assert "not decided" in doctor._c_ai_cleanup(cfg)[1]
    too_slow(ready, tmp_path)
    assert "too slow on this computer" in doctor._c_ai_cleanup(cfg)[1]
    cfg["llm"]["enabled"] = False
    assert "switched off" in doctor._c_ai_cleanup(cfg)[1]
    cfg["llm"]["enabled"] = True
    cfg["cleanup"]["level"] = "none"
    assert "cleanup.level is none" in doctor._c_ai_cleanup(cfg)[1]
