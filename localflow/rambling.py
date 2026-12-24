"""Rambling speech: takes out what is certainly filler, judged by its place and the pauses around it.

"like", "you know", "I mean", "kind of" and "so yeah" are also ordinary words: a clause of their own ("if you
know, you know"), a comparison ("it was like really being there"), an answer ("I mean, I quit"), a hedge ("sort
of dark"). So they go only where the sentence is complete without them. When in doubt they stay: a filler that
stays costs little, a changed meaning costs a lot.
"""
from __future__ import annotations

import re

from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, MODALS, PREPOSITIONS, PRONOUNS, VERBS, is_number, plain, sentences, two_clauses,
                    upper_first)

# Said of a person or a thing on its own ("he was really tired"), so "like" before it compares nothing. After any
# other word it may: "it was like really being there", "like very old wine", "like super glue".
_ADJECTIVE = (r"(?:tired|happy|sad|angry|mad|upset|good|bad|nice|great|cold|hot|warm|hungry|thirsty|busy|late|early|slow|fast|quick|quiet|loud|"
              r"hard|easy|difficult|simple|big|small|long|short|expensive|cheap|excited|nervous|scared|afraid|worried|surprised|confused|"
              r"annoyed|annoying|boring|bored|interesting|funny|weird|strange|sick|ill|sore|proud|sorry|sure|careful|helpful|useful|friendly|rude|"
              r"kind|mean|smart|stupid|dumb|crazy|dark|dirty|clean|wet|dry|full|empty|heavy|close|far|important|serious|stressed|exhausted|"
              r"disappointed|impressed|frustrated|frustrating|relaxed|comfortable|uncomfortable|beautiful|ugly|pretty|cute|cool|awesome|awful)")
_INTENSE = r"(?:really|so|super|totally|very|pretty|extremely|completely|absolutely|incredibly|way too)"
_PREDICATE = rf"{_INTENSE}(?:,? {_INTENSE})* {_ADJECTIVE}(?=\s*[.,;!?]|\s*$|\s+(?:after|before|about|with|for|at|to|that|and|but|because|when|today|now|all|from|by)\b)"

_SPEAKER = r"(?:i|he|she|it|we|they|there|it's|there's|i'm|i've|i'll|i'd|he's|she's|we're|we've|we'll|they're|nobody|somebody|everybody)"
_OPENING = re.compile(rf"^(?P<fill>(?:(?:you know|i mean|(?:so )?like|(?:so, )?so,? yeah)(?:,\s+|\s+(?=(?:you know|like|i mean),)))+)(?={_SPEAKER}\b|(?:my|our|the) \w)", re.IGNORECASE)
_AFTER_AND = re.compile(rf"\b(and|but|so|because)(,?)\s+(you know|like|i mean),\s+(?={_SPEAKER}\b|we\b)", re.IGNORECASE)
_ENDING = re.compile(r",\s+you know(?=\.$)", re.IGNORECASE)
_LIKE_VERY = re.compile(rf"\b(was|were|is|are|am|been|be|it's|he's|she's|they're|we're|i'm)\s+like\s+(?={_PREDICATE})", re.IGNORECASE)
_KIND_KIND = re.compile(r"(?<!\ba )(?<!\bone )(?<!\bwhat )(?<!\bthis )(?<!\bthat )\b(kind|sort) of,?\s+\1 of\b(?!\s*[.?!])", re.IGNORECASE)
_SAYING = re.compile(r"\b(?:(?:said|says|say|asked|asks)(?=[,.?!:])|(?:word|words|called|quote)\b)", re.IGNORECASE)
_PEOPLE = {"people", "everyone", "everybody", "someone", "somebody", "anyone", "anybody", "one", "ones", "friend", "friends", "person",
           "man", "men", "woman", "women", "guy", "guys", "kids", "those", "who", "all", "folks", "neighbors", "colleagues"}


