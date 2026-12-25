"""Spoken self-corrections, resolved by rules: "on Tuesday, no, Wednesday" -> "on Wednesday".

Only the words that the correction replaces are cut, and only when it is clear which ones they are:
the new words are of the same kind as the old ones (two weekdays, two numbers, two names), or they
start again with a word that was said just before ("to Mark, no wait, to Sarah"). "Scratch that" is
an order to delete, so without such a match it removes the sentence before it. Anything else stays
as it was said: a correction left in the text is harmless, a deleted sentence is not.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .goods import GOODS
from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, FUNCTION_WORDS, KINDS, MODALS, MONTHS, NEGATIONS, PREPOSITIONS,
                    ORDERS, PAST, PRONOUNS, TITLES, VERBS, WEEKDAYS, WORD, is_number, plain, sentence_ends, upper_first)

ERASE, STRONG, WEAK = 3, 2, 1  # an order to delete, a clear correction, an everyday word that may be one

_ERASE = {"scratch that", "strike that", "let me rephrase", "let me rephrase that", "delete that"}
_CONFIGURED = {
    "no no wait": STRONG, "no wait": STRONG, "wait no": STRONG, "no no": STRONG, "oops": STRONG,
    "i meant to say": STRONG, "i mean to say": STRONG, "i meant": STRONG, "correction": STRONG,
    "i mean": WEAK, "actually": WEAK,
}
_BUILT_IN = {
    "no": WEAK, "sorry": WEAK, "wait": WEAK, "hold on": WEAK, "hang on": WEAK, "or rather": STRONG, "or actually": STRONG, "or no": STRONG, "well no": STRONG, "rather": WEAK, "make that": STRONG,
    "make it": WEAK, "no make that": STRONG, "no make it": STRONG, "i'm sorry": WEAK, "excuse me": WEAK, "oh": WEAK,
}
# everyday words that correct something only when the speaker pauses after them: "Monday, no, Tuesday" does, "no Monday
# meetings, no Tuesday meetings" and "cold on Monday, rather warm on Tuesday" do not
_NEED_PAUSE = {"no", "sorry", "i'm sorry", "rather", "wait", "oh", "hold on", "hang on", "excuse me", "correction", "let me rephrase",
               "let me rephrase that"}
_GAP = r"[\s,.!;:\u2013\u2014-]*"
# "scratch that itch", "scratch that off the list", "you can scratch that"
_ERASE_NOT_BEFORE = {"off", "itch", "idea", "one", "part", "from", "surface", "plan", "for", "line", "word", "item"}
_ERASE_NOT_AFTER = MODALS | {"to", "i", "we", "you", "they", "please", "and", "or", "just", "i'll", "we'll", "let's", "i'd",
                             "would", "should", "can", "said", "say", "says", "not"}
_REACTIONS = {"bye", "goodbye", "hello", "hi", "hey", "okay", "really", "seriously", "wow", "honestly", "thanks", "sorry", "sure", "maybe", "right", "way", "problem",
              "worries", "idea", "doubt", "need", "longer", "matter", "later", "never", "always", "everything", "nothing"}


_PAIRS = {"to", "by", "and", "or", "of", "out", "x"}
_HEDGES = {"more", "like", "about", "maybe", "probably", "around", "almost", "closer", "to"}


@dataclass
class _Cue:
    start: int
    end: int
    strength: int
    phrases: tuple[str, ...]


def _phrase(p: str) -> str:
    gap = r"[\s,]+" if {"no", "wait"} & set(p.split()) else r"\s+"  # "no, wait", but not "from scratch, that is ..."
    return gap.join(re.escape(w) for w in p.split())


def _strengths(strong: Iterable[str], weak: Iterable[str]) -> dict[str, int]:
    out = dict(_BUILT_IN)
    for p in strong:
        key = " ".join(str(p).lower().split())
        if key:
            out[key] = ERASE if key in _ERASE else _CONFIGURED.get(key, ERASE)  # a phrase of the user's own: delete
            if key == "let me rephrase":
                out["let me rephrase that"] = ERASE
    for p in weak:
        key = " ".join(str(p).lower().split())
        if key:
            out[key] = WEAK
    return out


def _pattern(strengths: dict[str, int]) -> re.Pattern[str]:
    alt = "|".join(_phrase(p) for p in sorted(strengths, key=lambda p: (-len(p.split()), -len(p))))
    return re.compile(rf"(?<![\w'’-])(?:{alt})(?![\w'’-])", re.IGNORECASE)


def _next_cue(text: str, pos: int, pat: re.Pattern[str], strengths: dict[str, int]) -> _Cue | None:
    """The next cue, with directly following ones joined to it ("no, no, wait. I meant to say")."""
    m = pat.search(text, pos)
    if not m:
        return None
    end, phrases = m.end(), [" ".join(re.split(r"[\s,]+", m.group(0).lower()))]
    while True:
        m2 = pat.match(text, re.compile(_GAP).match(text, end).end())
        if not m2 or (m2.group(0).lower() == "no" and not re.match(r"[\s,.]*[$€£]?\w", text[m2.end():])):
            break  # "the answer is yes, I mean no": here "no" is the new word
        end = m2.end()
        phrases.append(" ".join(re.split(r"[\s,]+", m2.group(0).lower())))
    strength = max(strengths.get(p, WEAK) for p in phrases)
    if strength == WEAK and phrases.count("no") >= 2:
        strength = STRONG
    return _Cue(m.start(), end, strength, tuple(phrases))


class _Tok:
    __slots__ = ("start", "end", "raw", "low")

    def __init__(self, m: re.Match[str], base: int):
        self.start, self.end, self.raw = base + m.start(), base + m.end(), m.group(0)
        self.low = plain(self.raw)


def _tokens(text: str, start: int, end: int) -> list[_Tok]:
    return [_Tok(m, start) for m in WORD.finditer(text[start:end])]


def _kind(t: _Tok) -> str:
    if is_number(t.raw):
        return "number"
    if re.fullmatch(r"\d+(?:st|nd|rd|th)|(?:eleven|twelf|(?:thir|four|fif|six|seven|eigh|nine)teen|twentie|thirtie)th", t.low):
        return "ordinal"
    if re.fullmatch(r"[A-Z]{1,3}-?\d+[A-Z]?", t.raw):
        return "code"  # "gate B12, make that B14"
    if re.fullmatch(r"[B-HJ-Z]", t.raw):
        return "letter"  # "hall B, no, hall C"
    for kind, words in KINDS.items():
        if t.low in words and not (kind == "month" and t.low in ("may", "march") and not t.raw[0].isupper()):
            return "number" if kind == "clock" else kind
    return ""


def _is_name(t: _Tok) -> bool:
    return (t.raw[0].isupper() and not t.raw.isupper() and t.low not in FUNCTION_WORDS and t.low not in WEEKDAYS
            and t.low not in MONTHS)


def _same_word(a: _Tok, b: _Tok) -> bool:
    """The same word, in the singular or the plural."""
    x, y = sorted((a.low, b.low), key=len)
    return x == y or (len(x) > 2 and y in (x + "s", x + "es", x[:-1] + "ies"))


def _is_thing(t: _Tok) -> bool:
    """A plain word that can be counted: "five chairs, no, six stools"."""
    return t.raw.islower() and t.low.isalpha() and t.low not in FUNCTION_WORDS | VERBS | _REACTIONS and not _kind(t) \
        and t.low not in ("instead", "altogether", "total", "each", "extra", "maximum", "tops")


def _name_run(toks: list[_Tok], i: int, text: str, step: int) -> int:
    """How many words next to toks[i] (itself included) belong to the same name, going by `step`."""
    n = 1
    while 0 <= i + step * n < len(toks):
        a, b = toks[i + step * (n - 1)], toks[i + step * n]
        between = text[min(a.end, b.end): max(a.start, b.start)]
        titled = b.low in TITLES or a.low in TITLES
        if not (_is_name(b) and (not between.strip() or (titled and between.strip() == "."))):
            break
        n += 1
    return n


def _sentence_start(text: str, pos: int, back: int = 0) -> int:
    """Start of the sentence that ends at or runs up to `pos` (`back` = that many sentences earlier)."""
    head = text[:pos].rstrip(" ,;:-\u2013\u2014")
    starts = [0] + [e for e in sentence_ends(head) if e < len(head)]
    nl = head.rfind("\n") + 1
    start = starts[max(0, len(starts) - 1 - back)]
    start = max(start, nl) if back == 0 else max(start, head.rfind("\n\n") + 1)
    while start < len(text) and text[start].isspace():
        start += 1
    return start


def _chunk(b: list[_Tok], text: str) -> list[_Tok]:
    """The words after the cue up to the first comma, stop or "and"."""
    out: list[_Tok] = []
    for i, t in enumerate(b):
        if i and (re.search(r"[,.;:!?\n]", text[b[i - 1].end: t.start]) or t.low in ("and", "but", "or", "so", "because")):
            break
        out.append(t)
    return out


def _joined(text: str, cut: int, new: int, new_end: int, kept: str, *, in_list: bool, set_off: bool) -> str:
    """text[:cut] + the new words + `kept` + the rest, with the comma that closed the correction removed."""
    head, fresh, rest = text[:cut], text[new:new_end], text[new_end:]
    if set_off and not in_list and re.match(r",\s+(?!(?:and|but|or|so|which|who|because|then|please|thanks|too|i|we|you|he|she|it|they|i'm|it's|we're|there's)\b)\w", rest, re.IGNORECASE):
        rest = rest[1:]
    begins = not head.strip() or head.rstrip()[-1] in ".!?\n"
    if begins:
        fresh = upper_first(fresh)
    out = head + fresh
    if kept:
        out += " " + kept.strip(" ,")
    if out.endswith(".") and rest.startswith("."):
        rest = rest[1:]  # "10 a.m., sorry, 11." -> "11 a.m."
    return out + rest


def _resolve(text: str, cue: _Cue) -> str | None:
    """The text with this correction carried out, or None when it is not clear what it replaces."""
    after = re.compile(_GAP).match(text, cue.end).end()
    before = text[: cue.start].rstrip()
    mark = before[-1] if before and before[-1] in ",.;:!?-\u2013\u2014" else ""
    follow = text[cue.end: after]
    set_off = bool(mark) and mark not in "?!"
    a_start = _sentence_start(text, cue.start)
    if mark == "?" and cue.strength < ERASE:
        old, new = _tokens(text, a_start, cue.start)[-1:], _tokens(text, after, len(text))
        if (old and new and _kind(old[0]) and _kind(old[0]) == _kind(new[0]) and {"wait", "sorry", "i mean"} & {p for q in cue.phrases for p in (q, q.split()[-1])}
                and re.match(r"\s*(?:[.?]|$)", text[new[0].end:])):
            return text[: old[0].start] + new[0].raw + "?" + re.sub(r"^\s*[.?]", "", text[new[0].end:])  # "On Monday? Wait, Tuesday."
        return None  # a question and its answer
    a = _tokens(text, a_start, cue.start)
    ends = [e for e in sentence_ends(text) if e > after]
    b_end = ends[0] if ends else len(text)
    b = _tokens(text, after, b_end) if after < len(text) else []
    last_prev = a[-1].low if a and not mark else ""
    first_next = b[0].low if b else ""
    ordered = cue.strength == ERASE
    if ordered and "let me rephrase" not in cue.phrases:
        if last_prev in _ERASE_NOT_AFTER:
            return None
        if not follow.strip() and b and (first_next in _ERASE_NOT_BEFORE or not (
                first_next in FUNCTION_WORDS | VERBS or _kind(b[0]) or _is_name(b[0]))):
            return None  # "scratch that ticket"
    if not a and cue.start > 0 and not ordered:
        return None
    if a and b and mark in (".", ",") and cue.phrases != ("no",) and a[0].low == b[0].low:
        same = next((k for k in range(min(len(a), len(b))) if a[k].low != b[k].low), 0)
        if mark == "." and len(cue.phrases) > 1 and (same > 2 or same > 1 and a[0].low in ORDERS) and len(a) <= 12:
            return text[:a_start] + upper_first(text[b[0].start:])  # "The deadline is Friday. No, sorry, the deadline is Monday."
    if (a and b and len(a) > 2 and len(b) > 2 and cue.strength >= STRONG and set_off and a[0].low in ORDERS and b[0].low in ORDERS
            and [t.low for t in a[1:]] == [t.low for t in b[1: len(a)]]):
        return text[:a_start] + upper_first(text[b[0].start:])  # "Email the client, wait no, call the client"
    if a and b and a[-1].low in ("the", "a", "an", "my", "your", "our", "their") and len(b) > 1 and mark in ("", ",") and follow.strip():
        # "close the, sorry, open the back window", "in the, no, on the shelf": what was broken off goes
        if len(a) > 1 and any(a[-2].low in kind and b[0].low in kind for kind in (ORDERS, PREPOSITIONS)):
            return text[: a[-2].start] + text[b[0].start:]
        if b[0].low in DETERMINERS and len(a) > 1 and not any(t.low in AUXILIARIES | MODALS for t in _chunk(b, text)):
            return text[: a[-1].start] + text[b[0].start:]
    if "actually" in cue.phrases and mark == "." and len(b) > 3 and a and a[0].low == b[0].low and a[0].low in ORDERS and b[1].low in ("it", "them") \
            and b[2].low in _PLACE | {"to"} and len(a) <= 10:
        k = next((k for k in range(2, len(a)) if a[k].low == b[2].low or a[k].low in _PLACE), None)
        if k is not None:  # "Put the ladder in the shed. Actually, put it in the garage."
            return text[: a[k - 1].end] + text[b[1].end:]
    if cue.phrases == ("no",) and any(t.low == "not" or t.low.endswith("n't") for t in a):
        return None  # "He is not in the kitchen, no, in the garden"
    if cue.phrases == ("no",) and re.match(r"\.\s*\d", text[cue.end:]):
        return None  # "volume 3, no. 2"
    if cue.phrases[-1] in _NEED_PAUSE and all(p in _NEED_PAUSE for p in cue.phrases) and not follow.strip() and b:
        return None  # "no Tuesday meetings", "wait 10 seconds", "let me rephrase the question"
    if cue.phrases[-1] == "or no" and not follow.strip():
        return None  # "A file is found, or no file is found"
    if cue.phrases == ("correction",) and not (set_off and follow.strip()):
        return None
    in_list = text[a_start: cue.start].count(",") >= 2 or ":" in text[a_start: cue.start] and text[after: b_end].count(",") > 0
    fresh_sentence = mark in (".", "!") or bool(re.search(r"[.!]", text[cue.start: after]))

    def join(cut: int, new_end: int, kept: str = "", new: int = after) -> str:
        return _joined(text, cut, new, new_end, kept, in_list=in_list, set_off=set_off)

    if ordered and fresh_sentence and mark in (".", "!") and a and len(a) <= 25 and (
            len(b) >= 4 or (len(b) >= 2 and b[0].low in VERBS)):
        return text[:a_start] + upper_first(text[after:])  # a whole new sentence for the old one
    if b and a:
        found = _same_start(text, cue, a, b, set_off, mark, join) or _same_kind(text, cue, a, b, set_off, fresh_sentence, join)
        if found is not None:
            return found
    if b and cue.strength >= STRONG and b[0].low in VERBS:
        # "Send a report to Mark. [...] I meant to say send it to Sarah": back to the sentence with that verb
        for back in (1, 2):
            s = _sentence_start(text, cue.start, back)
            old = _tokens(text, s, cue.start)
            if s < a_start and old and old[0].low == b[0].low and len(old) <= 20:
                return text[:s] + upper_first(text[after:])
    if ordered and len(a) <= 25:
        if not b:
            return text[:a_start].rstrip()
        if len(b) >= 3 or fresh_sentence:
            return text[:a_start] + upper_first(text[after:])
    return None


def _same_start(text, cue, a, b, set_off, mark, join) -> str | None:
    """The new words start with a word (or two) that was said just before."""
    if cue.strength == WEAK and mark != ",":
        return None
    if cue.strength == STRONG and not (set_off or b[0].low in VERBS or re.search(r"[,.!]", text[cue.start: b[0].start])):
        return None  # "there is no wait at the desk"
    first = b[0].low
    i = max((k for k, t in enumerate(a) if t.low == first), default=-1)
    if i < 0:
        return _other_place(a, _chunk(b, text), join) if set_off and "actually" not in cue.phrases else None
    same = 1
    while i + same < len(a) and same < len(b) and a[i + same].low == b[same].low:
        same += 1
    for k in range(i - 1, -1, -1):  # an earlier place that matches longer ("this is ... this is the final test")
        n = 0
        while k + n < len(a) and n < len(b) and a[k + n].low == b[n].low:
            n += 1
        if n > same:
            i, same = k, n
    old, chunk = a[i:], _chunk(b, text)
    if same > 2 and i == 0 and len(old) <= 14 and set_off:
        return join(old[0].start, b[0].start, new=b[0].start)  # "The report is on my desk, sorry, the report is on yours"
    if (len(old) == len(chunk) == 2 and set_off and first not in FUNCTION_WORDS and first not in _REACTIONS and _is_thing(old[1]) and _is_thing(chunk[1])
            and set(cue.phrases) & {"i mean", "no", "sorry", "wait", "no wait"}):
        return join(old[0].start, b[0].start, new=b[0].start)  # "new brakes, I mean new tires"
    if _is_name(b[0]) and set_off and same >= 2 and a[i + 1].low in ("and", "or") and len(old) == 3 and len(b) > 2 and _is_name(b[2]):
        return join(old[0].start, b[0].start, new=b[0].start)  # "Tom and Lisa, sorry, Tom and Karen"
    if first in PREPOSITIONS or first in DETERMINERS:
        if mark == "." and _new_clause(b[: len(chunk)]) and cue.strength < ERASE:
            return None  # "I bought the red car. Wait, the red car was yours."
        if cue.phrases == ("actually",) and not (first in DETERMINERS and "," in text[cue.end: b[0].start] and len(old) == len(chunk)
                                                 and re.match(r"\s*(?:[.,;!?]|$)", text[chunk[-1].end:])):
            return None  # "I live in Ohio, actually in Dayton", but "the chicken soup, actually, the lentil soup"
        part = chunk[: next((k for k in range(2, len(chunk)) if chunk[k].low in PREPOSITIONS), len(chunk))]  # "to the right side of the room"
        if len(old) > (8 if cue.strength == ERASE else 6) or len(part) > 6:
            return None
        to_whom = len(old) == len(chunk) == 2 and chunk[1].low in PRONOUNS and old[1].low in PRONOUNS  # "for me, I mean for us"
        if len(old) == 2 and i == 0 and len(chunk) > 3 and old[1].low != "bad" and first in DETERMINERS and chunk[1].low not in FUNCTION_WORDS and (
                chunk[2].low in AUXILIARIES | MODALS or chunk[3].low in PAST | AUXILIARIES | MODALS and chunk[2].low not in FUNCTION_WORDS):
            return join(old[0].start, b[0].start, new=b[0].start)  # "My aunt, sorry, my cousin is watching the baby"
        if any(t.low in AUXILIARIES or t.low in PRONOUNS or t.low in MODALS for t in part) and cue.strength < ERASE and not to_whom:
            return None
        # what follows the replaced phrase stays: "to Mark on Friday, no wait, to Sarah"
        cut = len(old)
        for k in range(1, len(old)):
            if old[k].low == chunk[-1].low and k + 1 < len(old) and len(chunk) > 1:
                cut = k + 1
                break
            if old[k].low in PREPOSITIONS or old[k].low in AUXILIARIES:
                cut = k
                break
        rest = old[cut:]
        if rest:
            again = [t.low for t in b[len(chunk) if len(chunk) < len(b) else 0:]]
            if rest[0].low in [t.low for t in chunk[1:]] or rest[0].low in again[:4]:
                rest = []  # said again as well
        if not rest:
            if len(part) > len(old) + 3:
                return None
            return join(old[0].start, b[0].start, new=b[0].start)
        end = chunk[-1].end
        for k in range(1, len(chunk)):
            if chunk[k].low in PREPOSITIONS:
                end = chunk[k - 1].end
                break
        return join(old[0].start, end, text[rest[0].start: rest[-1].end], new=b[0].start)
    if len(old) == 2 and len(chunk) >= 2 and first not in FUNCTION_WORDS and _kind(old[1]) and _kind(old[1]) == _kind(chunk[1]):
        return join(old[0].start, b[0].start, new=b[0].start)  # "gate 12, no, gate 14"
    if first in VERBS or (first not in FUNCTION_WORDS and first not in _REACTIONS and not _kind(b[0])
                          and not (b[0].raw[0].isupper() and cue.strength == WEAK)):
        clause = i == 0 or re.search(r"[,;:]\s*$|\band\s+$", text[: a[i].start]) is not None
        if cue.strength == WEAK and not (clause and len(old) <= 6):
            return None
        if len(old) > 12 or (cue.strength == STRONG and not clause and same < 2 and len(old) > 6):
            return None
        if same == 1 and len(b) > 2 and b[1].low in ("it", "them", "him", "her") and len(old) > 1 and old[1].low not in PRONOUNS:
            if b[2].low in DETERMINERS or b[2].raw.islower() and is_number(b[2].raw):
                return None  # "Give the dog half a pill, wait, give him a whole one"
            # "Send the files to accounting, wait, send them to legal": what "them" stands for must stay
            # "Send it today, wait, send it tomorrow": the new time takes the place of the old one
            k = next((k for k in range(2, len(old)) if old[k].low in PREPOSITIONS or _kind(old[k]) and _kind(old[k]) == _kind(b[2])), len(old))
            return text[: old[k - 1].end] + text[b[1].end:]
        return join(old[0].start, b[0].start, new=b[0].start)
    if {"or rather", "or actually"} & set(cue.phrases):
        return None  # "I like tea, or rather, I like the smell of it"
    need = 1 if cue.strength == ERASE else (2 if cue.strength == STRONG and mark != "." else 3)
    if cue.strength == STRONG and first == "let's":
        need = 1
    if same >= need and len(old) <= 14 and first not in CONJUNCTIONS:
        return join(old[0].start, b[0].start, new=b[0].start)
    return None


_PLACE = {"in", "on", "at", "under", "behind", "beside", "near", "inside", "outside", "over", "into", "onto", "by", "next"}


def _other_place(a, chunk, join) -> str | None:
    """ "behind the church, wait, in front of the church", "on the table, no, under the bed"."""
    i = max((k for k, t in enumerate(a) if t.low in _PLACE), default=-1)
    if i < 1 or chunk[0].low not in _PLACE or len(a) - i > 4 or len(chunk) < 3 or len(chunk) > 6 or a[i + 1: i + 2] == []:
        return None
    if a[i + 1].low not in DETERMINERS or any(t.low in NEGATIONS or t.low.endswith("n't") for t in a) or any(
            t.low in PRONOUNS | AUXILIARIES | MODALS for t in chunk + a[i:]):
        return None
    return join(a[i].start, chunk[0].start, new=chunk[0].start)


def _same_kind(text, cue, a, b, set_off, fresh_sentence, join) -> str | None:
    """The new word is of the same kind as one said just before: two weekdays, two numbers, two names."""
    new, skip = b[0], 0
    if cue.phrases == ("actually",) and new.low in PREPOSITIONS:
        return None
    if new.low in ("on", "at", "in", "to", "the", "for", "by", "it's", "its", "that's", "is") and len(b) > 1:
        new, skip = b[1], 1  # "in Dayton, I mean to Toledo" keeps the old "in"
        if new.low in FUNCTION_WORDS:
            return None
    hedge = b[0].start if skip == 0 else None
    while new.low in _HEDGES and skip + 1 < len(b):  # "40, no, more like 45"
        skip += 1
        new = b[skip]
    if skip == 0 or hedge is None or b[skip - 1].low not in _HEDGES or not _kind(new):
        hedge = None
    if hedge is not None and any(t.low in PREPOSITIONS for t in a[-3:-1]) and b[0].low == "closer":
        return None  # "at noon, actually closer to one"
    touching = not set_off and not re.search(r"\w", text[a[-1].end: cue.start])
    kind = _kind(new)
    end_of_new, whole_pair = new.end, False
    if kind:
        if fresh_sentence and cue.strength < ERASE and (b[0].low in DETERMINERS or kind == "number") and _new_clause(_chunk(b, text)):
            return None  # "I bought the red car. Wait, the red car was yours."
        if kind == "number" and fresh_sentence and _stands_alone(text, a, b[skip:], b[skip].start):
            return None  # "It ended at 9. Sorry, 10 people are waiting"
        if fresh_sentence and cue.strength == WEAK and len(b) > 5:
            return None  # "It is Tuesday. No, Wednesday is better for me and for everybody else"
        i = max((k for k, t in enumerate(a) if _kind(t) == kind), default=-1)
        if i < 0 or len(a) - 1 - i > 5:
            return None
        if touching and i != len(a) - 1:
            return None  # "he said no, Wednesday works better"
        if kind in ("yes or no", "state", "way", "order") and i != len(a) - 1:
            return None
        if kind == "number":
            while i > 0 and _kind(a[i - 1]) == "number" and not text[a[i - 1].end: a[i].start].strip():
                i -= 1  # "twenty five"
            k = skip + 1
            while k < len(b) and _kind(b[k]) == "number" and not text[b[k - 1].end: b[k].start].strip():
                end_of_new = b[k].end
                k += 1
        joint = b[skip + 1].low if skip + 2 < len(b) else ""
        if kind == "number" and joint in _PAIRS | {"through"} and _kind(b[skip + 2]) == "number" and i >= 2 and (
                a[i - 1].low == joint or a[i - 1].low in ("and", "to", "through") and joint in ("to", "through")) \
                and _kind(a[i - 2]) == "number":
            i -= 2  # "3 to 2, no, 4 to 2"
            whole_pair = a[i + 1].low != joint  # "4 and 5, actually 4 through 6"
        old_end = i
        if kind == "number":
            if whole_pair:
                old_end, end_of_new = i + 2, b[skip + 2].end
            while old_end + 1 < len(a) and _kind(a[old_end + 1]) == "number" and not text[a[old_end].end: a[old_end + 1].start].strip():
                old_end += 1
    else:
        if touching or not _is_name(new) or new.low in VERBS or new.low in _REACTIONS:
            return None
        if fresh_sentence and (len(b) > 3 or cue.strength == WEAK and len(b) > 2):
            return None  # its capital may only be the start of a sentence
        old_end = max((k for k, t in enumerate(a) if _is_name(t) and (k or len(a) <= 2)), default=-1)
        if old_end < 0 or len(a) - 1 - old_end > 4 or (touching and old_end != len(a) - 1):
            return None
        n = _name_run(a, old_end, text, -1)
        i = old_end - n + 1
        if i == 0 and n > 1 and a[0].low in VERBS:
            i = 1
        end_of_new = b[skip + _name_run(b, skip, text, 1) - 1].end
    left = a[old_end + 1:]
    follow = next((t for t in b if t.start >= end_of_new), None)
    if follow is not None and i and not re.search(r"[,;:]\s*$", text[: a[i].start]) and (
            follow.low in AUXILIARIES | MODALS or follow.low.rstrip("s") in VERBS and follow.low.endswith("s")) \
            and not (left and _same_word(left[0], follow)):
        return None  # "I asked for Monday. No, Tuesday is full": a clause of its own
    pair = kind == "number" and len(left) >= 2 and left[0].low in _PAIRS and _kind(left[1]) == "number"
    if not pair and any(t.low in AUXILIARIES or t.low in PRONOUNS or t.low in CONJUNCTIONS for t in left):
        return None
    if cue.strength == WEAK and "actually" in cue.phrases and not set_off:
        return None
    # what the speaker says again goes with the old words ("Monday at 9, no, Tuesday at 10"), the rest stays
    for t in [t for t in b if t.start >= end_of_new]:
        if not left or not (_same_word(t, left[0]) or (_kind(t) and _kind(t) == _kind(left[0])) or (
                kind == "number" and left[0].start == a[old_end + 1].start and _is_thing(t) and _is_thing(left[0]))):
            break
        end_of_new, left = t.end, left[1:]
        if t.low in ("one", "ones"):
            break
    if follow is not None and follow.low in ("one", "ones") and left and _is_thing(left[0]) and end_of_new < follow.end:
        # "the big table, no, the small one": the small table
        return text[: a[i].start] + text[new.start: new.end] + " " + text[left[0].start: left[-1].end] + text[follow.end:]
    kept = text[left[0].start: left[-1].end] if left else ""
    if new.raw[0].isdigit() and text[a[i].start] in "$€£":
        return join(a[i].start + 1, end_of_new, kept, new=new.start)
    return join(a[i].start, end_of_new, kept, new=new.start if hedge is None else hedge)


_REPAIRS = {"sorry", "i'm sorry", "no", "wait", "no wait", "wait no", "no no", "no no wait", "i mean", "i meant", "i meant to say", "i mean to say",
            "oops", "hold on", "hang on", "correction", "or rather", "or no", "well no", "excuse me"}
_CLEAR = _REPAIRS - {"no", "wait", "hold on", "hang on"}  # these correct something even when the speech model heard no pause at all
_MY_BAD = {"bad", "mistake", "fault", "error", "apologies"}
_NOUNISH = PREPOSITIONS | CONJUNCTIONS | AUXILIARIES | MODALS | PRONOUNS


def _new_clause(chunk: list[_Tok]) -> bool:
    """Does it say something of its own ("10 people are waiting", "the red car was yours")?"""
    return any(t.low in AUXILIARIES | MODALS and _kind(t) != "month" or t.low in PAST and t.low not in ("left", "found") for t in chunk)


def _stands_alone(text: str, a: list[_Tok], b: list[_Tok], after: int) -> bool:
    """The number after the cue counts something else: "It ended at 9. Sorry, 10 people are waiting"."""
    k = 1
    while k < len(b) and _kind(b[k]) == "number" and not text[b[k - 1].end: b[k].start].strip():
        k += 1
    if k >= len(b) or re.search(r"[,.;:!?]", text[b[k - 1].end: b[k].start]):
        return False
    return b[k].low == "of" or not (b[k].low in PREPOSITIONS | CONJUNCTIONS | {"a.m", "p.m", "instead", "please", "percent", "o'clock"}
                                    or any(_same_word(b[k], t) for t in a))


def _phrase_start(a: list[_Tok]) -> int:
    """Where the last phrase with "a", "the", "my" ... begins, -1 if there is none."""
    return max((k for k, t in enumerate(a) if t.low in DETERMINERS), default=-1)


_AGO = (r"(?:(?:last|next|this) (?:week|weekend|month|year|summer|winter|spring|fall|night|time|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
        r"(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d+|a few|a couple of) (?:minutes?|hours?|days?|weeks?|months?|years?) (?:ago|earlier|later)|"
        r"(?:(?:a )?quarter|half|five|ten|twenty) (?:past|to|after) (?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|midnight|1[0-2]|[1-9])|"
        r"yesterday|today|tomorrow|tonight|the day (?:before yesterday|after tomorrow))")
_WHEN = re.compile(rf"\b({_AGO})$", re.IGNORECASE)
_WHEN_ALL = re.compile(rf"({_AGO})(?=\s*(?:[.,!?]|$))", re.IGNORECASE)


_PAST_THE_HOUR = re.compile(r"(?:(?:a )?quarter|half|five|ten|twenty) (?:past|to|after) (?:\w+)(?=\s*(?:[.,!?]|$))", re.IGNORECASE)


def _across_the_stop(text: str, cue: _Cue) -> str | None:
    """People stop before they correct themselves, and the speech model writes a full stop there: "at 9. Sorry, at 10".
    Or it hears no pause at all: "June third sorry, June tenth". Only for a few words that clearly take the place of the
    last ones; "It ended at 9. Sorry, 10 people are waiting" is a sentence of its own."""
    if not set(cue.phrases) <= _REPAIRS | {"actually"} or cue.phrases == ("no",) and re.match(r"\.\s*\d", text[cue.end:]):  # "vol. 2, no. 1"
        return None
    after = re.compile(_GAP).match(text, cue.end).end()
    before = text[: cue.start].rstrip()
    if when := _WHEN.search(before.rstrip(" ,.")):  # "last year. No, three years ago"
        new = _WHEN_ALL.match(text, after)
        if new and new[1].lower() != when[1].lower() and re.search(r"\w\s+$", before[: when.start(1)]) and (before[-1] in ".," or set(cue.phrases) & _CLEAR):
            return text[: when.start(1)] + text[after:]
    past = _PAST_THE_HOUR.match(text, after)
    if past and before[-1] in ".,":  # "The shop closes at five. No, half past five."
        old = re.search(r"\b(?:at|by|until|till|from|around|before|after) ((?:\w+|1[0-2]|[1-9])(?::[0-5]\d)?)$", before.rstrip(" ,."))
        if old and is_number(old[1]):
            return text[: old.start(1)] + text[after:]
    if before.endswith("?") and before.count("?") == 1 and set(cue.phrases) & {"sorry", "wait", "i mean", "no wait", "wait no"}:
        new = _across_the_stop(before[:-1] + "." + text[len(before):], cue)  # "At three o'clock? Sorry, four o'clock."
        return None if new is None else re.sub(r"[.!?](?=\s|$)", "?", new, count=1) if not re.search(r"\b[ap]\.m\.", new) else None
    if not before or before[-1] in "?!:;" or after >= len(text) or "\n" in text[len(before): after]:
        return None
    head = before if re.search(r"\b[ap]\.m\.$", before, re.IGNORECASE) else before.rstrip(" ,.")
    paused = before[-1] in ".,"
    if head[-1:] == "" or not paused and not set(cue.phrases) & _CLEAR:
        return None
    ends = [e for e in sentence_ends(text) if e > after]
    a, b = _tokens(text, _sentence_start(text, len(before)), len(head)), _tokens(text, after, ends[0] if ends else len(text))
    if len(a) < 2 or not b:
        return None
    words = {t.low for t in a}
    if len(cue.phrases) == 1 and cue.phrases[0] in words or cue.phrases == ("no",) and any(w in NEGATIONS or w.endswith("n't") for w in words):
        return None  # "no 5, no 6 and no 7", "sorry on Monday, sorry on Tuesday", "not in the kitchen, no, in the garden"
    new = _the_other_one(text, a, b) if paused else None
    if new is None and (set(cue.phrases) & _CLEAR or re.match(r"\s*[,.]", text[cue.end:])):
        new = (_resolve(text, cue) if before[-1] == "," and "actually" not in cue.phrases else None) or _end_again(text, a, b, after)
    if new is not None or "actually" in cue.phrases:
        return new
    if b[0].low in ("it's", "that's") and len(b) > 1 and any(t.low in ("is", "it's", "that's") for t in a[-6:]) and (
            _kind(b[1]) or b[1].low in _PLACE and len(b) > 2 and _kind(b[2])):
        after, b = b[1].start, b[1:]  # "It is on Tuesday. Wait, no, it's on Wednesday."
    chunk = _chunk(b, text)
    tail, first = a[-6:], b[0]
    near = max((k for k, t in enumerate(a) if t.low == first.low and k >= len(a) - 6), default=-1)
    said_again = near >= 0 and len(b) > 1 and near + 1 < len(a)
    if [t.low for t in a[:2]] == [t.low for t in b[:2]] and a[0].low in PRONOUNS and len(a) <= 12 and len(b) > 2:
        same = next((k for k in range(min(len(a), len(b))) if a[k].low != b[k].low), 0)
        if same > 2 and _kind(a[same]) and _kind(a[same]) == _kind(b[same]):
            return text[: a[0].start] + upper_first(text[b[0].start:])  # "We open at 8. Sorry, we open at 7."
        return None
    if _new_clause(chunk):
        return None
    if said_again and first.low in MONTHS and not {"no", "wait"} >= set(cue.phrases) and len(a) - near <= 3 and all(
            _kind(t) in ("number", "ordinal") for t in a[near + 1:] + b[1:2]):
        return text[: a[near].start] + text[after:]  # "June twenty third sorry, June twenty ninth"
    if paused and len(chunk) == len(b) <= 6 and re.match(r"\s*(?:[.,!]|$)", text[b[-1].end:]):  # nothing else in this sentence
        size = len(b)
        if a[0].low == first.low and first.low in ORDERS and len(a) == size > 1 and [t.low for t in a] != [t.low for t in b] and not (
                b[1].low in ("it", "them", "him", "her") and a[1].low != b[1].low):
            return text[: a[0].start] + upper_first(text[after:])  # "Open the door. Sorry, open the window."
        if 2 <= size <= 3 and first.low in ("a", "an", "the", "my", "our", "your") and _phrase_start(a) >= max(1, len(a) - 3) and all(
                t.raw.islower() and t.low.isalpha() and t.low not in FUNCTION_WORDS | _REACTIONS | {"few", "bit", "little"} and not _kind(t) for t in a[_phrase_start(a) + 1:] + b[1:]) and a[-1].low != b[-1].low and not {a[-1].low, b[-1].low} & _MY_BAD:
            return text[: a[_phrase_start(a)].start] + text[after:]  # "They want a meeting. Sorry, a phone call."
        frame = 2 if first.low in PREPOSITIONS and size == 3 else 1 if size == 2 else 0
        if frame and len(a) > size and b[-2].low in DETERMINERS and a[-2].low in DETERMINERS and a[-size].low in (first.low, a[-2].low) and not any(
                t.low in FUNCTION_WORDS | _REACTIONS | _MY_BAD for t in (a[-1], b[-1])) and a[-1].low != b[-1].low:
            return text[: a[-size].start] + text[after:]  # "Give it to the nurse. Sorry, to the doctor."
    if not paused and first.low in _PLACE and near >= 0 and len(b) > 2 and near + 2 < len(a) and _is_det(b[1]) and _is_det(a[near + 1]) and len(
            a) - near <= 4 and len(chunk) <= 5 and b[2].low != a[near + 2].low and not any(t.low in _NOUNISH for t in a[near + 2:]):
        return text[: a[near].start] + text[after:]  # "at the hotel no wait at the museum"
    quiet = {"no", "wait"} >= set(cue.phrases)  # everyday words: only for two numbers next to each other
    if before[-1] == "." and len(b) == 1 and first.low in GOODS and a[-1].low in GOODS and a[-1].low != first.low and not _kind(first):
        return text[: a[-1].start] + text[after:]  # "Get butter. Sorry, cheese."
    kind = _kind(first)
    if kind and any(_kind(t) == kind for t in tail):
        if kind == "number":
            old = next(t for t in reversed(tail) if _kind(t) == "number")
            if _stands_alone(text, a, b, after) or not paused and old is not a[-1] and a[-1].low not in ("a.m", "p.m") and not (
                    len(b) > 1 and _same_word(a[-1], b[1]) or first.raw[0] in "$€£"):
                return None
            if quiet and not re.search(r"\w[,.]\s*$", text[cue.start: after]) and (old is not a[-1] or before[-1] != "," or "wait" in cue.phrases and (
                    "." not in old.raw or "." not in first.raw)):
                return None  # "to 10, no 15" and "version 3.7, wait 3.8", but not "until 10, wait 5 minutes"
            clock = re.fullmatch(r"(1[0-2]|[1-9])([0-5]\d)", first.raw)
            hour = re.fullmatch(r"1[0-2]|[1-9]", old.raw) or old.low in ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
                                                                        "ten", "eleven", "twelve")
            if clock and hour and (a[-1].low in ("a.m", "p.m") or len(a) > 1 and a[-1] is old and a[-2].low == "at"):
                text = text[: first.start] + f"{clock[1]}:{clock[2]}" + text[first.end:]  # "at 10. Sorry, 1030"
        elif quiet and not text[cue.end: after].strip():
            return None
    elif said_again and not quiet and (_kind(b[1]) and _kind(b[1]) == _kind(a[near + 1])) and len(a) - near <= 5:
        pass  # "starting at 9. Sorry, starting at 10", "June 3rd. Sorry, June 5th"
    elif said_again and not quiet and len(b) > 2 and len(a) - near <= 5 and near + 2 < len(a) and b[1].low == a[near + 1].low and _kind(
            b[2]) and _kind(b[2]) == _kind(a[near + 2]):
        pass  # "starting at 9. Sorry, starting at 10"
    elif quiet and not (paused and len(chunk) == len(b) and re.match(r"\s*(?:[.!]|$)", text[b[-1].end:])):
        return None
    else:
        return _other_thing(text, a, b, chunk, paused)
    if first.raw[0] in "$€£" and a[-1].low in ("dollars", "euros", "pounds"):
        head = text[: a[-1].start].rstrip()  # "4,200 pounds, sorry, £3,900"
    joint = ", " + text[cue.start: cue.end].lower() + ", "
    new = head + joint + text[after:]
    return _resolve(new, _Cue(len(head) + 2, len(head) + len(joint) - 2, STRONG, cue.phrases))


def _is_det(t: _Tok) -> bool:
    return t.low in DETERMINERS and t.raw != "A"  # "the A train"


_SUBJECTS = {"i", "we", "he", "she", "they", "it", "you", "i'm", "we're", "he's", "she's", "they're", "it's", "you're", "there's", "i'll", "we'll", "i've", "we've",
             "nobody", "everybody", "everyone", "somebody", "someone", "nothing", "everything"}
_WHOSE = {"my", "your", "his", "her", "our", "their"}


def _alike(x: _Tok, y: _Tok) -> bool:
    """Can one word take the place of the other: two names, two numbers, two things, two places?"""
    if x.raw == "A" or y.raw == "A":
        return x.raw.isupper() and y.raw.isupper() and len(x.raw) == len(y.raw)
    if _kind(x) or _kind(y):
        return _kind(x) == _kind(y)
    if x.low in _WHOSE and y.low in _WHOSE:
        return True
    if x.low in _PLACE | {"with", "from", "to", "for"} and y.low in _PLACE | {"with", "from", "to", "for"}:
        return True
    if any(t.low in FUNCTION_WORDS or t.low in _REACTIONS or t.low in _MY_BAD for t in (x, y)):
        return False
    return x.raw[0].isupper() == y.raw[0].isupper() or not x.raw[0].isupper()


def _end_again(text: str, a: list[_Tok], b: list[_Tok], after: int) -> str | None:
    """The end of the sentence, or all of it, is said again with one or two other words in it: "at the gate at six. Sorry,
    at the entrance at six", "She called Anna. No, she called Emma"."""
    size = next((k + 1 for k in range(len(b)) if re.match(r"\s*(?:[.,!?]|$)", text[b[k].end:])), 0)
    b = b[:size]
    if not 2 <= size <= 9:
        return None
    for more in (0, -1, 1):  # "a cup of sugar. Sorry, half a cup of sugar"
        n = size - more
        if not 2 <= n <= len(a):
            continue
        old = a[-n:]
        if more == 0:
            other = [(x, y) for x, y in zip(old, b) if x.low != y.low]
            # a whole sentence only goes when one word is new: "The left lane is closed. No, the right lane is open" says two things
            fits = 0 < len(other) <= (1 if n < 5 or n == len(a) else 2) and all(_alike(x, y) for x, y in other)
            if n == 2 and fits:  # "John Smith. No, Jane Smith", "terminal B. No, terminal C", "my brother. No, my sister"
                same = old[0] if old[0].low == b[0].low else old[1]
                fits = _is_det(same) or _is_name(same) or bool(_kind(other[0][0]) or other[0][0].raw == "A") and same.low not in FUNCTION_WORDS
                if same is old[0] and same.low in _PLACE | {"with", "from", "to", "for", "more", "some"}:
                    fits = (other[0][0].raw.islower() or _is_name(other[0][0]) and _is_name(other[0][1])) and other[0][1].low not in ("least", "last", "first", "once", "all")  # "in sales. Sorry, in marketing"
            if fits and n == len(a) and a[0].low in PRONOUNS and other[0][0] is old[1]:
                fits = False  # "I think so. No, I know so."
            if fits and n == len(a) and n < 3 and a[0].low not in ORDERS:
                fits = False
        else:
            short, long = (old, b) if more == 1 else (b, old)
            extra = {t.low for t in long} - {t.low for t in short}
            fits = n > 3 and [t.low for t in long[1:]] == [t.low for t in short] and extra <= {"half", "about", "almost"}
        if not fits or any(t.low in NEGATIONS or t.low.endswith("n't") for t in old + b):
            continue
        new = text[after:]
        return text[: old[0].start] + (upper_first(new) if n == len(a) else new)
    return None


