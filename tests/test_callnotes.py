"""Notes for calls, with made-up calls and a stand-in for the model."""
import logging
import threading
import time

import pytest

pytest.importorskip("numpy")

from localflow import callname, callnotes, config, notesmodel  # noqa: E402
from localflow.notes_draft import Draft, Note  # noqa: E402

CALL = """Call transcript
2026-12-23, 13:05 to 13:09 (4 min)

[13:05:01] Caller: Hi, this is Sandra from Lakeside Dental. Our printer at the front desk is offline, and nobody can print anything.
[13:05:09] Me: Hi Sandra, let me take a look at it. What is the password for that PC?
[13:05:15] Caller: Sunflower22.
[13:05:20] Me: Thanks. I have restarted the print spooler now, can you try a test page?
[13:05:40] Caller: Yes, that came out fine. Thank you so much.
"""
def noted(*notes):
    return [Note(note, 0, "") for note in notes]


GOOD = Draft([Note("Caller reported that the front desk printer was offline.", 1, "Our printer at the front desk is offline"),
              Note("Restarted the print spooler.", 4, "I have restarted the print spooler now"), Note("Verified a test page.", 5, "Yes, that came out fine.")],
             "Sandra", "Your printer was offline. I restarted the print spooler, and a test page came out fine.", [Note("Asked for a password.", 2, "What is the password for that PC?")])


class Model:
    """Answers with `draft`, or does what `does` does."""

    def __init__(self, draft=GOOD):
        self.draft, self.does, self.asked = draft, None, []

    def write(self, lines, me, caller, busy, asked=False):
        self.asked.append(lines)
        self.anyway = asked
        if self.does:
            self.does(busy)
        return self.draft


def until_idle(writer):
    end = time.monotonic() + 5
    while writer.writing() and time.monotonic() < end:
        time.sleep(0.01)
    return not writer.writing()


def stall(busy):
    while not busy():
        time.sleep(0.01)
    raise callname.Interrupted


@pytest.fixture
def writer(tmp_path):
    cfg = config._deep_merge(config.DEFAULTS, {"call": {"technician": "René O'Example", "team": 'The "Example" Team'}})
    made = callnotes.Writer(cfg, Model(), busy=lambda: made.is_busy, done=lambda *a: made.results.append(a), quiet_s=0.1)
    made.is_busy, made.results, made.model, made.cfg = False, [], made._model, cfg
    made.path = tmp_path / "1.05 PM - Sandra - Printer offline - 2026-12-23.txt"
    made.path.write_text(CALL, encoding="utf-8")

    def wait(n=1):
        until = time.monotonic() + 10
        while len(made.results) < n:
            assert time.monotonic() < until, "no result"
            time.sleep(0.01)
        return made.results[-1]

    made.wait = wait
    yield made
    made.close()


def test_notes_and_an_email_ready_to_paste(writer, tmp_path):
    writer.add(writer.path, "why")
    transcript, notes, problem, why = writer.wait()
    assert (transcript, problem, why) == (writer.path, "", "why")
    assert notes.name == "1.05 PM - Sandra - Printer offline - 2026-12-23 - notes.txt" and callnotes.find(writer.path) == notes
    assert notes.read_text(encoding="utf-8") == """Draft, please check before you use it.

WORK NOTES
- Caller reported that the front desk printer was offline.
- Restarted the print spooler.
- Verified a test page.

RESOLUTION EMAIL
Hi Sandra,

Your printer was offline. I restarted the print spooler, and a test page came out fine.

Thank you,
René O'Example
The "Example" Team

NOT SURE, PLEASE CHECK
- Asked for a password.

FROM THE CALL
- Caller reported that the front desk printer was offline.
  13:05:01 Caller: "Our printer at the front desk is offline"
- Restarted the print spooler.
  13:05:20 Me: "I have restarted the print spooler now"
- Verified a test page.
  13:05:40 Caller: "Yes, that came out fine."
- Asked for a password.
  13:05:09 Me: "What is the password for that PC?"
"""
    assert callnotes.part(notes, callnotes.WORK).splitlines()[0] == "- Caller reported that the front desk printer was offline."
    assert callnotes.part(notes, callnotes.WORK).endswith("- Verified a test page.")
    email = callnotes.part(notes, callnotes.EMAIL)
    assert email.startswith("Hi Sandra,") and email.endswith('The "Example" Team')


