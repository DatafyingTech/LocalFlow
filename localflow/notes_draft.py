"""What a small language model is asked about a call, and what is done with its answer.

It writes the notes in its own words. What can be checked against the call is checked: numbers, names, and
steps such as "replaced" that nobody spoke of. A line that fails is not dropped or changed, but shown apart
for somebody to look at. Whether the call deserves notes is for the user to say: small models cannot tell.
"""
from __future__ import annotations

import re
from typing import Callable, NamedTuple

SYSTEM = """You read the automatic transcript of a phone call between an IT technician and a caller. The transcript has speech recognition mistakes. Write the technician's work notes for the ticket.

Format:
- First line: who called and what the problem was.
- Then one line for each important step that was really carried out during the call, in order. Say so when the caller did it.
- Then the cause, if it was found.
- Then how it ended: what works now, what still does not work.
- Last, what is still to be done and by whom, only if something was promised.

Rules:
- Every line starts with "- ". At most 9 lines, one short past-tense sentence each. No headings.
- Use only what is in the transcript. A thing that was only suggested, refused or planned was not done.
- When the technician says "I'm clearing it" or "I've restarted it", the technician did it. When the technician asks the caller to do something and the caller does it, the caller did it: write "Caller ...". Whatever needs hands in the room, such as a cable, a button or a lid, the caller did.
- What the technician promised for later ("I'll send you", "tomorrow", "tonight") is not done yet: write "Will ...". If nothing was promised, write no such line. Never add a promise.
- Leave out greetings, thanks, small talk, passwords, codes and side topics.

After the notes write one line: STATUS: solved, partly, open or handed over."""
EMAIL = """Now write the text of a short, friendly e-mail from the technician to the caller, two to four sentences: what the problem was, what solved it, that it works now, and what to do if it comes back. Speak to the caller as "you" and of yourself as "I", and do not say that you did what the caller did. Use only what is in the notes and the transcript. No greeting, no signature, no passwords or codes, nothing about other people."""

NOTES_TOKENS, EMAIL_TOKENS = 420, 200
MOST_LINES = 12
WORDS = 4500  # of a call that are read at once; the rest of a longer one is read apart

# Steps that a ticket must not claim when nobody spoke of them, and the words that count as speaking of them.
_CLAIMS = {
    r"replaced|swapped": r"replac|swap|exchang|put (?:in )?(?:a|the) new",
    r"(?:re)?installed": r"install", r"updated|upgraded": r"updat|upgrad|patch|newer version",
    r"reset": r"reset|new password|temporary|start\w* over|chang\w+|set(?:ting)? it",
    r"restarted|rebooted": r"restart|reboot|start\w* (?:it |the \w+ )?again|start\w* that|turn\w* (?:it |the \w+ )?off|off and on|re-?open|clos\w+",
    r"ordered": r"order", r"escalated": r"escalat|hand\w*|pass\w*|team|sen[dt]\w*|assign|transfer",
    r"reimaged|reformatted": r"imag|format|wip", r"restored": r"restor|back|recover|brought",
    r"created": r"creat|mak(?:e|ing)|made|open|set\w* up|new|add", r"deleted|removed": r"delet|remov|empt|clear|take|took|bin|gone|clean|get rid|uninstall",
}
_DOES = r"(?:^|\b(?:i|we|you|caller|technician|and|then|also|was|were|has|have|had|been|successfully) )"  # "sees the updated files" claims nothing
_CLAIMS = [(re.compile(rf"{_DOES}(?:{claim})\b", re.I), re.compile(rf"\b(?:{said})", re.I)) for claim, said in _CLAIMS.items()]
_LATER = re.compile(r"\b(?:will|would|to be|should|needs?|promised|plans?|if|not|without|refused|declined|until|pending|await\w*|recommend\w*|advis\w*|suggest\w*)\b", re.I)

_UNITS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "oh": 0, "o": 0, "noon": 12, "midnight": 12}
_ROUND = {str(n) for n in _TENS.values()}


class Draft(NamedTuple):
    notes: list[str]  # to be copied into the ticket
    greet: str  # the name in the first note, "" without one
    email: str  # "" when none is due
    unsure: list[str]  # does not fit what was said: to be checked by hand


# ---------------------------------------------------------------- what was said
def _numbers(text: str) -> set[str]:
    """Every number in a text, as digits. Spoken ones in every way they can be meant: "five five one eight" is also
    5518, "thirteen forty two" 13, 42 and 1342, "two hundred and twelve" 212."""
    out = {n.lstrip("0") or "0" for n in re.findall(r"\d+", text)}
    run: list[str] = []
    for word in [*re.findall(r"[a-z]+|\d+", text.lower()), "."]:
        n = int(word) if word.isdigit() and len(word) < 6 else _UNITS.get(word, _TENS.get(word, _ORDINALS.get(word)))
        if n is not None:
            if run and run[-1] in _ROUND and 0 < n < 10:  # forty two
                out.add(run[-1])
                run[-1] = str(int(run[-1]) + n)
            else:
                run.append(str(n))
        elif word in ("hundred", "thousand") and run:
            run[-1] = str(int(run[-1]) * (100 if word == "hundred" else 1000))
        elif word != "and":
            for i in range(len(run)):
                out |= {"".join(run[i:j]).lstrip("0") or "0" for j in range(i + 1, min(len(run), i + 10) + 1)}
                if run[i].endswith("00") and i + 1 < len(run):
                    out.add(str(int(run[i]) + int(run[i + 1])))
            run = []
    return out