def _own_clause(text: str, cue: _Cue) -> bool:
    """ "We ship on Tuesday. Sorry, on Tuesday we are away.": a sentence of its own that begins with a place or a time."""
    if text[: cue.start].rstrip()[-1:] != ".":
        return False
    after = re.compile(_GAP).match(text, cue.end).end()
    b = _tokens(text, after, next((e for e in sentence_ends(text) if e > after), len(text)))
    at = next((k for k, t in enumerate(b[:8]) if t.low in _SUBJECTS), 0)
    if not b or b[0].low not in PREPOSITIONS | DETERMINERS:
        return False
    a = _tokens(text, _sentence_start(text, cue.start), cue.start)
    if [t.low for t in a[:2]] == [t.low for t in b[:2]]:
        return False  # "The gym opens at 6. No, the gym opens at 7."
    if at == 0:  # "the second room needs more work", "on Wednesday the hall stays closed"
        at = next((k - 1 for k, t in enumerate(b[:9]) if k > 1 and k + 1 < len(b) and _does(t) and not _is_det(b[k - 1]) and b[k - 1].low not in _NOUNISH), 0)
    elif b[0].low in DETERMINERS:
        return False
    return at > 0 and at + 1 < len(b) and not re.search(r"[,;:]", text[b[0].start: b[at].start])