@pytest.mark.parametrize("technician, team, end", [
    ("", "", "Thank you,\n"), ("Alex Example", "", "Thank you,\nAlex Example\n"), (None, "Example Team", "Thank you,\nExample Team\n")])
def test_empty_lines_of_the_signature_are_left_out(writer, technician, team, end):
    writer.cfg["call"].update(technician=technician, team=team)
    writer.add(writer.path)
    assert "\n\n" + end + "\nNOT SURE" in writer.wait()[1].read_text(encoding="utf-8")


def test_no_email_when_nothing_was_resolved(writer):
    writer.model.draft = Draft(noted("Caller reported that the printer was offline.", "Next: replace the printer."), "Sandra", "", [])
    writer.add(writer.path)
    notes = writer.wait()[1]
    text = notes.read_text(encoding="utf-8")
    assert "EMAIL" not in text and "NOT SURE" not in text and "FROM THE CALL" not in text and text.endswith("- Next: replace the printer.\n")
    assert callnotes.part(notes, callnotes.EMAIL) == ""
    notes.write_text(text.replace("offline", "out of toner").replace("\n", "\r\n"), encoding="utf-8", newline="")
    assert "out of toner" in callnotes.part(notes, callnotes.WORK)  # as somebody corrected it


def test_nothing_is_overwritten(writer):
    writer.path.with_name(writer.path.stem + " - notes.txt").write_text("mine")
    writer.add(writer.path)
    assert writer.wait()[1].name.endswith(" - notes (2).txt")
    assert writer.path.with_name(writer.path.stem + " - notes.txt").read_text() == "mine"


def test_secrets_reach_neither_the_model_nor_the_file(writer):
    writer.model.draft = Draft([Note("Signed in with the password sunflower22.", 3, "Sunflower22."), Note("- Restarted  the print spooler.", 4, "restarted")], "Sandra",
                               "I signed in with Sunflower 22. Your printer works again.", [Note("Password: Sunflower 22", 3, "Sunflower22")])
    writer.add(writer.path)
    text = writer.wait()[1].read_text(encoding="utf-8").lower()
    assert "sunflower" not in str(writer.model.asked).lower() + text
    assert "- restarted the print spooler.\n" in text and "your printer works again." in text


@pytest.mark.parametrize("draft", [Draft([], "", "Everything is fine.", []), Draft(noted("", "  - "), "", "", noted("Maybe."))])
def test_nothing_certain_means_no_file(writer, draft):
    writer.model.draft = draft
    writer.add(writer.path)
    assert writer.wait()[1:3] == (None, callnotes.NOT_SUPPORT) and callnotes.find(writer.path) is None and not writer.model.anyway
    writer.add(writer.path, "asked")
    assert writer.wait(2)[1:3] == (None, callnotes.NOTHING) and writer.model.anyway


def test_a_short_call_is_not_given_to_the_model(writer):
    writer.path.write_text("\n".join(CALL.splitlines()[:4]), encoding="utf-8")
    writer.add(writer.path)
    assert writer.wait()[1:3] == (None, callnotes.TOO_SHORT) and not writer.model.asked


@pytest.mark.parametrize("error", [ValueError("Sandra said"), OSError("Sandra"), KeyError("Sandra"), notesmodel.Problem("Too little memory.")])
def test_a_failure_is_told_and_no_call_text_is_logged(writer, caplog, error):
    caplog.set_level(logging.DEBUG)

    def fail(busy):
        raise error

    writer.model.does = fail
    writer.add(writer.path)
    problem = writer.wait()[2]
    assert problem.startswith(callnotes.FAILED) and "Sandra" not in caplog.text + problem
    assert ("Too little memory." in problem) == isinstance(error, notesmodel.Problem)
    assert until_idle(writer)


def test_a_model_that_answers_nonsense(writer):
    writer.model.draft = Draft(None, None, None, None)
    writer.add(writer.path)
    assert writer.wait()[1:3] == (None, callnotes.FAILED)