def _word_set(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d_]+", text.lower().replace("\u2019", "'").replace("'s", "")))


class _Call:
    def __init__(self, lines: list[tuple[str, str]]):
        self.text = "\n".join(text for _, text in lines)
        self.numbers, self.words = _numbers(self.text), _word_set(self.text)

    def doubtful(self, note: str) -> bool:
        """It has a number or a name that is not in the call, or claims a step that nobody spoke of."""
        if any((n.lstrip("0") or "0") not in self.numbers for n in re.findall(r"\d+", note)):
            return True
        for sentence in re.split(r"(?<=[.!?])\s+", note):
            names = re.findall(r"(?<![\w'\u2019])[A-Z][\w\u00c0-\u024f]*[a-z\u00df-\u024f]\w*", sentence[1:])
            if any(not _word_set(name) <= self.words and name not in _KNOWN for name in names):
                return True
        return any(claim.search(note) and not _LATER.search(note) and not said.search(self.text) for claim, said in _CLAIMS)


_KNOWN = {"Caller", "Technician", "The", "Windows", "Microsoft", "Outlook", "Teams", "Internet", "Wi", "Fi", "WiFi", "Status", "Office",
          "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}


# ---------------------------------------------------------------- the answer
_NOTHING = re.compile(r"^(?:the )?(?:call ended|ended the call|no (?:further|other|more) (?:action|step|work|follow)|no promises?|nothing (?:else|more|further)|"
                      r"(?:the )?caller (?:thanked|said (?:goodbye|bye)|ended the call))\b", re.I)


def enough(answer: str) -> bool:
    """It is through, or has begun to repeat itself: stop it."""
    rows = [r.strip() for r in answer.split("\n")[:-1] if r.strip()]
    return any(re.match(r"\W*status\b", r, re.I) for r in rows) or len(rows) > MOST_LINES or len(rows) != len(set(rows))


def _tidy(row: str) -> str:
    """ "The technician unlocked ..." becomes "Unlocked ...": whose notes they are is known."""
    row = re.sub(r"\*\*|__|`", "", row).strip(" \t-*\u2022\u2013\u2014")
    row = re.sub(r"^(?:the )?technician (?:then |also )?(?=(?:\w+ed|found|sent|set|gave|took|put|made|told|ran|left|got)\b)", "", row, flags=re.I)
    return row[:1].upper() + row[1:]


def parse(answer: str) -> tuple[list[str], str]:
    """The notes, and the status in one word: solved, partly, open, handed, or "" when there is none."""
    notes, status = [], ""
    for row in answer.splitlines():
        if m := re.match(r"\W*status\W+(\w+)", row, re.I):
            status = m[1].lower()
            break
        row = _tidy(row)
        if len(row.split()) > 1 and not row.endswith(":") and row not in notes and not _NOTHING.search(row):
            notes.append(row)
    return notes[:MOST_LINES], status


def _letter(answer: str) -> str:
    """The text of the e-mail, without the subject, greeting and signature that the model may add anyway."""
    text = " ".join(re.sub(r"(?im)^\W*subject\b.*$", "", answer).split()).strip('" ')
    text = re.sub(r"^(?:hi|hello|dear)\b[^.!?,]*[,!.] ?", "", text, flags=re.I)
    text = re.split(r"(?<=[.!?]) (?:(?:best|kind|warm)(?: \w+)?|regards|thank you|thanks|sincerely|cheers),", text, flags=re.I)[0].strip()
    return text[:1].upper() + text[1:]


def _name(first: str, call: _Call) -> str:
    """Whom the first note is about, if that name was said."""
    m = re.match(r"(?:(?:the )?caller,? (?:was |is )?)?((?:[A-Z][\w\u00c0-\u024f'-]+ ?){1,3})", first)
    words = [w for w in (m[1].split() if m else []) if w not in ("Caller", "The") and w.lower() in call.words]
    return " ".join(words)


def _pieces(lines: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    out: list[list[tuple[str, str]]] = [[]]
    count = 0
    for line in lines:
        if count > WORDS:
            out.append([])
            count = 0
        out[-1].append(line)
        count += len(line[1].split())
    return out


def draft(lines: list[tuple[str, str]], me: str, ask: Callable[[list[dict], int], str]) -> Draft:
    """`lines` are (label, text), `me` is the technician's label. `ask(messages, most tokens)` asks the model."""
    call = _Call(lines)
    notes: list[str] = []
    for part in _pieces(lines):
        said = "\n".join(f"{'Technician' if side == me else 'Caller'}: {' '.join(text.split())}" for side, text in part)
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Transcript:\n{said}\n\nWrite the work notes now."}]
        answer = ask(messages, NOTES_TOKENS)
        more, status = parse(answer)
        notes += [n for n in more if n not in notes]
    if not notes:
        raise ValueError("the model wrote no notes")
    sure = [n for n in notes if not call.doubtful(n)]
    unsure = [n for n in notes if n not in sure]
    email = ""
    if status == "solved" and sure and not unsure:
        email = _letter(ask([*messages, {"role": "assistant", "content": answer.strip()}, {"role": "user", "content": EMAIL}], EMAIL_TOKENS))
        if call.doubtful(email) or not re.search(r"[.!?]$", email):
            email = ""
    return Draft(sure, _name(notes[0], call), email, unsure)