_STATES = {"belong", "count", "cost", "seem", "look", "mean", "need", "stay", "sound", "smell", "last", "matter", "live", "like", "want", "know", "think", "say",
           "happen", "break", "fall", "hurt", "stop", "own", "hold", "include", "open", "close", "come", "go", "end", "begin", "leave", "arrive"}


def _does(t: _Tok) -> bool:
    """ "needs", "stays", "closes": what somebody or something does."""
    return t.raw.islower() and any(t.low == v + e for e in ("s", "es") for v in (t.low[:-1], t.low[:-2]) if v in VERBS or v in _STATES)


def _the_other_one(text: str, a: list[_Tok], b: list[_Tok]) -> str | None:
    """ "the wooden chair. Actually, the metal one": the metal chair."""
    if not (len(b) > 2 and _is_det(b[0]) and b[2].low in ("one", "ones") and b[1].low not in FUNCTION_WORDS | {"first", "last", "same", "whole"}):
        return None
    if len(b) > 3 and not re.match(r"\s*[,.!?]", text[b[2].end:]) and b[3].low not in PREPOSITIONS:
        return None  # "the small one is enough"
    k = max((k for k, t in enumerate(a[:-2]) if _is_det(t) and _kind(a[k + 1]) and _kind(a[k + 1]) == _kind(b[1])), default=-1)
    if k < 0 and len(a) > 2 and _is_det(a[-3]):
        k = len(a) - 3  # "the wooden chair", "the metal one"
    if k < 0 or not _is_thing(a[k + 2]) or a[k + 1].low in FUNCTION_WORDS or a[k + 1].low == b[1].low:
        return None
    return text[: a[k].start] + text[b[0].start: b[1].end] + " " + text[a[k + 2].start: a[-1].end] + text[b[2].end:]