def _certain(sentence: str, before: str, last: bool) -> str:
    """One sentence without the fillers that nothing in it needs. `before` is the sentence before it."""
    low = sentence.lower()
    asked = before.rstrip().endswith("?")  # then "I mean, ..." and "So yeah" are the answer
    if re.fullmatch(r"so,? yeah\.", low):
        return "" if before and not asked and last else sentence
    m = _OPENING.match(sentence)
    if m and not asked and not _SAYING.search(sentence) and not low.endswith(("don't you?", "do you?")):
        fill = m.group("fill").lower()
        if not (("know" in fill and low.count("know") > fill.count("know")) or (
                "mean" in fill and (low.count("mean") > fill.count("mean") or "mean" in before.lower()))):
            sentence = upper_first(sentence[m.end():])
            low = sentence.lower()

    def after_and(m: re.Match[str]) -> str:
        verb = m.group(3).lower().split()[-1]
        return m.group(0) if verb != "like" and low.count(verb) > 1 else m.group(1) + " "

    sentence = _AFTER_AND.sub(after_and, sentence)
    sentence = _KIND_KIND.sub(r"\1 of", _LIKE_VERY.sub(r"\1 ", sentence))
    end = _ENDING.search(sentence)
    if end:
        words = [plain(w) for w in sentence[: end.start()].split()]
        # "If you know, you know.", "Ask the people, you know."; but "It was a long drive, you know."
        statement = len(words) >= 5 and words[0] in PRONOUNS | DETERMINERS and AUXILIARIES & set(words)
        if statement and not {"know", "knows", "knew", "as", "what", "whatever", "how"} & set(words) and not CONJUNCTIONS & set(words) - {"and", "but", "so"} \
                and words[-1] not in _PEOPLE:
            sentence = sentence[: end.start()] + sentence[end.end():]
    return sentence


# ---------------------------------------------------------------- sentences that were started again
_ARTICLES = {"the", "a", "an", "my", "your", "our", "their"}
_SUBJECTS = {"i", "he", "she", "we", "they"}
# nothing ends with one of these, so what follows a pause after them is a new start
_HANGING = _ARTICLES | _SUBJECTS | {"and", "or", "but", "because", "if", "that", "to"}
_OPENERS = {"and", "but", "so", "well", "then", "now", "basically", "actually", "yeah", "okay", "anyway"}
_INTRODUCES = {"that", "because", "if", "when", "while", "since"}  # a clause follows, so "the server, the server ..." is its subject
_SEARCHING = {"don't", "think", "guess", "mean", "forget", "forgot", "know", "can't", "wonder"}  # "the, I don't know, the blue one"
_CALLS = {"thank", "come", "stop", "look", "hurry", "go", "wait", "bye", "knock", "ha", "la"}  # "come on, come on"
_SMALL = (DETERMINERS | PREPOSITIONS | PRONOUNS | MODALS | AUXILIARIES | {"because", "if", "when", "what", "how", "so",
          "want", "think", "need", "know", "maybe", "just"}) - {"over"}
_SAID = re.compile(r"[\w'\u2019]+(?:[-.,:/@&][\w'\u2019]+)*")
_PAUSE = re.compile(r"\s*(?:,|\.\.\.|\u2026|\s[-\u2013\u2014]+(?=\s)|\u2014)\s*")


class _Words:
    """The words of a text, and what stands between them."""

    def __init__(self, text: str):
        found = list(_SAID.finditer(text))
        self.text = text
        self.start, self.end = [m.start() for m in found], [m.end() for m in found]
        self.low = [plain(m.group(0)) for m in found]

    def gap(self, i: int) -> str:
        """What stands after word i, up to the next word."""
        return self.text[self.end[i]: self.start[i + 1] if i + 1 < len(self.start) else len(self.text)]

    def paused(self, i: int) -> bool:
        return bool(_PAUSE.fullmatch(self.gap(i)))

    def runs(self, i: int, j: int) -> bool:
        """Do the words i to j follow each other without a mark?"""
        return all(self.gap(k).isspace() for k in range(i, j))

    def without(self, i: int, j: int) -> str:
        """The text without the words i to j and what stands after them."""
        rest = self.text[self.start[j + 1]:]
        return self.text[: self.start[i]] + (upper_first(rest) if self.text[self.start[i]].isupper() else rest)


