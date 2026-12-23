"""Work notes and a resolution e-mail from a call, in a second file beside its transcript: "<same name> - notes.txt".

A small language model on this computer writes them (notesmodel.py), after the call and only while nobody
needs the computer. Passwords, codes and card numbers are taken out before it reads the call, and looked
for again in what it wrote (callsecrets.py).
"""
from __future__ import annotations

import glob
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import callname, callsecrets, notesmodel
from .calltranscript import write_checked
from .notesmodel import Draft

log = logging.getLogger("localflow.callnotes")

SUFFIX = " - notes"
MIN_WORDS = 40  # there is nothing to write about a shorter call
TRIES = 8  # every interruption by a dictation or a call costs one
QUIET_MAX_S = 60.0
MEMORY_WAIT_S = 60.0  # until it looks again whether enough memory is free
LIMIT_S = 1800.0  # a model that takes longer than this for one call is stuck

FAILED = "The notes for the last call could not be written. The transcript is saved."
TOO_SHORT = "The last call is too short for notes."
NOTHING = "There was nothing in the last call that is sure to belong into a ticket, so no notes were written."
GAVE_UP = 'The notes for the last call are not written, because the computer was needed. Choose "Write notes for the last call" later.'


# ---------------------------------------------------------------- the text
def greeting(lines: list[tuple[str, str]], me: str, guess: str, technician: str) -> str:
    """Whom the e-mail is for: as they introduced themselves, or the model's guess if it was said. "" if unsure."""
    who = callname.who_by_rules(lines, me)
    if not who and guess and callname.said(guess, lines):
        who = guess
    words = who.split()
    if not words or words[0].lower() in {*callname.owner(lines, me), *technician.lower().split()[:1]}:
        return ""
    title = words[0].rstrip(".").lower() in ("mr", "mrs", "ms", "dr", "doctor")
    return who if title else words[0]


def subject(notes: list[str]) -> str:
    """What the call was about, for the name of its transcript: the first thing that was reported."""
    told = re.match(r"(?:the )?caller (?:reported|said)(?: that|:)? (.+)", notes[0], re.IGNORECASE)
    return re.sub(r"^(?:the|a|an|his|her|their|my) ", "", told[1].strip(" \"“”."), flags=re.IGNORECASE) if told else ""


def render(draft: Draft, greet: str, technician: str, team: str) -> str:
    lines = ["WORK NOTES", *(f"- {note}" for note in draft.notes)]
    if draft.email:
        signature = [line for line in (technician, team) if line]
        lines += ["", "RESOLUTION EMAIL", f"Hi {greet}," if greet else "Hello,", "", draft.email, "", "Thank you,", *signature]
    return "\n".join(lines) + "\n"


def checked(draft: Draft, secrets: callsecrets.Secrets) -> Draft:
    """The draft as plain lines, without what must not leave the call."""
    notes = [re.sub(r"^[\s•*–—-]+", "", " ".join(note.split())) for note in draft.notes]
    notes = [note for note in (callsecrets.clean(note, secrets) for note in notes) if note]
    return Draft(list(dict.fromkeys(notes)), callsecrets.clean(draft.greet, secrets) and draft.greet,
                 callsecrets.clean(" ".join(draft.email.split()), secrets) if notes else "")


def find(transcript: Path) -> Path | None:
    """The newest notes for a transcript."""
    try:
        found = [(p.stat().st_mtime, p) for p in transcript.parent.glob(glob.escape(transcript.stem + SUFFIX) + "*.txt")]
    except OSError:
        return None
    return max(found, default=(0, None))[1]