def _other_thing(text: str, a: list[_Tok], b: list[_Tok], chunk: list[_Tok], paused: bool) -> str | None:
    """ "on the counter. Sorry, in the top drawer", "the red box. Sorry, the blue one"."""
    if len(chunk) < 3 or any(t.low in PRONOUNS for t in chunk) or any(t.low in NEGATIONS or t.low.endswith("n't") for t in a):
        return None
    k = _phrase_start(a)
    if k < 1 or len(a) - k > 6 or any(t.low in _NOUNISH for t in a[k + 1:]):
        return None
    if a[k].low == "this" and len(a) - k == 2 and a[k + 1].low in ("time", "week", "month", "year", "morning", "afternoon", "evening"):
        k = _phrase_start(a[:k])  # "in the small room this week"
        if k < 1:
            return None
    if [t.low for t in chunk[:2]] in (["next", "to"], ["close", "to"], ["in", "front"], ["on", "top"]) and paused and a[k - 1].low in _PLACE \
            and 4 <= len(chunk) <= 6 and _is_det(chunk[-2]) and a[k - 1].low in _PLACE:
        return text[: a[k - 1].start] + text[chunk[0].start:]  # "behind the couch. Sorry, next to the bed"
    if chunk[0].low in _PLACE | {"with"} and chunk[1].low in DETERMINERS and a[k - 1].low in _PLACE | {"with"}:
        if not paused or len(chunk) > 6 or chunk[2].low == "moment" or not any(t.low in VERBS | PAST | {"is", "it's"} or t.low.endswith("ed") for t in a[:k]):
            return None
        return text[: a[k - 1].start] + text[chunk[0].start:]
    if chunk[0].low not in DETERMINERS or a[k].low not in DETERMINERS:
        return None
    end = next((n for n in range(1, len(chunk)) if chunk[n].low in PREPOSITIONS), len(chunk))
    old = a[k + 1:]
    if len(old) == 2 and end == 3 and chunk[2].low == "one" and _kind(old[0]) and _kind(old[0]) == _kind(chunk[1]):
        return text[: a[k].start] + text[chunk[0].start:]  # "the red box. Sorry, the blue one"
    if end > 4 or end < 3:
        return None
    n = next((n for n in range(len(old)) if _same_word(old[n], chunk[end - 1])), -1)
    if n < 1 or not paused:
        return None
    rest = text[old[n].end: a[-1].end]  # "in the small room this week. Sorry, the big room on the first floor"
    return text[: a[k].start] + text[chunk[0].start: chunk[-1].end] + rest + text[chunk[-1].end:]


