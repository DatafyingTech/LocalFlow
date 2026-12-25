"""File names for call transcripts that say what is inside: "1.35 PM - Pat Lee - Printer offline - 2026-12-23".

The time and the date are always there. The caller's name comes from how people introduce and greet
each other, which needs no AI. The local language model, when there is one, finds names that are said
in other ways and adds a few words about the call. It runs after the call, and gives way at once when
somebody dictates or another call starts.
"""
from __future__ import annotations

import http.client
import json
import logging
import re
import socket
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

log = logging.getLogger("localflow.callname")

WHO_MAX, ABOUT_MAX = 40, 60  # characters
READ_WORDS, LAST_WORDS = 1100, 250  # what the model sees of a long call: its beginning and its end
MIN_WORDS = 12  # a shorter call has no subject worth a guess
TRIES = 3
OPEN_AFTER_S = 8.0  # the longest that somebody waits for a transcript to open because of its name

# "1.35 PM - Pat Lee - Printer offline - 2026-12-23.txt", and the names used before and while saving
NAMED = re.compile(r"\d{1,2}\.\d\d [AP]M - .*\d{4}-\d\d-\d\d( \(\d+\))?|\d{4}-\d\d-\d\d \d\d-\d\d call( \(\d+\))?")
_LINE = re.compile(r"^\[(?P<at>\d\d:\d\d:\d\d)\] (?P<side>[^:]+): (?P<text>.+)$")

_NAME = r"(?P<name>(?:(?:Mr|Mrs|Ms|Dr)\.? |Doctor )?[A-Z][\w'’-]+(?: (?:[A-Z]\.? )?[A-Z][\w'’-]+)?)"
_HELLO = r"(?:[Hh]i|[Hh]ey|[Hh]ello|[Yy]o|[Gg]ood (?:morning|afternoon|evening))"
_INTRODUCED = [re.compile(p) for p in (
    rf"\b(?:[Mm]y name is|[Mm]y name's|[Tt]his is|[Yy]ou're speaking with|[Yy]ou're speaking to) {_NAME}",
    rf"\b(?:I'm|I am|[Ii]t's|[Ii]t is) {_NAME}(?= (?:from|with|at|over at|calling|here)\b)",
    rf"\b{_HELLO},? (?:[A-Z]\w+,? )?(?:it's|it is) {_NAME}",
    rf"\b{_NAME}(?= (?:here|speaking|calling)\b)",
)]
_GREETED = [re.compile(p) for p in (
    rf"\b(?:{_HELLO}|[Tt]hanks|[Tt]hank you|[Ss]orry about that),? {_NAME}\b(?! (?:here|speaking|calling)\b)",
)]
# capitalised words that stand where a name would, but are none
_NO_NAME = set("""
    a all alright am anyone anybody are everybody everyone from good great guys hello here hey hi how i i'm it it's just
    ladies let let's ma'am madam maybe mister monday tuesday wednesday thursday friday saturday sunday my no not okay ok
    our right sir so sorry sure team thank thanks that that's the then there these they this tomorrow today we well what
    what's when where who why yeah yes you your calling speaking again january february march april may june july august
    september october november december microsoft google windows amazon apple support service sales billing customer
    office perfect awesome very much unfortunately actually gonna going doing""".split())


# ---------------------------------------------------------------- the text of a call
def read(transcript: str) -> list[tuple[str, str]]:
    """(side, text) for every spoken line of a transcript."""
    return [(m["side"], m["text"]) for m in map(_LINE.match, transcript.splitlines()) if m]


def times(transcript: str) -> list[str]:
    """When each of the lines that `read` returns was said."""
    return [m["at"] for m in map(_LINE.match, transcript.splitlines()) if m]


def _first_names(pattern: re.Pattern[str], text: str) -> list[str]:
    out = []
    for m in pattern.finditer(text):
        words = m["name"].split()
        while words and words[-1].lower().strip(".'’") in _NO_NAME:
            words.pop()
        if words and words[0].lower().strip(".'’") not in _NO_NAME:
            out.append(" ".join(words))
    return out


def owner(lines: list[tuple[str, str]], me: str) -> set[str]:
    """First names of the owner of the phone: said by them, or used by the other side to greet them."""
    return {n.split()[0].lower() for patterns, mine in ((_INTRODUCED, True), (_GREETED, False))
            for p in patterns for side, t in lines if (side == me) == mine for n in _first_names(p, t)}


def who_by_rules(lines: list[tuple[str, str]], me: str) -> str:
    """The other person's name, from an introduction on their side or a greeting on mine. "" if unsure."""
    mine = [t for side, t in lines if side == me]
    theirs = [t for side, t in lines if side != me]
    myself = owner(lines, me)
    for texts, patterns in ((theirs, _INTRODUCED), (mine, _GREETED)):
        found = Counter(n for p in patterns for t in texts for n in _first_names(p, t) if n.split()[0].lower() not in myself)
        if found:
            best = found.most_common(1)[0][0]
            # "Pat" and "Pat Lee" are one person: use the longer name
            return max((n for n in found if n.split()[0] == best.split()[0]), key=len)
    return ""


