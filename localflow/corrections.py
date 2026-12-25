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
    "no": WEAK, "sorry": WEAK, "wait": WEAK, "hold on": WEAK, "or rather": STRONG, "or actually": STRONG, "or no": STRONG, "well no": STRONG, "rather": WEAK, "make that": STRONG,
    "make it": WEAK, "no make that": STRONG, "no make it": STRONG, "i'm sorry": WEAK, "excuse me": WEAK, "oh": WEAK,
}
# everyday words that correct something only when the speaker pauses after them: "Monday, no, Tuesday" does, "no Monday
# meetings, no Tuesday meetings" and "cold on Monday, rather warm on Tuesday" do not
_NEED_PAUSE = {"no", "sorry", "i'm sorry", "rather", "wait", "oh", "hold on", "excuse me", "correction", "let me rephrase",
               "let me rephrase that"}
_GAP = r"[\s,.!;:\u2013\u2014-]*"
# "scratch that itch", "scratch that off the list", "you can scratch that"
_ERASE_NOT_BEFORE = {"off", "itch", "idea", "one", "part", "from", "surface", "plan", "for", "line", "word", "item"}
_ERASE_NOT_AFTER = MODALS | {"to", "i", "we", "you", "they", "please", "and", "or", "just", "i'll", "we'll", "let's", "i'd",
                             "would", "should", "can", "said", "say", "says", "not"}
_REACTIONS = {"really", "seriously", "wow", "honestly", "thanks", "sorry", "sure", "maybe", "right", "way", "problem",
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
        if not m2 or (m2.group(0).lower() == "no" and not re.match(r"[\s,.]*\w", text[m2.end():])):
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
    if re.fullmatch(r"\d+(?:st|nd|rd|th)", t.low):
        return "ordinal"
    if re.fullmatch(r"[A-Z]{1,3}-?\d+[A-Z]?", t.raw):
        return "code"  # "gate B12, make that B14"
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
    if set_off and not in_list and re.match(r",\s+(?!(?:and|but|or|so|which|who|because|then|please|thanks|too)\b)\w", rest):
        rest = rest[1:]
    begins = not head.strip() or head.rstrip()[-1] in ".!?\n"
    if begins:
        fresh = upper_first(fresh)
    out = head + fresh
    if kept:
        out += " " + kept.strip(" ,")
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
    if first in PREPOSITIONS or first in DETERMINERS:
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
    kept = text[left[0].start: left[-1].end] if left else ""
    if new.raw[0].isdigit() and text[a[i].start] in "$€£":
        return join(a[i].start + 1, end_of_new, kept, new=new.start)
    return join(a[i].start, end_of_new, kept, new=new.start if hedge is None else hedge)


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


# "the Changs, wait, not the Changs, the Chungs"
_NOT_THAT = re.compile(r"\b((?:the |a |an )?[\w']+), (?:oh )?(?:no|wait|sorry|actually|no,? wait|wait,? no),? not \1, (?=\w)", re.IGNORECASE)


def correct(text: str, strong: Iterable[str], weak: Iterable[str]) -> tuple[str, int]:
    """Carry out the clear corrections. Returns (text, how many)."""
    strengths = _strengths(strong, weak)
    pat = _pattern(strengths)
    pos = 0
    text, n = _NOT_THAT.subn("", text)
    for _ in range(200):
        cue = _next_cue(text, pos, pat, strengths)
        if cue is None:
            break
        new = _one_word(text, cue) or _resolve(text, cue)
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
