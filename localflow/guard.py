"""What the cleanup model may do to a dictation.

`parts_for_model` picks the sentences a model can improve (an unresolved correction, fillers such as
"you know", missing punctuation); everything else is left out of the request, which saves time and
keeps correct text away from it. `merge` compares the model's answer with what was said, word by word,
and takes over only the edits that are safe: punctuation, capitals, removed fillers and stutters, the
words replaced by a spoken correction, "a"/"an" and "is"/"are". A word, number or symbol nobody said,
a lost "not", a lost name or a lost line break is not taken over.
"""
from __future__ import annotations

import difflib
import re
from typing import Iterable

from . import corrections
from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, FUNCTION_WORDS, MODALS, NEGATIONS, PRONOUNS, WORD,
                    is_number, plain, sentence_ends, two_clauses)

# ---------------------------------------------------------------- which sentences need a model
_CHATTY = re.compile(
    r"\blike,|, like\b|\b(?:for|was|were|is|it's|and|so|be) like (?=[\w$])|\byou know,|, you know\b|\bi mean,|"
    r"\b(?:sort|kind) of,|, (?:sort|kind) of\b|^(?:so|and|okay|well)?,? ?basically\b|(?-i:\b(?:uh|um)\b)", re.IGNORECASE)
_SAID_TWICE = re.compile(r"\b([\w']+(?:[ \t]+[\w']+){1,4}),?[ \t]+\1\b|\b(\w{2,}),?[ \t]+\2\b", re.IGNORECASE)
_EVERYDAY = {"correction", "oops", "i mean", "actually"}  # judged by their place in the sentence, not on sight
_LONG, _VERY_LONG = 40, 60  # words in a sentence without / with a comma that suggest missing punctuation


def _needs_help(sentence: str, extra: list[str]) -> bool:
    if corrections.left_over(sentence, extra) or _CHATTY.search(sentence):
        return True
    n = len(sentence.split())
    if n >= 6 and sentence[-1] not in ".!?:;,\"')…":
        return True
    if n >= _VERY_LONG or (n >= _LONG and not re.search(r"[,;:]", sentence)):
        return True
    m = _SAID_TWICE.search(sentence)
    if not m:
        return False
    words = [plain(w) for w in (m.group(1) or m.group(2)).split()]
    return all(w in FUNCTION_WORDS for w in words) and not re.search(r"\b(?:had had|that that|is is|again|no no)\b", m.group(0), re.IGNORECASE)


def parts_for_model(text: str, cues: Iterable[str] = ()) -> list[tuple[int, int]]:
    """(start, end) of the stretches of `text` worth sending to the model. They never cross a line break."""
    extra = [str(p) for p in cues if str(p).lower() not in _EVERYDAY]
    spans: list[tuple[int, int]] = []
    wanted: list[bool] = []
    start = 0
    for end in sentence_ends(text):
        s = text[start:end]
        if s.strip():
            begin = start + len(s) - len(s.lstrip())
            stop = start + len(s.rstrip())
            spans.append((begin, stop))
            sentence = text[begin:stop]
            wanted.append(not re.match(r"(?:[-*\u2022]|\d+[.)])\s", sentence) and _needs_help(sentence, extra))
        start = end
    # a correction that opens a sentence is about the one before it, and one that ends it about the next
    for i, (b, e) in enumerate(spans):
        if not wanted[i]:
            continue
        s = text[b:e]
        cue = corrections.left_over(s, extra)
        if cue and i and "\n" not in text[spans[i - 1][1]: b] and corrections.left_over(" ".join(s.split()[:5]), extra):
            wanted[i - 1] = True
        if cue and len(s.split()) <= 6 and i + 1 < len(spans) and "\n" not in text[e: spans[i + 1][0]]:
            wanted[i + 1] = True
    out: list[list[int]] = []
    for (b, e), w in zip(spans, wanted):
        if not w:
            continue
        if out and "\n" not in text[out[-1][1]: b] and not re.search(r"\w", text[out[-1][1]: b]):
            out[-1][1] = e
        else:
            out.append([b, e])
    return [(b, e) for b, e in out]