def _is_restart(w: _Words, i: int, k: int) -> bool:
    """The k words from i on are said twice. Was that a new start, or was it meant ("come on, come on", "if I can, I can help")?"""
    said, last = w.low[i: i + k], w.low[i + k - 1]
    after = i + 2 * k
    if after >= len(w.low) or not (w.runs(i, i + k - 1) and w.runs(i + k, after - 1)):
        return False
    nothing = said[-1] == "no" and said[0] in ("there's", "there", "it's", "has", "have", "is")  # "there's no, there's no sign"
    if is_number(said[0]) or sum(map(is_number, said)) * 3 > k or {"no", "yes"} & set(said) and not nothing:
        return False
    if " ".join(said) in ("i told you", "i love you", "i swear") or all(w.text[w.start[x]].isupper() for x in range(i, i + k)):
        return False  # said twice on purpose; "New York, New York is a big city"
    hanging = nothing or last in _HANGING | {"just", "really", "probably"} and said[0] in _SUBJECTS | AUXILIARIES or last in _HANGING | {"is", "was", "are"} or said[0] in ("what", "where", "how") and last in ("you", "it")
    if said[0] in _CALLS and not hanging and last not in PREPOSITIONS:
        return False
    if not (w.gap(after - 1).isspace() or hanging and w.paused(after - 1)):
        return False
    before = w.text[: w.start[i]]
    subject = said[0] in DETERMINERS and i > 1  # "a red one and the blue one, the blue one with ..."
    starts = not before.strip() or before.rstrip()[-1] in ".!?\n,;:" or w.low[i - 1] in _OPENERS and not (
        subject and w.low[i - 1] == "and" and w.gap(i - 2).isspace()) or subject and w.low[i - 1] in _INTRODUCES
    gap = w.gap(i + k - 1)
    if gap.isspace():
        if two_clauses(before):
            return False  # "if you want to do it do it now"
        opens = not before.strip() or before.rstrip()[-1] in ".!?\n"
        if k <= 4 and all(x in _SMALL for x in said):
            return not (said[0] in AUXILIARIES | MODALS and not opens or said[0] in ("if", "when", "what", "how"))
        return k >= 3 and len(set(said)) == k and starts and (k >= 4 or last in _HANGING or last in ("is", "was", "are"))
    if gap.strip() == ".":
        return starts and hanging
    if not w.paused(i + k - 1):
        return False
    if said[0] in VERBS and last in ("me", "it", "him", "her", "them", "us") and not two_clauses(before):
        return True  # "could you send me, send me the address?"
    return starts or not two_clauses(before) and (hanging or last in PREPOSITIONS | AUXILIARIES | MODALS)


