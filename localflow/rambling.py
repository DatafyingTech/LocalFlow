"""Rambling speech: takes out what is certainly filler, judged by its place and the pauses around it.

"like", "you know", "I mean", "kind of" and "so yeah" are also ordinary words ("I like it", "you know the
way", "kind of blue"), so they go only where the speaker set them off or where they cannot mean anything
("was like really tired"). When in doubt they stay.
"""
from __future__ import annotations

import re

from .words import CONJUNCTIONS, PRONOUNS, plain, sentences, upper_first

_SUBJECT = r"(?:i|you|he|she|it|we|they|there|that|this|the|my|our|your|his|her|their|let's|it's|that's|there's|i'm|i've|i'll|i'd|we're|we've|we'll|" \
           r"you're|they're|he's|she's|nobody|somebody|everybody|people)"
_CERTAIN: list[tuple[re.Pattern[str], str]] = [(re.compile(p, re.IGNORECASE), r) for p, r in (
    # "You know, I think ...", "I mean, it's ...", "Like, I don't ...", also two of them, and after "and", "but", "so"
    (rf"(^|[.!?]\s+)(?:(?:you know|i mean|like|so,? yeah)(?:,\s+|\s+(?=(?:you know|like|i mean),)))+(?={_SUBJECT}\b)", r"\1"),
    (r"\b(and|but|so|because)(,?)\s+(?:you know|like|i mean),\s+(?=\w)", r"\1 "),
    # "..., you know." and "..., so yeah." at the end; "So yeah." on its own after a sentence
    (r",\s+(?:you know|so,? yeah)(?=\.(?:\s|$))", ""),
    (r"(?<=[.!?])\s+So,? yeah\.(?=\s|$)", ""),
    (r"(?<=\w),\s+(?:kind of|sort of|basically),\s+(?=\w)", " "),
    (r"\b((?:kind|sort) of),?\s+(?:that\s+)?(?:kind|sort) of\b(?!\s*[.?!])", r"\1"),
    # "was like really tired": before an intensifier it cannot compare anything
    (r"\b(was|were|is|are|am|been|be|it's|he's|she's|they're|we're|i'm|got|felt)\s+like\s+(?=(?:really|so|super|totally|very|pretty|extremely|"
     r"completely|absolutely|incredibly|way too),?\s+\w)", r"\1 "),
)]
_HANGING = {"the", "a", "an", "my", "your", "our", "their", "and", "because"}  # no sentence ends here
_SEARCHING = {"don't", "think", "guess", "mean", "forget", "forgot", "know", "can't", "wonder"}  # "the, I don't know, the blue one"


def _restarts(sentence: str) -> str:
    """"Can you open the, can you check the door?" -> "Can you check the door?" """
    m = re.match(r"([^,]{3,60}), (\S.*)$", sentence, re.DOTALL)
    if not m:
        return sentence
    old, new = [plain(w) for w in m.group(1).split()], [plain(w) for w in m.group(2).split()]
    if len(old) < 3 or len(old) > 7 or len(new) < 4 or old[-1] not in _HANGING or old[0] != new[0]:
        return sentence
    if new[0] in PRONOUNS and new[1] in _SEARCHING or CONJUNCTIONS & set(old[:-1]) or re.search(r"\d", m.group(1)):
        return sentence
    if new[1] != old[1] and new[0] not in PRONOUNS:
        return sentence
    return upper_first(m.group(2)) if sentence[0].isupper() else m.group(2)


_NEXT_CLAUSE = re.compile(
    r"(?:,)? (?=(?:and|but|so) (?:then )?(?:i|he|she|we|they|it|there) (?!(?:and|or)\b)[a-z']+)|(?:,)? (?=and then (?:a|the|my|our) \w)")
_NEEDS_MAIN = {"if", "when", "because", "while", "although", "since", "once", "after", "before", "unless", "until", "as", "whenever",
               "where", "what", "whether"}
_ENDLESS, _SIDE = 40, 10  # words


def _full_stops(sentence: str) -> str:
    """A full stop before "and then we ..." in a sentence without end. No word changes."""
    if len(sentence.split()) < _ENDLESS or plain(sentence.split()[0]) in _NEEDS_MAIN or sentence.rstrip()[-1:] == "?":
        return sentence
    out, rest = "", sentence
    while len(rest.split()) >= _SIDE * 2:
        for m in _NEXT_CLAUSE.finditer(rest):
            left, right = rest[: m.start()].split(), rest[m.end():].split()
            # inside "he said that ... and he ..." or "if ... and we ..." the second half belongs to the first
            open_clause = {plain(w) for w in left} & {"if", "when", "that", "whether", "because", "unless", "while"}
            if len(left) >= _SIDE and len(right) >= _SIDE and not open_clause:
                out += rest[: m.start()].rstrip(" ,") + ". "
                rest = upper_first(rest[m.end():])
                break
        else:
            break
    return out + rest


def tidy_rambling(text: str) -> str:
    for pattern, new in _CERTAIN:
        text = pattern.sub(new, text)
    lines = []
    for line in text.split("\n"):
        if re.match(r"\s*(?:[-*]|\d+[.)])\s", line) or not line.strip():
            lines.append(line)
            continue
        lines.append(" ".join(_full_stops(_restarts(s)) for s in sentences(line)))
    return "\n".join(lines)