def needs_model(text: str, cues: Iterable[str] = ()) -> bool:
    return len(text.split()) >= 4 and bool(parts_for_model(text, cues))


# ---------------------------------------------------------------- taking over the safe edits
_OPENERS = {"so", "well", "okay", "ok", "yeah", "alright", "anyway"}
_OTHER_WORD = {"its", "were", "well", "ill", "shell", "hell", "wed", "id", "lets", "whore", "cant", "wont"}  # not always short for "it's" ...
_FILLERS = {"um", "uh", "uhm", "umm", "erm", "er", "hmm", "ah", "basically"}
_LIKE_IS_MEANT = {"i", "we", "you", "they", "would", "i'd", "we'd", "you'd", "they'd", "to", "look", "looks", "looked", "feel", "feels",
                  "felt", "sound", "sounds", "sounded", "something", "anything", "nothing", "more", "not", "don't", "doesn't",
                  "didn't", "seem", "seems", "much", "who", "people", "really", "also", "just", "things"}
_IS = {"is", "are", "was", "were", "be", "been", "being", "am", "s", "re", "m"}
_AGREE = [{"a", "an"}, {"is", "are"}, {"was", "were"}, {"has", "have"}, {"don't", "doesn't"}, {"isn't", "aren't"},
          {"wasn't", "weren't"}]
_MARKS = set(" \t\n,.;:!?")
_LIST_MARK = re.compile(r"(?m)^[ \t]*(?:[-*\u2022]|\d{1,2}[.)])[ \t]+")
_HEDGES = {"guess", "suppose", "think", "sort", "kind", "like", "basically", "actually", "really", "maybe", "well", "um", "uh"}
_ASIDE = {"instead", "rather", "please", "just", "so", "then", "and", "well"}


class _Words:
    def __init__(self, text: str):
        self.text = text
        found = list(WORD.finditer(text))
        self.raw = [m.group(0) for m in found]
        self.key = [plain(w) for w in self.raw]
        edges = [0] + [p for m in found for p in (m.start(), m.end())] + [len(text)]
        self.gap = [text[edges[i]: edges[i + 1]] for i in range(0, len(edges), 2)]  # gap[i] comes before word i

    def __len__(self) -> int:
        return len(self.raw)


def _start(w: _Words, i: int) -> int:
    """Where word i starts in the text."""
    return sum(len(g) for g in w.gap[: i + 1]) + sum(len(r) for r in w.raw[:i])


def _negative(word: str) -> bool:
    return word in NEGATIONS or word.endswith("n't")


