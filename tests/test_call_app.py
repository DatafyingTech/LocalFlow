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
    last_notes = None
    has_email = True
    def copy_notes(self, email=False): self.log.append(("copy", email))
    notes_state = ""
    unsaved = ""

    def __init__(self, log): self.log = log
    def start(self): self.active = self.busy = True; self.log.append("call start")  # noqa: E702
    def stop(self, reason=""): self.active = self.busy = False; self.log.append("call stop")  # noqa: E702
    def shutdown(self): self.log.append("call shutdown")
    def recover(self): self.log.append("recover")
    captions_shown = True
    def toggle_captions(self): self.captions_shown = not self.captions_shown; self.log.append("captions")  # noqa: E702
    def open_last(self): self.log.append("open last")
    def open_folder(self): self.log.append("open folder")
    def copy_unsaved(self): self.log.append("copy")


@pytest.fixture
def ready(app, monkeypatch):  # noqa: F811
    log = []
    monkeypatch.setattr(lf, "create_engine", lambda cfg: Engine(log))
    monkeypatch.setattr(lf, "model_is_cached", lambda cfg: True)
    monkeypatch.setattr(lf.sounds, "play", lambda *a: None)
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
    assert [b[0] for b in app.call_spec()] == ["headphones"]
    app.calls._on_active(True)
    assert app.pill.in_call is True


def test_menu_and_dot_start_and_stop_a_call(ready):
    assert ready.log == ["load", "recover"]
    assert "Stop call transcript" not in labels(ready)
    labels(ready)["Start call transcript"]()
    assert [b[0] for b in ready.call_spec()] == ["stop", "captions"]
    assert "Start call transcript" not in labels(ready)
    labels(ready)["Hide captions"]()
    assert [b[0] for b in ready.call_spec()] == ["stop", "captions_off"]
    ready.call_spec()[1][1]()
    assert "Hide captions" in labels(ready)
    ready.call_spec()[0][1]()
    ready.calls.last_transcript = "a file"
    assert [b[0] for b in ready.call_spec()][:2] == ["headphones", "transcript"]
    ready.call_spec()[1][1]()
    labels(ready)["Open transcripts folder"]()
    assert ready.log[2:] == ["call start", "captions", "captions", "call stop", "open last", "open folder"]


def test_the_menu_offers_a_copy_only_of_an_unsaved_transcript(ready):
    assert "Copy unsaved call transcript" not in labels(ready)
    ready.calls.unsaved = "text"
    labels(ready)["Copy unsaved call transcript"]()
    assert ready.log[-1] == "copy"


@pytest.mark.parametrize("has_nvidia, used", [(True, True), (True, False), (False, True)])
def test_a_call_holds_back_the_cleanup_model_only_without_an_nvidia_card(ready, nvidia, has_nvidia, used):
    nvidia(has_nvidia, used)
    assert not ready.llm.hold()
    ready.start_call()
    assert ready.llm.hold() is (not has_nvidia)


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


@pytest.mark.parametrize("change, keeps", [
    ({}, 1800),
    ({"slow": True}, 0),  # too slow for dictation, but nobody waits for the name of a file
    ({"enabled": False}, None), ({"level": "none", "handsfree_level": "none"}, 30), ({"gone": True}, None),
])
def test_which_model_names_the_transcripts(ready, change, keeps):
    ready.llm.available = lambda: "gone" not in change
    ready._llm_off = lambda: "too slow" if "slow" in change else ""
    ready.cfg["llm"].update(enabled=change.get("enabled", "auto"))
    ready.llm.has_model = ready.llm.available
    ready.cfg["cleanup"].update(level=change.get("level", "medium"), handsfree_level=change.get("handsfree_level", "high"))
    ready.llm.keep_alive = 1800
    assert ready._naming_model() == (None if keeps is None else (ready.llm, keeps))


# ---------------------------------------------------------------- notes
@pytest.fixture
def noted(ready, monkeypatch):
    """A call has ended. The model is not set up; `ready.notes_setup` only says that it was started."""
    class Setup:
        running, done, total, problem = False, 40, 100, ""
        def start(self): self.running = True  # noqa: E704
        def cancel(self, wait=0.0): self.running = False  # noqa: E704

    monkeypatch.setattr(lf.threading, "Thread", lambda target, **k: types.SimpleNamespace(start=target))
    ready.calls.last_transcript, ready.calls.notes_state = "a file", "missing"
    ready.calls.write_notes = lambda path=None: ready.log.append(("write", path))
    ready.calls.open_last_notes = lambda: ready.log.append("open notes")
    ready.notes_model = types.SimpleNamespace(ready=False, refresh=lambda: None)
    ready.notes_setup = Setup()
    ready.cfg["call"]["notes"] = "click"
    ready.log.clear()
    return ready