def test_dictation_interrupts_the_model_and_the_notes_come_later(writer):
    writer.model.does = stall
    writer.add(writer.path)
    while not writer.model.asked:
        time.sleep(0.01)
    writer.is_busy, writer.model.does = True, None
    time.sleep(0.4)
    assert len(writer.model.asked) == 1 and writer.writing() == [writer.path] and not writer.results
    writer.is_busy = False
    assert writer.wait()[1] is not None and len(writer.model.asked) == 2


def test_after_many_interruptions_it_gives_up_and_says_so(writer, monkeypatch):
    monkeypatch.setattr(callnotes, "TRIES", 2)

    def interrupted(busy):
        raise callname.Interrupted

    writer.model.does = interrupted
    writer.add(writer.path)
    assert writer.wait()[1:3] == (None, callnotes.GAVE_UP) and len(writer.model.asked) == 2


def test_too_little_memory_is_waited_for_unless_somebody_asked(writer, monkeypatch):
    monkeypatch.setattr(callnotes, "MEMORY_WAIT_S", 0.05)

    def full(busy):
        if len(writer.model.asked) < 3:
            raise notesmodel.NoMemory(notesmodel.NO_MEMORY)

    writer.model.does = full
    writer.add(writer.path)
    assert writer.wait()[1] is not None and len(writer.model.asked) == 3
    writer.model.asked.clear()
    writer.add(writer.path, "asked")
    assert notesmodel.NO_MEMORY in writer.wait(2)[2] and len(writer.model.asked) == 1


def test_a_model_that_stalls_is_stopped(writer, monkeypatch):
    monkeypatch.setattr(callnotes, "LIMIT_S", 0.3)
    writer.model.does = stall
    writer.add(writer.path)
    assert writer.wait()[1:3] == (None, callnotes.FAILED) and len(writer.model.asked) == 1


def test_the_app_closes_half_way(writer, tmp_path):
    writer.model.does = stall
    writer.add(writer.path)
    while not writer.model.asked:
        time.sleep(0.01)
    began = time.monotonic()
    writer.close()
    assert time.monotonic() - began < 1 and not writer.results and list(tmp_path.iterdir()) == [writer.path]
    writer.add(writer.path)
    assert len(writer.model.asked) == 1


def test_one_call_after_the_other_and_none_twice(writer, tmp_path):
    other, gate = tmp_path / "other.txt", threading.Event()
    other.write_text(CALL, encoding="utf-8")
    writer.model.does = lambda busy: gate.wait(5)
    for path in (writer.path, other, writer.path):
        writer.add(path)
    time.sleep(0.4)
    assert len(writer.model.asked) == 1
    gate.set()
    writer.wait(2)
    assert len(writer.model.asked) == 2 and {r[0] for r in writer.results} == {writer.path, other}


@pytest.mark.parametrize("said, guess, technician, greet", [
    ("C:Hi, this is Sandra Reyes.", "", "", "Sandra"),
    ("C:My name is Mr. Alvarez.", "", "", "Mr. Alvarez"),
    ("C:It is about the invoice, Jo here again.", "Jo", "", "Jo"),
    ("C:Are you there?", "Robert", "", ""),  # never said
    ("C:Thanks, Alex.", "Alex", "", ""),  # that is the technician
    ("C:So Alex told me to call.", "Alex", "Alex Example", ""),
])
def test_whom_the_email_greets(said, guess, technician, greet):
    lines = [("Me" if line[0] == "M" else "Caller", line[2:]) for line in said.split("|")]
    assert callnotes.greeting(lines, "Me", guess, technician) == greet
    assert ("Hello," in callnotes.render(GOOD, greet, "", "", [])) == (greet == "")


@pytest.mark.parametrize("note, about", [
    ("Caller reported that the printer was offline.", "printer was offline"), ("Caller reported: Outlook does not start.", "Outlook does not start"),
    ("Reset the password.", "")])
def test_what_the_call_was_about(note, about):
    assert callnotes.subject(note) == about


def test_the_notes_of_another_transcript_are_not_found(tmp_path):
    for name in ("a.txt", "a [1].txt", "a [1] - notes.txt", "ab - notes.txt"):
        (tmp_path / name).write_text("x")
    assert callnotes.find(tmp_path / "a.txt") is None and callnotes.find(tmp_path / "a [1].txt").name == "a [1] - notes.txt"