# ---------------------------------------------------------------- the work
class Writer:
    """Writes the notes of one call after the other, on a thread of its own.

    `busy`: somebody dictates or is in a call. `done` gets the transcript, its notes, or None and what to
    tell the user, and the `why` of `add`. It is not called when the app closes. `rename` may give the
    transcript a name with what the call was about, and returns the name it has now."""

    def __init__(self, cfg: dict[str, Any], model: Any, *, busy: Callable[[], bool],
                 done: Callable[[Path, Path | None, str, str], None],
                 rename: Callable[[Path, str], Path] = lambda transcript, about: transcript, quiet_s: float = 2.0):
        self._cfg, self._model, self._done, self._rename, self._quiet_s = cfg, model, done, rename, quiet_s
        self._needed = busy
        self._closing = threading.Event()
        self._until = 0.0  # when the model has to be done with the present call
        self._one, self._lock = threading.Lock(), threading.Lock()
        self._jobs: dict[Path, threading.Thread] = {}

    def add(self, transcript: Path, why: str = "") -> None:
        with self._lock:
            if transcript in self._jobs or self._closing.is_set():
                return
            thread = self._jobs[transcript] = threading.Thread(target=self._run, args=(transcript, why), name="call-notes", daemon=True)
        thread.start()

    def writing(self, transcript: Path | None) -> bool:
        return transcript in self._jobs

    def close(self, timeout: float = 2.0) -> None:
        """Stop at once. What is not written can be asked for again after the next start."""
        self._closing.set()
        until = time.monotonic() + timeout
        for thread in list(self._jobs.values()):
            thread.join(max(0.0, until - time.monotonic()))

    # -------------------------------------------------------------- its thread
    def _busy(self) -> bool:
        return self._closing.is_set() or time.monotonic() > self._until or self._needed()

    def _run(self, transcript: Path, why: str) -> None:
        key, notes, problem = transcript, None, ""
        try:
            with self._one:
                draft, problem, greet = self._ask(transcript, patient=why != "asked")
                if draft is not None:
                    transcript = self._rename(transcript, subject(draft.notes))
                    text = render(draft, greet, *self._signature())
                    notes = write_checked(transcript.parent, transcript.stem + SUFFIX, text)
        except notesmodel.Problem as e:
            log.warning("the call notes could not be written: %s", e)
            problem = f"{FAILED} {e}"
        except Exception as e:  # the message could hold call text
            log.warning("the call notes could not be written: %s", type(e).__name__)
            problem = FAILED
        with self._lock:
            self._jobs.pop(key, None)
        if not self._closing.is_set():
            self._done(transcript, notes, problem, why)

    def _signature(self) -> list[str]:
        """The name and the team."""
        return [" ".join(str(self._cfg["call"].get(k) or "").split()) for k in ("technician", "team")]

    def _ask(self, transcript: Path, patient: bool) -> tuple[Draft | None, str, str]:
        """The checked draft, or what to tell the user, and whom the e-mail greets."""
        lines = callname.read(transcript.read_text(encoding="utf-8"))
        if sum(len(text.split()) for _, text in lines) < MIN_WORDS:
            return None, TOO_SHORT, ""
        me, caller = str(self._cfg["call"]["my_name"]), str(self._cfg["call"]["caller_name"])
        lines, secrets = callsecrets.hide(lines)
        for n in range(TRIES):
            if not self._wait_until_quiet(min(self._quiet_s * 2 ** n, QUIET_MAX_S)):
                return None, "", ""
            began = time.monotonic()
            self._until = began + LIMIT_S
            try:
                draft = checked(self._model.write(lines, me, caller, self._busy), secrets)
            except callname.Interrupted:
                if time.monotonic() > self._until:
                    raise TimeoutError from None
                log.info("the call notes wait: the computer is needed")
            except notesmodel.NoMemory:
                if not patient or n == TRIES - 1:
                    raise
                log.info("the call notes wait: too little free memory")
                self._closing.wait(MEMORY_WAIT_S)
            else:
                log.info("call notes written in %.0f s", time.monotonic() - began)
                return (draft, "", greeting(lines, me, draft.greet, self._signature()[0])) if draft.notes else (None, NOTHING, "")
        return None, GAVE_UP, ""

    def _wait_until_quiet(self, seconds: float) -> bool:
        """Until nobody has needed the computer for so long. False when the app closes."""
        quiet = 0.0
        while quiet < seconds:
            if self._closing.wait(0.1):
                return False
            quiet = 0.0 if self._needed() else quiet + 0.1
        return True