def test_nothing_is_offered_until_somebody_wants_to_try_notes(noted):
    noted.cfg["call"]["notes"] = lf.config.DEFAULTS["call"]["notes"]
    assert [b[0] for b in noted.call_spec()] == ["headphones", "transcript"] and "Write notes for the last call" not in labels(noted)
    ((name, entry),) = notes_menu(noted).items()
    assert "mistakes" in name and not entry[2]()
    entry[3]()
    assert entry[2]() and lf.config.load(noted.cfg_path)["call"]["notes"] == "click" and noted.pill.asked_for == noted._show_notes_setup
    entry[3]()
    assert not entry[2]() and lf.config.load(noted.cfg_path)["call"]["notes"] is False


def test_the_notepad_is_there_after_a_call_and_nothing_starts_without_a_click(noted):
    assert [b[0] for b in noted.call_spec()] == ["headphones", "transcript", "notes_new"]
    assert "Write notes for the last call" in labels(noted) and not hasattr(noted.pill, "asked_for") and not noted.tray.notes[1:]
    noted.call_spec()[2][1]()
    assert noted.pill.asked_for == noted._show_notes_setup and not noted.notes_setup.running and not noted.log


def test_setting_up_shows_and_then_writes_the_notes_of_that_call(noted):
    noted.call_notes()
    noted._start_notes_setup()
    assert noted.call_spec()[2][0] == "notes_setup" and "Setting up call notes (40 %)" in labels(noted)
    noted.calls.last_transcript = "a later file"
    noted.notes_setup.running = False
    noted._notes_set_up("")
    assert noted.log == [("write", "a file")]


def test_a_failed_setup_is_told_when_its_window_is_closed(noted):
    noted.call_notes()
    noted._notes_set_up("There is no internet connection.")
    assert "no internet" in noted.tray.notes[-1][1] and not noted.log and "Write notes for the last call" in labels(noted)
    before = len(noted.tray.notes)
    noted._notes_window = types.SimpleNamespace(seen=True)
    noted._notes_set_up("There is no internet connection.")
    assert len(noted.tray.notes) == before


@pytest.mark.parametrize("state, icon, entry", [
    ("there", "notes", "Open last call notes"), ("writing", "notes_busy", None), ("missing", "notes_new", "Write notes for the last call")])
def test_dot_and_menu_say_the_same_about_the_notes(noted, state, icon, entry):
    noted.notes_model.ready = True
    noted.calls.notes_state = state
    assert noted.call_spec()[2][0] == icon
    wanted = {"Open last call notes", "Write notes for the last call"}
    assert wanted & set(labels(noted)) == ({entry} if entry else set())
    noted.call_spec()[2][1]()
    assert noted.log == {"there": ["open notes"], "writing": [], "missing": [("write", "a file")]}[state]
    assert ("being written" in noted.tray.notes[-1][1]) == (state == "writing") if noted.tray.notes else state != "writing"


def test_the_menu_copies_what_goes_into_the_ticket(noted):
    noted.calls.notes_state = "there"
    labels(noted)["Copy work notes"]()
    labels(noted)["Copy resolution e-mail"]()
    assert noted.log == [("copy", False), ("copy", True)]
    noted.calls.has_email = False
    assert "Copy resolution e-mail" not in labels(noted) and "Copy work notes" in labels(noted)
    noted.calls.notes_state = "missing"
    assert "Copy work notes" not in labels(noted)


def notes_menu(app):  # noqa: F811
    items = next(i[2] for i in app.menu_spec() if i[1:2] == ("Call notes",))()
    return {i[1]: i for i in items if len(i) > 1}


def test_the_settings_offer_only_what_can_work(noted):
    trial = "Try call notes (they can contain mistakes)"
    assert list(notes_menu(noted)) == [trial, "Set up call notes...", "Your name for e-mails..."]
    noted.notes_model.ready = True
    menu = notes_menu(noted)
    assert list(menu) == [trial, "Write notes after every call", "Open them when they are ready", "Your name for e-mails..."]
    _, _, on, toggle = menu["Write notes after every call"]
    assert not on()
    toggle()
    assert on() and lf.config.load(noted.cfg_path)["call"]["notes"] == "always"
    toggle()
    assert not on() and lf.config.load(noted.cfg_path)["call"]["notes"] == "click"


def test_the_model_can_be_removed_but_not_while_it_writes(noted):
    folder = lf.notesmodel.folder()
    folder.mkdir(parents=True)
    (folder / "weights.gguf").write_bytes(bytes(100))
    (name,) = [n for n in notes_menu(noted) if n.startswith("Remove")]
    noted.calls.notes_state = "writing"
    notes_menu(noted)[name][2]()
    assert folder.exists()
    noted.calls.notes_state = "there"
    notes_menu(noted)[name][2]()
    assert not folder.exists() and not [n for n in notes_menu(noted) if n.startswith("Remove")]


def test_quitting_stops_the_setup(noted):
    noted.notes_setup.running = True
    noted.quit()
    assert not noted.notes_setup.running
