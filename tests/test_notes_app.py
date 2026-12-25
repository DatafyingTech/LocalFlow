"""Call notes beside the rest of the app: dictation comes first, and what was said stays out of logs and reports."""
import contextlib
import logging
import time

import pytest

from .test_load_failure import app  # noqa: F401 - the fixture: a real App without hardware

lf = pytest.importorskip("localflow.__main__")

from localflow import callname, callnotes, calltranscript, doctor, notesmodel  # noqa: E402

CALL = """Call transcript
2026-12-23, 13:05 to 13:09 (4 min)

[13:05:01] Caller: Hi, this is Quillon from the front desk. My printer shows error 49, and nobody can print anything here.
[13:05:09] Me: Okay Quillon, let me connect to your computer. The password is Zanzibar77, right? I'm restarting the print spooler now. Okay, that's done.
[13:05:20] Caller: Yes, that is right. The printer works again. Thank you so much for the quick help.
"""
ANSWER = """- Quillon from the front desk called because the printer showed error 49.
- The technician restarted the print spooler.
- The printer works again.
STATUS: solved"""
SAID = ("quillon", "zanzibar", "spooler", "error 49", "front desk")


def until(done, seconds=8):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.005)


@pytest.fixture
def noted(app, monkeypatch, tmp_path):  # noqa: F811
    """An app that is ready, with a transcript, and a model that answers as soon as `app.answers` is true."""
    app.asked, app.gave_way, app.answers = [], [], True

    @contextlib.contextmanager
    def asking(busy):
        def ask(messages, most):
            app.asked.append(str(messages))
            while not app.answers:
                if busy():
                    app.gave_way.append(time.monotonic())
                    raise callname.Interrupted
                time.sleep(0.05)  # as often as callname.post looks
            return ANSWER
        yield ask

    monkeypatch.setattr(app.notes_model, "_asking", asking)
    monkeypatch.setattr(notesmodel, "installed", lambda: True)
    monkeypatch.setattr(lf.sounds, "play", lambda *a: None)
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "")
    monkeypatch.setattr(app, "_start_ahead", lambda: None)
    app.opened = []
    app.calls._open_file = app.opened.append
    app.calls._notes._quiet_s = 0.1
    app.recorder.start = lambda: None
    app.ready = True
    app.set_state("idle")
    app.path = tmp_path / "1.05 PM - Quillon - 2026-12-23.txt"
    app.path.write_text(CALL, encoding="utf-8")
    app.calls.last_transcript = app.path
    yield app
    app.set_state("idle")
    app.calls._notes.close()


def test_a_dictation_interrupts_the_notes_at_once_and_is_not_slower(noted):
    noted.answers = False
    began = time.perf_counter()
    noted.start_recording()
    alone = time.perf_counter() - began
    noted.set_state("idle")
    noted.calls.write_notes()
    until(lambda: noted.asked)
    pressed = time.monotonic()
    noted.start_recording()
    assert time.monotonic() - pressed < alone + 0.05  # it waits for nothing
    until(lambda: noted.gave_way)
    assert noted.gave_way[0] - pressed < 0.3
    noted.answers = True
    time.sleep(0.4)
    assert len(noted.asked) == 1 and not noted.opened  # nothing is asked while somebody speaks
    noted.set_state("processing")
    time.sleep(0.3)
    assert len(noted.asked) == 1
    noted.set_state("idle")
    until(lambda: noted.opened)
    assert noted.opened == [str(noted.calls.last_notes)] and len(noted.asked) == 3  # the notes twice, and the e-mail


def test_a_dictation_from_the_phone_interrupts_them_too(noted):
    noted.answers = False
    noted.calls.write_notes()
    until(lambda: noted.asked)
    with noted._pipe_lock:
        until(lambda: noted.gave_way, 0.5)
    noted.answers = True
    until(lambda: noted.opened)


@pytest.mark.parametrize("trouble", ["", "nonsense", "crash", "interrupted"])
def test_nothing_that_was_said_is_logged_or_shown(noted, caplog, monkeypatch, trouble):
    caplog.set_level(logging.DEBUG)
    if trouble == "nonsense":
        monkeypatch.setattr("localflow.notes_draft.enough", lambda text: False)
        monkeypatch.setitem(globals(), "ANSWER", "Quillon:")
    elif trouble == "crash":
        monkeypatch.setattr(callnotes, "render", lambda *a: {}["Quillon spooler"])
    elif trouble == "interrupted":
        noted.answers = False
        monkeypatch.setattr(callnotes, "TRIES", 1)
    noted.calls.write_notes()
    if trouble == "interrupted":
        until(lambda: noted.asked)
        noted.set_state("listening")
        until(lambda: noted.gave_way)
        noted.set_state("idle")
    until(lambda: noted.calls.notes_state != "writing")
    assert (noted.calls.last_notes is not None) == (trouble == "")
    told = (caplog.text + str(noted.tray.notes)).lower()
    assert "call notes" in caplog.text and not [word for word in SAID if word in told]


def test_the_report_of_the_doctor_holds_no_names_and_no_text(noted):
    noted.cfg["call"].update(folder=str(noted.path.parent), technician="Alex Example", team="Example Support Team")
    noted.calls.write_notes()
    until(lambda: noted.calls.last_notes)
    lf.config.save(noted.cfg, noted.cfg_path)
    report = " ".join(str(check(noted.cfg)) for check in (doctor._c_call_folder, doctor._c_call_notes)).lower()
    report += str(doctor._c_config(noted.cfg_path)).lower() + str(doctor._c_runtime_files(noted.path.parent)).lower()
    assert "(1 saved)" in report and not [word for word in (*SAID, "alex", "example support") if word in report]


def test_the_password_is_not_in_the_notes(noted):
    noted.calls.write_notes()
    until(lambda: noted.calls.last_notes)
    text = noted.calls.last_notes.read_text(encoding="utf-8")
    assert "print spooler" in text and "Zanzibar" not in text + str(noted.asked)
    assert calltranscript.latest([noted.path.parent]) == noted.calls.last_transcript