def _letters(words: list[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", "".join(words))


def _may_drop(w: _Words, i: int, j: int) -> bool:
    """May words i..j vanish: a filler, an opener, or something said twice in a row?"""
    span = w.key[i:j]
    before, after = w.key[i - 1] if i else "", w.key[j] if j < len(w) else ""
    comma_after, comma_before = "," in w.gap[j], "," in w.gap[i]
    opens = i == 0 or re.search(r"[.!?\n]", w.gap[i]) is not None
    if not any(_negative(x) for x in span) and not two_clauses(w.text[: _start(w, i)]):
        n = j - i
        if n >= 2 and (w.key[j: j + n] == span or w.key[max(0, i - n): i] == span) and not {"very", "really", "again", "over"} & set(span):
            return True
        if n == 1 and span[0] in FUNCTION_WORDS and span[0] in (before, after) and span[0] not in ("very", "that", "had"):
            return True
    k = i
    while k < j:
        x, pair = w.key[k], tuple(w.key[k: k + 2])
        p = w.key[k - 1] if k else ""
        if x in _FILLERS and not (len(w.raw[k]) > 1 and w.raw[k].isupper()):  # "the UM campus"
            k += 1
        elif x == "like" and ("," in w.gap[k + 1] or "," in w.gap[k] or p not in _LIKE_IS_MEANT and not (
                p.split("'")[-1] in _IS and k + 1 < len(w) and w.key[k + 1] in DETERMINERS)):  # "he was like a brother to me"
            k += 1
        elif x in _OPENERS and (opens and all(y in _OPENERS | _FILLERS for y in w.key[i:k])):
            k += 1
        elif pair in (("you", "know"), ("i", "mean")) and k + 2 <= j and p not in ("what", "if", "that", "do", "as") and (
                "," in w.gap[k] or "," in w.gap[min(k + 2, len(w))] or comma_after or comma_before):
            k += 2
        elif pair in (("sort", "of"), ("kind", "of")) and k + 2 <= j and p not in DETERMINERS | {"what", "some", "any", "same"}:
            k += 2
        else:
            return False
    return True


def _regions(w: _Words) -> list[tuple[int, int, int, int]]:
    """(first word that may go, first cue word, end of the cue, last word that may go) for every spoken correction.

    "I mean" and "actually" are mostly not corrections, so after them no whole clause may go.
    """
    out = []
    starts = [m.start() for m in WORD.finditer(w.text)]
    strengths = corrections._strengths((*corrections._ERASE, *(p for p, s in corrections._CONFIGURED.items() if s > 1)),
                                       ("i mean", "actually"))
    pat = corrections._pattern(strengths)
    pos = 0
    while True:
        cue = corrections._next_cue(w.text, pos, pat, strengths)
        if cue is None:
            return out
        pos = cue.end
        first = next((i for i, s in enumerate(starts) if s >= cue.start), len(w))
        end = next((i for i, s in enumerate(starts) if s >= cue.end), len(w))
        set_off = bool(re.search(r"[,.!;:\u2014-]", w.gap[first])) or bool(re.search(r"[,.!;:\u2014-]", w.gap[end]))
        sure = cue.strength == corrections.ERASE or any(p.startswith(("i meant", "i mean to")) for p in cue.phrases) or (
            cue.strength == corrections.STRONG and len(cue.phrases) > 1)
        if not (set_off or sure):
            continue
        if all(p in corrections._NEED_PAUSE for p in cue.phrases) and end < len(w) and not re.search(r"[,.!;:\u2014-]", w.gap[end]):
            continue  # "no Monday meetings, no Tuesday meetings"
        if cue.phrases == ("no",) and end < len(w) and w.key[end] in ("and", "or", "nor"):
            continue  # "I told him no, and I told her no"
        if first and w.key[first] == "i" and w.key[first - 1] in CONJUNCTIONS | {"what", "that", "if", "because", "when"}:
            continue  # "I said what I said, and I meant what I said"
        back = first
        while back > 0 and first - back < 14 and (back == first or not re.search(r"[.!?\n]", w.gap[back])):
            back -= 1
        if cue.strength == corrections.WEAK:
            near = first
            while near > back and first - near < 4 and w.key[near - 1] not in PRONOUNS | AUXILIARIES | MODALS:
                near -= 1
            back = near
        out.append((back, first, end, min(len(w), end + 8)))


def _corrected(w: _Words, i: int, j: int, regions: list[tuple[int, int, int, int]], gone: set[int]) -> int | None:
    """The region that explains why words i..j may go, or None."""
    for r, (back, first, end, ahead) in enumerate(regions):
        if not all(k in gone for k in range(first, end)):
            continue  # the model left the cue in the text, so nothing was corrected
        said_before = set(w.key[back:first])
        if not any(k in gone for k in range(back, first)):
            said_before = set()  # nothing was replaced: "I said what I said, and I meant what I said"
        fine = True
        for k in range(i, j):
            if back <= k < end:
                continue
            if end <= k < ahead and (w.key[k] in said_before or w.key[k] in _ASIDE or w.key[k] in PRONOUNS):
                continue
            fine = False
            break
        if fine:
            return r
    return None


def _punctuation(said: str, wrote: str, dropped: bool) -> bool:
    """May the marks between two words change from `said` to `wrote`?"""
    if "\n" in said or "\n" in wrote:
        return False
    if (set(wrote) - _MARKS) != (set(said) - _MARKS):
        return False  # a symbol, quote or bracket added or lost
    if "?" in said and "?" not in wrote and not dropped:
        return False
    if "!" in wrote and "!" not in said:
        return False
    if re.search(r"[.!]", said) and not re.search(r"[.!?,;:]", wrote) and not dropped:
        return False  # two sentences run together, or the last mark lost
    return "..." in wrote or not re.search(r"[,.;:!?]\s*[,.;:!?]", wrote)


def merge(said: str, wrote: str, *, free: bool = False) -> tuple[str, float]:
    """The speaker's text with the model's safe edits. Returns (text, share of the words the model got wrong).

    `free` is for the polish hotkey, where the user asks for better wording: rewordings are allowed as long
    as no name, number or "not" comes or goes.
    """
    wrote = _LIST_MARK.sub("", wrote) if not _LIST_MARK.search(said) else wrote
    a, b = _Words(said), _Words(wrote)
    if not len(a) or not len(b):
        return said, 1.0
    ops = difflib.SequenceMatcher(None, a.key, b.key, autojunk=False).get_opcodes()
    if free:
        ops = _reworded(a, b, ops)
    gone = {k for tag, i1, i2, _, _ in ops if tag in ("delete", "replace") for k in range(i1, i2)}
    regions = _regions(a)
    cased = any(r[0].isupper() for r in a.raw[1:] if r != "I") or bool(re.search(r"[.!?,]", said))
    verdicts: list[str] = []  # "both", "said", "wrote", or "drop"
    explained: list[int | None] = []
    wrong = 0.0
    for tag, i1, i2, j1, j2 in ops:
        verdict, region = "said", None
        old, new = a.key[i1:i2], b.key[j1:j2]
        if tag == "equal":
            verdict = "both"
        elif tag == "delete":
            region = _corrected(a, i1, i2, regions, gone)
            if region is not None or _may_drop(a, i1, i2):
                verdict = "drop"
        elif tag == "replace":
            if len(old) == len(new) == 1 and old[0] == new[0].replace("'", "") and not (cased and old[0] in _OTHER_WORD):
                verdict = "wrote"  # "dont" -> "don't"
            elif _letters(old) == _letters(new):
                verdict = "wrote" if "-" in "".join(new) and "-" not in "".join(old) and not re.search(r"\d", "".join(old)) else "said"
            elif len(old) == len(new) == 1 and any({old[0], new[0]} == pair for pair in _AGREE):
                verdict = "wrote"
        elif tag == "reword":
            verdict = "wrote" if j2 > j1 else "drop"
        if verdict == "said" and tag != "equal" and _letters(old) != _letters(new):
            wrong += max(i2 - i1, j2 - j1) if j2 > j1 else (i2 - i1) / 2  # words forgotten are put back; made-up ones are worse
        verdicts.append(verdict)
        explained.append(region)
    # a correction is carried out as a whole or not at all
    for r, (back, _, _, ahead) in enumerate(regions):
        near = [n for n, (tag, i1, i2, _, _) in enumerate(ops) if tag != "equal" and i1 < ahead and max(i2, i1 + 1) > back]
        if any(verdicts[n] == "said" for n in near):
            for n in near:
                if explained[n] == r:
                    verdicts[n] = "said"

    seq: list[tuple[int | None, int | None]] = []  # (word of a, word of b)
    for (tag, i1, i2, j1, j2), v in zip(ops, verdicts):
        if v == "both":
            seq += [(i1 + k, j1 + k) for k in range(i2 - i1)]
        elif v == "said":
            seq += [(k, None) for k in range(i1, i2)]
        elif v == "wrote":
            pair = tag != "reword" and i2 - i1 == j2 - j1
            seq += [(i1 + k if pair else None, j1 + k) for k in range(j2 - j1)]
    if not seq:
        return said, 1.0
    out = ""
    last_a = last_b = -1
    prev_in = prev_out = True  # is the word before from a / from b? (the start of the text counts as both)
    for ia, ib in [*seq, (len(a), len(b))]:
        ends = ia == len(a) and ib == len(b)
        next_a = ia if ia is not None else None
        said_gap = "".join(a.gap[last_a + 1: next_a + 1]) if next_a is not None else ""
        dropped = next_a is not None and next_a - last_a > 1
        if dropped:
            gaps = a.gap[last_a + 1: next_a + 1]
            said_gap = next((g for g in gaps if "\n" in g), None) or max(gaps, key=lambda g: (bool(re.search(r"[.!?]", g)), "," in g, len(g)))
            symbols = {c for g in gaps for c in g} - _MARKS
            if symbols - set(said_gap):
                said_gap = gaps[-1]
        use_wrote = ib is not None and prev_out and ib == last_b + 1 and (
            next_a is None or not prev_in or _punctuation(said_gap, b.gap[ib], dropped))
        gap = b.gap[ib] if use_wrote else said_gap
        if not use_wrote and next_a is None:
            gap = " "
        if ends and not use_wrote:
            gap = a.gap[len(a)] or said_gap
            if not gap.strip() and re.fullmatch(r"[.?]\s*", b.gap[len(b)]):
                gap = b.gap[len(b)]
        if out and not ends and not gap:
            gap = " " if not (next_a is not None and next_a == last_a + 1 and a.gap[next_a] == "") else ""
        if not out and not use_wrote:
            gap = a.gap[0]
        out += gap
        if ends:
            break
        if ia is None:
            word = b.raw[ib]
        elif ib is None:
            word = a.raw[ia]
        else:
            word = _case(a, ia, b.raw[ib] if a.key[ia] == b.key[ib] or a.raw[ia] == "" else b.raw[ib], cased, use_wrote, out)
        out += word
        if ia is not None:
            last_a = ia
        prev_in = ia is not None
        if ib is not None:
            last_b = ib
        prev_out = ib is not None
    return out, wrong / max(len(a), 1)


def _case(a: _Words, i: int, wrote: str, cased: bool, new_gap: bool, before: str) -> str:
    """The word as written by the model, unless it changes a spelling that the speech model knew better."""
    said = a.raw[i]
    if plain(said) != plain(wrote):
        return wrote if not said[0].isupper() else wrote[0].upper() + wrote[1:]
    if said.lower() != wrote.lower().replace("’", "'") or said == wrote:
        return said
    begins = not before.strip() or before.rstrip()[-1:] in ".!?\n:"
    began = i == 0 or re.search(r"[.!?\n]", a.gap[i]) is not None
    if not cased:
        return wrote
    if begins:
        return wrote if wrote[0].isupper() and said.islower() else said
    if began and new_gap and said[1:].islower() and plain(said) in FUNCTION_WORDS and said != "I":
        return wrote  # two sentences became one
    return said


def _facts(w: _Words, i: int, j: int) -> tuple[list[str], list[str], int]:
    """Names, numbers and the count of negations in words i..j."""
    names = [w.key[k] for k in range(i, j) if w.raw[k][0].isupper() and w.key[k] not in FUNCTION_WORDS
             and not (k == 0 or re.search(r"[.!?\n]", w.gap[k]))]
    return sorted(names), sorted(w.key[k] for k in range(i, j) if is_number(w.raw[k])), sum(_negative(x) for x in w.key[i:j])


def _reworded(a: _Words, b: _Words, ops: list[tuple[str, int, int, int, int]]) -> list[tuple[str, int, int, int, int]]:
    """The polish hotkey: changes that lie close together become one "reword" step if every fact is still there.

    They are taken over together or not at all, because half of "me and Lisa was" -> "Lisa and I were" is nonsense.
    """
    out: list[tuple[str, int, int, int, int]] = []
    k = 0
    while k < len(ops):
        if ops[k][0] == "equal":
            out.append(ops[k])
            k += 1
            continue
        end = k
        while end + 2 < len(ops) and ops[end + 1][2] - ops[end + 1][1] <= 2:
            end += 2
        i1, i2, j1, j2 = ops[k][1], ops[end][2], ops[k][3], ops[end][4]
        crosses = any("\n" in g for g in a.gap[i1 + 1: i2])
        content = [x for x in a.key[i1:i2] if x not in FUNCTION_WORDS | _HEDGES]
        if j2 > j1:
            fine = i2 - i1 <= 14 and j2 - j1 <= i2 - i1 + 3 and i2 > i1
        else:
            fine = not content
        if fine and not crosses and _facts(a, i1, i2) == _facts(b, j1, j2):
            out.append(("reword", i1, i2, j1, j2))
        else:
            out += ops[k: end + 1]
        k = end + 1
    return out
