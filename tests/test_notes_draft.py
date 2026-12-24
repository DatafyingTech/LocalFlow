"""What becomes of the answer of a language model about a made-up call."""
import contextlib

import pytest

from localflow import config, notes_draft, notesmodel

CALL = [("Caller", "Hi, this is Sandra from the front desk. My printer shows error forty nine and nobody can print."),
        ("Me", "Okay Sandra, I'm on your computer now. I'm clearing the queue and restarting the print spooler. Try a page, please."),
        ("Caller", "It works! Thank you."), ("Me", "Great. A new toner comes on Thursday. Bye.")]
NOTES = """- Sandra from the front desk called because her printer showed error 49.
- The technician cleared the queue and restarted the print spooler.
{more}- A test page came out fine.
STATUS: {status}"""
EMAIL = "Your printer showed an error and nobody could print. I cleared the queue, and it works again. If it comes back, just call us."


def draft(more="", status="solved", email=EMAIL, lines=CALL):
    asked = []

    def ask(messages, most):
        asked.append(messages)
        return email if len(messages) > 2 else NOTES.format(more=more and more + "\n", status=status)

    return notes_draft.draft(lines, "Me", ask), asked


def test_notes_and_an_email():
    (notes, greet, email, unsure), asked = draft()
    assert notes == ["Sandra from the front desk called because her printer showed error 49.",
                     "Cleared the queue and restarted the print spooler.", "A test page came out fine."]
    assert greet == "Sandra" and email == EMAIL and not unsure and len(asked) == 2
    assert "Technician: Okay Sandra" in asked[0][1]["content"]


@pytest.mark.parametrize("status", ["partly", "open", "handed over", "", "unknown"])
def test_an_email_only_when_it_was_solved(status):
    (_, _, email, _), asked = draft(status=status)
    assert not email and len(asked) == 1


@pytest.mark.parametrize("line", [
    "- Replaced the toner.", "- The technician reinstalled the driver.", "- Updated the firmware.", "- Error 50 was shown.",
    "- The technician called Robert.", "- Sent it to Contoso."])
def test_what_nobody_spoke_of_is_shown_apart_and_there_is_no_email(line):
    (notes, _, email, unsure), _ = draft(line)
    assert len(unsure) == 1 and len(notes) == 3 and not email


@pytest.mark.parametrize("line", [
    "- The toner will be replaced on Thursday.", "- Restarted the spooler and tried a page.", "- Sandra confirmed that it works.",
    "- The technician said that the toner was not replaced yet.", "- Sandra sees the updated page."])
def test_what_was_said_stays(line):
    assert not draft(line)[0].unsure


@pytest.mark.parametrize("said, numbers", [
    ("fifty one gig", {"51"}), ("two hundred and twelve files", {"212"}), ("five five one eight", {"5518"}), ("three hundred and something", {"300"}),
    ("room 0412", {"412"}), ("thirteen forty two", {"1342", "13", "42"}), ("two forty", {"240"})])
def test_spoken_numbers(said, numbers):
    assert numbers <= notes_draft._numbers(said)


@pytest.mark.parametrize("email", [
    "Hi Sandra, your printer works again. Thank you, Alex", "Subject: Your printer\n\nHello Sandra,\n\nyour printer works again.\n\nBest regards,\nAlex"])
def test_greeting_and_signature_come_from_the_app(email):
    assert draft(email=email)[0].email == "Your printer works again."


@pytest.mark.parametrize("email", ["I replaced the toner.", "Your printer works and", ""])
def test_an_email_that_claims_too_much_or_breaks_off_is_not_shown(email):
    assert draft(email=email)[0].email == ""


def test_lines_that_say_nothing_are_left_out():
    assert len(draft("- Ended the call.\n- No further action was needed.\n- Caller thanked the technician.")[0].notes) == 3


@pytest.mark.parametrize("answer", ["", "I am sorry.", "STATUS: solved"])
def test_an_answer_without_notes(answer):
    with contextlib.suppress(ValueError):
        assert not notes_draft.draft(CALL, "Me", lambda *a: answer).email


def test_a_long_call_is_read_in_parts(monkeypatch):
    monkeypatch.setattr(notes_draft, "WORDS", 25)
    (notes, _, email, _), asked = draft()
    assert len([m for m in asked if len(m) == 2]) == 2 and len(notes) == 3 and email


@pytest.mark.parametrize("answer, through", [
    ("- One thing.\n- Another", False), ("- One thing.\nSTATUS: solved\n", True), ("- One thing.\n- One thing.\n", True),
    ("".join(f"- Thing {n}.\n" for n in range(13)), True)])
def test_when_the_model_is_stopped(answer, through):
    assert notes_draft.enough(answer) == through


def test_the_app_passes_labels_and_interruptions_through(monkeypatch):
    model = notesmodel.NotesModel(config.DEFAULTS)

    @contextlib.contextmanager
    def asking(busy):
        def ask(messages, most):
            assert "Agent:" not in str(messages[1:])
            if busy():
                raise notesmodel.callname.Interrupted
            return NOTES.format(more="", status="open")
        yield ask

    monkeypatch.setattr(model, "_asking", asking)
    lines = [("Agent" if side == "Me" else "Customer", text) for side, text in CALL]
    assert model.write(lines, "Agent", lambda: False).greet == "Sandra"
    with pytest.raises(notesmodel.callname.Interrupted):
        model.write(lines, "Agent", lambda: True)