# "I lent the drill to Tom. Actually, it was the ladder, not the drill."
_IT_WAS = re.compile(r"[.,] (?:Actually|No|Sorry|Wait|I mean),? it (?:was|is|'s) ((?:the|a|an|my|your|our) (?:\w+ ){0,2}\w+), not ((?:the|a|an|my|your|our) (?:\w+ ){0,2}\w+)(?=[.!]|$)",
                     re.IGNORECASE)


def _it_was(text: str) -> tuple[str, int]:
    n, pos = 0, 0
    while m := _IT_WAS.search(text, pos):
        start = _sentence_start(text, m.start())
        old = list(re.finditer(rf"\b{re.escape(m[2])}\b", text[start: m.start()], re.IGNORECASE))
        pos = m.end()
        if len(old) == 1 and m[1].lower() != m[2].lower():
            new = upper_first(m[1]) if not old[0].start() else m[1]
            text = text[: start + old[0].start()] + new + text[start + old[0].end(): m.start()] + text[m.end():]
            n, pos = n + 1, start
    return text, n


def _one_word(text: str, cue: _Cue) -> str | None:
    """ "buy apples, no wait, oranges": one plain word for the last one."""
    before = text[: cue.start].rstrip()
    if not before or before[-1] != ",":
        return None
    after = re.compile(_GAP).match(text, cue.end).end()
    weak = cue.strength < STRONG
    if weak and "," not in text[cue.end: after] and cue.phrases != ("i mean",):
        return None
    a = _tokens(text, _sentence_start(text, cue.start), cue.start)
    ends = [e for e in sentence_ends(text) if e > after]
    chunk = _chunk(_tokens(text, after, ends[0] if ends else len(text)), text)
    if not a or len(chunk) != 1:
        return None
    old, new = a[-1], chunk[0]
    if any(t.low in FUNCTION_WORDS or t.low in _REACTIONS or not t.raw.islower() or _kind(t) for t in (old, new)):
        return None
    if old.low.endswith("s") != new.low.endswith("s") and cue.strength < ERASE:
        return None
    if weak and old.low.endswith("ing") and new.low.endswith("ing") and re.match(r"\s*(?:[.,?]|$)", text[new.end:]):
        weak = False  # "I finished reading, I mean grading, all the essays"
    if weak and (len(a) < 2 or a[-2].low not in VERBS | DETERMINERS | PREPOSITIONS | {"need", "want"} or new.low in VERBS or new.low.endswith(("ed", "ing", "ly"))
                 or old.low in VERBS or not re.match(r"\s*(?:[.,?]|$)", text[new.end:])):
        return None  # "buy apples, no, oranges", but not "I asked for help, no, begged"
    return _joined(text, old.start, new.start, new.end, "", in_list=text[a[0].start: cue.start].count(",") >= 2, set_off=True)


