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
    app.cfg["cleanup"].update(level="medium", handsfree_level="high")  # AI chosen; the default is rules only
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
    ready.cfg["cleanup"].update(level="none", handsfree_level="none", per_app={"notes": "medium"})
    ready.load_models()
    assert not ready.llm.session.urls
    ready.start_recording()
    assert ready.llm_ok
    ready.set_state("idle")
    ready.cfg["cleanup"]["per_app"] = {}
    ready.llm.session.urls.clear()
    ready.warmed.clear()
    ready.llm.is_loaded = lambda: bool(ready.warmed)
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
    assert "hands-free" in doctor._c_ai_cleanup(cfg)[1]
    cfg["cleanup"]["handsfree_level"] = "none"
    assert "built-in rules only" in doctor._c_ai_cleanup(cfg)[1]


# ---------------------------------------------------------------- the default: built-in rules only
@pytest.fixture
def rules(ready):
    ready.cfg["cleanup"].update(level="none", handsfree_level="none")
    return ready


def notes(app):  # noqa: F811
    return " ".join(text for _, text in app.tray.notes)


def test_a_new_install_never_contacts_ollama(rules):
    from localflow import config

    assert config.DEFAULTS["cleanup"]["level"] == config.DEFAULTS["cleanup"]["handsfree_level"] == "none"
    use_everything(rules)
    rules._submit = lambda *a: None
    rules.toggle_handsfree()
    rules.toggle_handsfree()
    rules.llm_mon._tick()
    status = rules.server_status()
    assert rules.llm.session.urls == [] and rules.warmed == [] and rules.trials == []
    assert (status["llm"], status["llm_ok"]) == ("", False)


def test_the_menu_switches_everything_to_ai_and_back(rules):
    rules.load_models()
    freed = []
    rules.llm.unload = lambda: freed.append(1)
    rules.set_ai(True)
    assert rules.cfg["cleanup"]["level"] == rules.cfg["cleanup"]["handsfree_level"] == "medium"
    assert rules.llm_ok and rules.warmed and rules.server_status()["llm"] == "gemma3:4b"
    rules.set_ai(False)
    assert rules.cfg["cleanup"]["level"] == rules.cfg["cleanup"]["handsfree_level"] == "none" and freed


def test_choosing_ai_without_ollama_says_what_is_missing(rules, monkeypatch):
    rules.load_models()
    rules.llm.available = rules.llm.has_model = lambda *a: False
    rules.set_ai(True)
    assert "needs Ollama" in notes(rules) and "3.3 GB" in notes(rules)


def test_polish_finds_and_loads_the_model_on_demand_and_says_that_it_waits(rules):
    rules.load_models()
    rules.llm.is_loaded = lambda: bool(rules.warmed)
    assert rules._polish_model(tell=True)
    assert rules.warmed == ["high"] and "Loading the AI model" in notes(rules)
    rules.tray.notes.clear()
    assert rules._polish_model(tell=True) and not rules.tray.notes  # loaded now: nothing to say
    rules.llm_mon._tick()
    assert not rules._llm_wanted()


def test_polish_says_once_what_is_missing(rules):
    rules.load_models()
    rules.llm.has_model = lambda *a: False
    for _ in range(3):
        assert rules._polish_model(tell=True) is False
    assert notes(rules).count("ollama pull gemma3:4b") == 1
    rules.llm.available = lambda: False
    assert rules._polish_model(tell=True) is False
    assert notes(rules).count("needs Ollama") == 1


def test_polish_starts_an_ollama_that_is_only_not_running(rules, monkeypatch):
    up, started = [], []
    monkeypatch.setattr(lf.time, "sleep", lambda s: up.append(1) if started else None)
    rules.load_models()
    rules.llm.available = rules.llm.has_model = lambda *a: bool(up)
    rules.llm.is_loaded = lambda: bool(rules.warmed)
    rules.llm_mon.launcher = SimpleNamespace(installed=lambda: True, running=lambda: bool(started),
                                             start=lambda: (started.append(1), (True, "test"))[1])
    assert rules._polish_model(tell=True) and started == [1]


def test_a_phone_request_may_still_ask_for_the_model(rules):
    rules.load_models()
    rules.run_pipeline = lambda *a, **k: lf.PipelineResult(empty=True)
    rules.dictate_remote(None, "ptt", None, "phone")
    assert rules.llm.session.urls == []
    rules.dictate_remote(None, "ptt", "medium", "phone")
    assert rules.llm.session.urls


def test_the_name_of_a_call_may_still_come_from_a_model_that_is_there(rules):
    rules.load_models()
    client, keep = rules._naming_model()
    assert client is rules.llm and 0 < keep <= 60
    rules.llm.has_model = lambda *a: False
    assert rules._naming_model() is None
