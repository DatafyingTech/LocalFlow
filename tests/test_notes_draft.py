"""What becomes of a model's answer: only what the call proves gets into the notes. Calls and names are made up."""
import contextlib

import pytest

from localflow import config, notes_draft, notesmodel

CALL = [("Me", "Service desk, this is Alex, how can I help?"),
        ("Caller", "Hi Alex, this is Sandra from the front desk. My printer shows error 49 and nobody can print."),
        ("Me", "Okay Sandra, let me connect to your computer. I'm restarting the print spooler now. Okay, that's done."),
        ("Me", "Please turn the printer off and on again."),
        ("Caller", "Done. It is starting up."),
        ("Me", "I just sent a test page. Is it there?"),
        ("Caller", "Yes, it came out fine. The printer works again. Thank you!"),
        ("Me", "If it comes back, we could replace the network cable. Bye, Sandra.")]

ANSWER = """support: yes
caller: Sandra
problem: The printer showed error 49.
did: Restarted the print spooler.
caller did: Turned the printer off and on again.
did: Sent a test page.
result: The printer works again.
{more}
solved: yes
call: support"""


def draft(more="", lines=CALL):
    asked = []
    return notes_draft.draft(lines, "Me", "Caller", lambda messages, most, penalty=1.0: asked.append(messages) or ANSWER.format(more=more)), asked


def test_what_was_said_is_kept_and_the_email_says_no_more():
    (notes, greet, email, _), asked = draft()
    text = " ".join(note.text for note in notes)
    assert greet == "Sandra" and len(asked) == 1
    assert all(note.words and note.words.split()[0] in CALL[note.line - 1][1] for note in notes)
    assert all(part in text for part in ("error 49", "print spooler", "test page")) and "spooler" in email


@pytest.mark.parametrize("more", [
    "did: Replaced the network cable.",  # only an idea for later
    "did: Updated the printer driver.", "did: Restarted the server SRV-22.", "problem: The printer showed error 50.",
    "result: The scanner works again.", "cause: The toner was empty."])
def test_what_nobody_said_is_dropped(more):
    (notes, _, email, unsure), _ = draft(more)
    (without, _, email_without, unsure_without), _ = draft()
    assert (notes, email, unsure) == (without, email_without, unsure_without)


@pytest.mark.parametrize("answer", ["", "I am sorry, I cannot help with that.", "{}", "did " * 400])
def test_an_answer_without_facts_never_becomes_an_email(answer):
    with contextlib.suppress(ValueError):
        assert notes_draft.draft(CALL, "Me", "Caller", lambda messages, most, penalty=1.0: answer).email == ""


def test_a_private_call_gets_no_notes():
    lines = [("Caller", "Hey, are we still on for dinner on Saturday?"), ("Me", "Sure, seven at your place? I'll bring dessert."),
             ("Caller", "Perfect, see you then. Say hello to your sister.")]
    assert notes_draft.draft(lines, "Me", "Caller", lambda *a: pytest.fail("asked")).notes == []


FIXED = [("Caller", "Hi, this is Sandra from the front desk. My printer shows error 49 and nobody can print."), *CALL[2:]]


@pytest.mark.parametrize("kind, asked, written", [("support", False, True), ("private", False, False), ("sales", False, False), ("private", True, True)])
def test_the_model_tells_support_from_other_calls_and_somebody_who_asks_gets_notes(kind, asked, written):
    """Nobody says "service desk" here, and there is no ticket number."""
    answer = ANSWER.format(more="").replace("call: support", f"call: {kind}")
    assert bool(notes_draft.draft(FIXED, "Me", "Caller", lambda *a: answer, asked).notes) == written


def test_who_answers_as_the_desk_gets_notes_whatever_the_model_says():
    assert notes_draft.draft(CALL, "Me", "Caller", lambda *a: ANSWER.format(more="").replace("call: support", "call: private")).notes


def test_the_app_passes_labels_and_interruptions_through(monkeypatch):
    model = notesmodel.NotesModel(config.DEFAULTS)

    @contextlib.contextmanager
    def asking(busy):
        def ask(messages, most, penalty=1.0):
            assert "Agent:" not in str(messages[1:])
            if busy():
                raise notesmodel.callname.Interrupted
            return ANSWER.format(more="")
        yield ask

    monkeypatch.setattr(model, "_asking", asking)
    lines = [("Agent" if side == "Me" else "Customer", text) for side, text in CALL]
    written = model.write(lines, "Agent", "Customer", lambda: False)
    assert written.greet == "Sandra" and written.notes and written.email
    with pytest.raises(notesmodel.callname.Interrupted):
        model.write(lines, "Agent", "Customer", lambda: True)


LEDGER = [("Caller", "Hi, this is Sandra in accounting. The ledger program closes itself when I export."),
          ("Me", "Okay Sandra. I cleared the export cache. Try again, please."), ("Caller", "Same thing."),
          ("Me", "Then I'm sending this to the applications team with the crash log. Does it work on Colin's computer?"),
          ("Caller", "Colin's works, yeah."), ("Me", "Then use that one for now.")]
LEDGER_ANSWER = """caller: Sandra
problem: The ledger program closed itself on export.
did: Cleared the export cache.
result: The ledger program works on Colin's computer.
solved: yes
call: support"""


def test_notes_say_that_it_was_not_fixed_and_who_has_it_now():
    notes, _, email, _ = notes_draft.draft(LEDGER, "Me", "Caller", lambda *a: LEDGER_ANSWER)
    text = "\n".join(note.text for note in notes)
    assert 'caller said "Same thing"' in text and "sending this to the applications team" in text
    assert "Colin's works" not in text and not email


def test_nope_to_anything_else_is_not_a_failure():
    lines = [*CALL[:-1], ("Me", "Great. Anything else?"), ("Caller", "Nope, that's it.")]
    assert notes_draft.draft(lines, "Me", "Caller", lambda *a: ANSWER.format(more="")).email
    failed = [*CALL[:-2], ("Caller", "Nope, still the same error.")]
    notes, _, email, _ = notes_draft.draft(failed, "Me", "Caller", lambda *a: ANSWER.format(more=""))
    assert not email and any("still the same" in note.text for note in notes) and not any("works again" in note.text for note in notes)