# ---------------------------------------------------------------- the model
PROMPT = """You name the files of phone call transcripts. "{me}" is the owner of the phone. "{caller}" is everybody else on the call.

Answer in JSON:
- "caller": the name of the person the owner talks to, exactly as it is said in the call. People say their own name ("this is Ann"), and the owner greets them by name. A name that {caller} uses for the owner is NOT the caller. Use "" when the name is never said. Never guess.
- "company": the company or place the caller belongs to, if it is said, else "".
- "about": what the call is about, in 2 to 5 plain words, like a subject line. No names, no "call about".

Examples of "about": "Printer offline at reception", "Reschedule Friday delivery", "New laptop quote", "Refund for damaged chair"."""

SCHEMA = {"type": "object", "required": ["caller", "company", "about"],
          "properties": {k: {"type": "string"} for k in ("caller", "company", "about")}}


class Interrupted(Exception):
    """Somebody needs the computer now."""


def post(address: str, body: dict[str, Any], busy: Callable[[], bool], timeout: float,
         headers: dict[str, str] | None = None, read: Callable[[Any], Any] = json.load) -> Any:
    """Send a question to a model on this computer and wait for the answer, but not once `busy`: the connection
    is closed then, and the model stops at once. `read` makes the result from the open reply, and may stop
    early. Raises Interrupted, OSError or ValueError."""
    url = urlsplit(address)
    kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    link = kind(url.hostname, url.port, timeout=timeout)
    done, got = threading.Event(), []

    def work() -> None:
        try:
            link.request("POST", url.path, json.dumps(body), {"Content-Type": "application/json", **(headers or {})})
            reply = link.getresponse()
            got.append(read(reply) if reply.status == 200 else ValueError(f"HTTP {reply.status}"))
        except (OSError, ValueError) as e:
            got.append(e)
        except Exception as e:
            got.append(ValueError(type(e).__name__))
        finally:
            link.close()
            done.set()

    # on a thread of its own: Windows does not wake one that waits for an answer when the connection is closed
    threading.Thread(target=work, name="ask-model", daemon=True).start()
    while not done.wait(0.05):
        if busy():
            try:
                link.sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):
                pass
            raise Interrupted
    if isinstance(got[0], Exception):
        raise got[0]
    return got[0]


def ask(client: Any, keep_alive: Any, lines: list[tuple[str, str]], me: str, caller: str, busy: Callable[[], bool],
        timeout: float = 180.0) -> dict[str, str]:
    """What the model makes of the call. Raises Interrupted, OSError or ValueError."""
    words = "\n".join(f"{side}: {text}" for side, text in lines).split(" ")
    if len(words) > READ_WORDS + LAST_WORDS:
        words = [*words[:READ_WORDS], "\n(...)\n", *words[-LAST_WORDS:]]
    body = {
        "model": client.model, "stream": False, "format": SCHEMA, "keep_alive": keep_alive,
        "messages": [{"role": "system", "content": PROMPT.format(me=me, caller=caller)},
                     {"role": "user", "content": "The transcript:\n\n" + " ".join(words)}],
        # the same context size as for dictation: another one would make Ollama load the model again
        "options": {"temperature": 0, "num_predict": 90, "num_ctx": client.num_ctx},
    }
    try:
        answer = json.loads(post(client.host.rstrip("/") + "/api/chat", body, busy, timeout)["message"]["content"])
        return {k: str(answer.get(k) or "").strip() for k in SCHEMA["properties"]}
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(type(e).__name__) from e


def said(name: str, lines: list[tuple[str, str]]) -> bool:
    """Every word of the name was spoken, so the model did not make it up."""
    spoken = set(re.findall(r"[\w'’-]+", " ".join(t for _, t in lines).lower()))
    words = re.findall(r"[\w'’-]+", name.lower())
    return bool(words) and all(w in spoken or w + "'s" in spoken for w in words)


def who_and_about(lines: list[tuple[str, str]], me: str, caller: str, answer: dict[str, str] | None) -> tuple[str, str]:
    """The checked name and subject, from the rules and from the model's answer if there is one."""
    who, about = who_by_rules(lines, me), ""
    if answer:
        by_model = re.split(r" (?:from|at|with|of) |,", answer["caller"])[0].strip()
        first = by_model.lower().split(" ")[0]
        usable = (by_model.lower() not in (me.lower(), caller.lower(), "unknown", "none", "n/a", "caller", "me")
                  and first not in _NO_NAME | owner(lines, me) and said(by_model, lines))
        # an introduction that the rules heard is certain; the model may only complete it
        if usable and (not who or who.split()[0].lower() == by_model.split()[0].lower()):
            who = max(who, by_model, key=len)
        if not who and answer["company"] and said(answer["company"], lines):
            who = answer["company"]
        if len(" ".join(t for _, t in lines).split()) >= MIN_WORDS:
            about = answer["about"]
    return who, about