def _said_after(text: str, cue: _Cue) -> str | None:
    """The cue comes last: "on the second floor. Third floor, I mean."."""
    if len(cue.phrases) != 1 or cue.phrases[0] not in ("sorry", "i mean", "i meant", "rather") or not re.match(r"\s*(?:[.!]|$)", text[cue.end:]):
        return None
    start = _sentence_start(text, cue.start)
    said = text[start: cue.start].strip(" ,")
    if not start or not said or len(said.split()) > 5 or text[: start].rstrip()[-1:] != ".":
        return None
    head = text[:start].rstrip() + " "
    if plain(said.split()[0]) in (FUNCTION_WORDS | VERBS) - MONTHS or _kind(_tokens(said, 0, len(said))[0]) in ("number", "ordinal"):
        said = said[0].lower() + said[1:]
    return _across_the_stop(head + "Sorry, " + said + text[cue.end:], _Cue(len(head), len(head) + 5, WEAK, ("sorry",)))


# "the Changs, wait, not the Changs, the Chungs"
_NOT_THAT = re.compile(r"\b((?:the |a |an )?[\w']+)[.,] (?:oh )?(?:no|wait|sorry|actually|no,? wait|wait,? no|no,? sorry),? not \1, (?=\w)", re.IGNORECASE)