def drop_repeats(text: str) -> str:
    """ "The thing is, the thing is that we" -> "The thing is that we". The same words twice in a row, then more."""
    w, i = _Words(text), 0
    while i < len(w.low):
        for k in range(min(9, (len(w.low) - i) // 2), 1, -1):
            if w.low[i] == w.low[i + k] and w.low[i: i + k] == w.low[i + k: i + 2 * k] and _is_restart(w, i, k):
                w = _Words(w.without(i, i + k - 1))
                break
        else:
            i += 1
    return w.text


def _new_start(w: _Words, j: int) -> int | None:
    """The first word of a start that was given up at the pause after word j, or None."""
    low, last, new = w.low, w.low[j], j + 1
    if new + 4 > len(low) or not w.runs(new, new + 2) or last not in _HANGING | PREPOSITIONS | {"you", "it"}:
        return None  # "the, I don't know, the blue one", "the man to whom I, to my shame, lied"
    begin = j
    while begin and w.gap(begin - 1).isspace():
        begin -= 1
    n = j - begin + 1
    if any(ch.isdigit() for ch in w.text[w.start[begin]: w.end[j]]) or low[new] in _SUBJECTS and low[new + 1] in _SEARCHING:
        return None
    asks = AUXILIARIES | MODALS
    if n == 2 and low[begin] in asks and low[j] in _SUBJECTS | {"you", "it"} and low[new] in asks and low[new + 1] in _SUBJECTS | {"you", "it"}:
        return begin  # "Do you, have you heard back from them?"
    if last in _ARTICLES:  # "Can you open the, can you check the door?"
        i = next((i for i in range(j - 1, max(begin, j - 8) - 1, -1) if low[i] == low[new]), None)
        if i == begin == j - 1 and low[new] in ("so", "and", "but"):
            return i  # "So the, so basically the deal is off"
        if i is not None and low[new] not in CONJUNCTIONS | DETERMINERS and not CONJUNCTIONS & set(low[i + 1: j]):
            return i
    if last in _SUBJECTS and n > 1 and low[j - 1] == low[new] and low[new] not in ("and", "or", "but", "nor", "than", "as", "to"):
        return j - 1  # "what I, what we did"
    if (n > 3 and last in _ARTICLES | PREPOSITIONS and low[new: new + n][-1] == last and len(low) > new + n
            and sum(a != b for a, b in zip(low[begin: j + 1], low[new:])) == 1 and low[begin] == low[new]):
        return begin  # "The best way to, the easiest way to get there"
    if last in PREPOSITIONS | {"if", "when", "whether", "that", "because"} and 3 <= n <= 7 and w.runs(new, new + 3) and low[begin: begin + 2] == low[new: new + 2] and not (
            set(low[begin + (2 if low[begin] in AUXILIARIES | MODALS else 1): j]) & (CONJUNCTIONS | _SUBJECTS | {"what", "you", "it"})):
        return begin  # "We drove to, we drove all the way", "Let me know if, let me know when you are home"
    return None


def _restarts(sentence: str) -> str:
    """A start that was given up for another one: only what nobody could finish that way is taken out."""
    w, j = _Words(sentence), 0
    while j < len(w.low) - 1:
        i = _new_start(w, j) if w.paused(j) else None
        if i is None:
            j += 1
        else:
            w, j = _Words(w.without(i, j)), i
    return w.text


# ---------------------------------------------------------------- sentences without end
_SUBJECT = (r"(?:(?:i|he|she|we|they|it|there|you|nobody|everybody)(?:'\w+)? (?!(?:and|or)\b)[a-z']+|"
            r"(?:the|my|our|his|her|their) [a-z]+ (?:is|are|was|were|has|have|had|will|would|can|could|should|did|does|didn't|doesn't|won't|"
            r"can't|couldn't|wasn't|isn't|aren't|weren't|[a-z]{2,}(?:ed|es)|leaves|starts|said|says|wants|needs|came|went|got|took|told|made)\b)")
_JOINT = re.compile(rf"(?<!\band)(?<!\bbut),? (?=(?:and|but|so) (?:then |so |now |also )?{_SUBJECT})", re.IGNORECASE)
_NEEDS_MAIN = {"if", "when", "because", "while", "although", "since", "once", "after", "before", "unless", "until", "as", "whenever",
               "where", "what", "whether"}
_ENDLESS, _SIDE = 32, 10  # words


def _full_stops(sentence: str) -> str:
    """Full stops in a sentence that goes on and on: "... and then we ... and he ... so I ...". No word changes.

    Only where a whole clause starts, and only when there are at least three of them: a long sentence with
    one or two is a good sentence."""
    if len(sentence.split()) < _ENDLESS or plain(sentence.split()[0]) in _NEEDS_MAIN or sentence.rstrip()[-1:] == "?":
        return sentence
    joints = list(_JOINT.finditer(sentence))
    if len(joints) < 3:
        return sentence
    out, begin, clause = "", 0, 0
    for m in joints:
        # in "he said that ... and he ..." or "if ... and we ..." the second half belongs to the first
        open_words = {plain(x) for x in sentence[clause: m.start()].split()} & {"if", "when", "that", "whether", "because", "unless", "while"}
        still_open = open_words and not (open_words == {"that"} and re.match(r"(?:and )?so\b|but\b", sentence[m.end():], re.IGNORECASE))
        if (len(sentence[begin: m.start()].split()) >= _SIDE and len(sentence[m.end():].split()) >= _SIDE and not still_open):
            out += upper_first(sentence[begin: m.start()]) + ". "
            begin = m.end()
        clause = m.end()
    return out + upper_first(sentence[begin:]) if out else sentence


def tidy_rambling(text: str) -> str:
    lines = []
    for line in text.split("\n"):
        if re.match(r"\s*(?:[-*]|\d+[.)])\s", line) or not line.strip():
            lines.append(line)
            continue
        parts = sentences(line)
        done = [_certain(s, parts[i - 1] if i else "", i == len(parts) - 1) for i, s in enumerate(parts)]
        lines.append(" ".join(_full_stops(_restarts(s)) for s in done if s))
    return "\n".join(lines)