# ---------------------------------------------------------------- the file
def _tidy(text: str, limit: int) -> str:
    """Usable inside a Windows file name, and cut between two words."""
    text = re.sub(r"\s+[-–—]+\s+", ", ", text)  # " - " stands between the parts of the name
    text = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text).split()).strip(" .-,")
    if len(text) > limit:
        text = text[: limit + 1].rsplit(" ", 1)[0].strip(" .-,")
    return text[:1].upper() + text[1:]


def stem(started: datetime, who: str = "", about: str = "") -> str:
    clock = f"{started.hour % 12 or 12}.{started:%M} {'AM' if started.hour < 12 else 'PM'}"
    return " - ".join(p for p in (clock, _tidy(who, WHO_MAX), _tidy(about, ABOUT_MAX), f"{started:%Y-%m-%d}") if p)


def rename(path: Path, wanted: str) -> Path:
    """Give the file its new name, with a number behind it if that is taken. The old path if Windows refuses."""
    for number in range(1, 100):
        new = path.with_name(f"{wanted}.txt" if number == 1 else f"{wanted} ({number}).txt")
        if new == path:
            return path
        try:
            if not new.exists():
                return path.rename(new)
        except FileExistsError:
            continue
        except OSError as e:
            log.info("the transcript keeps its name (%s)", type(e).__name__)
            return path
    return path


def started_at(transcript: str) -> datetime | None:
    """When the call began, from the second line of its transcript."""
    m = re.search(r"^(\d{4}-\d\d-\d\d), (\d\d:\d\d) to ", transcript, re.MULTILINE)
    return datetime.fromisoformat(f"{m[1]} {m[2]}") if m else None


class Namer:
    """Names transcripts, one after the other, on its own thread."""

    def __init__(self, me: str, caller: str, *, model: Callable[[], "tuple[Any, Any] | None"], busy: Callable[[], bool],
                 renamed: Callable[[Path, Path], None], quiet_s: float = 2.0):
        self._me, self._caller = me, caller
        self._model = model  # (the client to ask now, how long Ollama keeps the model afterwards), or None
        self._busy, self._renamed, self._quiet_s = busy, renamed, quiet_s
        self._one = threading.Lock()

    def name(self, path: Path, done: Callable[[Path], None] | None = None, soon: bool = True) -> threading.Thread:
        """`done` gets the file under its final name. `soon`: somebody waits for it to open, and an open
        file must not change its name, so the model has only a moment."""
        thread = threading.Thread(target=self._run, args=(path, done, soon), name="call-name", daemon=True)
        thread.start()
        return thread

    def _run(self, path: Path, done: Callable[[Path], None] | None, soon: bool) -> None:
        path = self._work(path, time.monotonic() + OPEN_AFTER_S if done and soon else None)
        if done:
            done(path)

    def _work(self, path: Path, until: float | None) -> Path:
        try:
            with self._one:
                text = path.read_text(encoding="utf-8")
                started, lines = started_at(text), read(text)
                if started is None:
                    return path
                path = self._rename(path, stem(started, *who_and_about(lines, self._me, self._caller, None)))
                answer = self._ask(lines, until) if lines else None
                if answer:
                    path = self._rename(path, stem(started, *who_and_about(lines, self._me, self._caller, answer)))
        except Exception as e:  # the transcript is saved; only its name is missing. The message could hold call text
            log.warning("the call transcript could not be named: %s", type(e).__name__)
        return path

    def add_subject(self, path: Path, about: str) -> Path:
        """The new name of a transcript that was named without a subject."""
        text = path.read_text(encoding="utf-8")
        started, who = started_at(text), who_by_rules(read(text), self._me)
        return self._rename(path, stem(started, who, about)) if started and path.stem == stem(started, who) else path

    def _rename(self, path: Path, wanted: str) -> Path:
        new = rename(path, wanted)
        if new != path:
            self._renamed(path, new)
        return new

    def _ask(self, lines: list[tuple[str, str]], until: float | None) -> dict[str, str] | None:
        for _ in range(TRIES):
            quiet = 0.0
            while quiet < self._quiet_s:
                if until is not None and time.monotonic() >= until:
                    return None
                time.sleep(0.1)
                quiet = 0.0 if self._busy() else quiet + 0.1
            model = self._model()
            if model is None or until is not None and not model[1]:  # no model, or one that takes too long
                return None
            began = time.perf_counter()
            try:
                limit = {} if until is None else {"timeout": max(0.5, until - time.monotonic())}
                answer = ask(*model, lines, self._me, self._caller, self._busy, **limit)
                log.info("call transcript named in %.1f s", time.perf_counter() - began)
                return answer
            except Interrupted:
                log.info("naming the call transcript waits: the computer is needed")
            except (OSError, ValueError) as e:
                log.info("no name from the model (%s)", type(e).__name__)
                return None
        return None