# "No, an electrician, I mean.": said twice
_TWICE = re.compile(r"([.,?] (?:No|Sorry|Wait|Actually),? [^.,;!?\n]{2,40}), (?:I mean|sorry)(?=[.!]|$)", re.IGNORECASE)


_COUNT = r"(?:an?|one|two|three|four|five|six|seven|eight|nine|ten|\d+)"
_SPAN = r"(?:hours?|minutes?|days?|weeks?|months?|years?|miles?|pounds?|cups?|inch(?:es)?|feet|dollars?)"
_AND_A_HALF = re.compile(rf"\b{_COUNT}(?: and a half)? {_SPAN}[.,] (?:(?:sorry|no|wait|I mean|actually|no,? sorry|no,? wait|wait,? no),? )?({_COUNT} and a half {_SPAN}), (?:sorry|I mean)(?=[.!,]|$)|"
                         rf"\b{_COUNT}(?: and a half)? {_SPAN}[.,] (?:sorry|no|wait|I mean|actually|no,? sorry|no,? wait|wait,? no),? ({_COUNT} and a half {_SPAN})(?=[.!,]|$)", re.IGNORECASE)


def correct(text: str, strong: Iterable[str], weak: Iterable[str]) -> tuple[str, int]:
    """Carry out the clear corrections. Returns (text, how many)."""
    strengths = _strengths(strong, weak)
    pat = _pattern(strengths)
    pos = 0
    text, n = _NOT_THAT.subn("", text)
    text = _TWICE.sub(r"\1", text)
    text = _AND_A_HALF.sub(lambda m: (m[1] or m[2])[0].lower() + (m[1] or m[2])[1:], text)  # "two hours. Two and a half hours, sorry."
    text, more = _it_was(text)
    n += more
    for _ in range(200):
        cue = _next_cue(text, pos, pat, strengths)
        if cue is None:
            break
        if cue.phrases[-1].endswith("wait") and re.search(r"\.\s*$", text[: cue.start]) and re.match(r"\s+\w", text[cue.end:]):
            pos = cue.end
            continue  # "We parked at the hotel. No, wait at the museum for me."
        alone = cue.phrases[-1] in ("sorry", "i'm sorry") and re.match(r"\.\s+(\S+)", text[cue.end:])  # "Wrong number. Sorry. Bye."
        if alone and not _kind(_tokens(alone[1] + " ", 0, len(alone[1]) + 1)[0] if WORD.match(alone[1]) else _tokens("x", 0, 1)[0]):
            pos = cue.end
            continue
        if cue.strength < ERASE and _own_clause(text, cue):
            pos = cue.end
            continue
        new = _across_the_stop(text, cue) or _said_after(text, cue) or _one_word(text, cue) or _resolve(text, cue)
        if new is None:
            pos = cue.end
            continue
        keep = 0  # continue right after the part that did not change
        for x, y in zip(text, new):
            if x != y:
                break
            keep += 1
        pos, text = keep, new
        n += 1
    return text, n


_LEFT = re.compile(
    r"(?<![\w'’-])(?:scratch that|strike that|delete that|no,? wait|wait,? no|no,? no|oops|i meant|i mean(?: to say)?|or rather|"
    r"let me rephrase|make that)(?![\w'’-])|[,.] (?:no|sorry|wait|actually|correction|rather)[,.]|"
    r", actually\b", re.IGNORECASE)


def left_over(text: str, extra: Iterable[str] = ()) -> bool:
    """Does the text still hold something that sounds like a self-correction?"""
    if _LEFT.search(text):
        return True
    return any(re.search(rf"(?<![\w'’-]){_phrase(str(p))}(?![\w'’-])", text, re.IGNORECASE) for p in extra if p)
