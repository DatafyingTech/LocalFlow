"""Rambling speech: takes out what is certainly filler, judged by its place and the pauses around it.

"like", "you know", "I mean", "kind of" and "so yeah" are also ordinary words: a clause of their own ("if you
know, you know"), a comparison ("it was like really being there"), an answer ("I mean, I quit"), a hedge ("sort
of dark"). So they go only where the sentence is complete without them. When in doubt they stay: a filler that
stays costs little, a changed meaning costs a lot.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, FUNCTION_WORDS, MODALS, PREPOSITIONS, PAST, PRONOUNS, VERBS, is_number, plain, sentences, two_clauses,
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
_OPENERS = {"and", "but", "so", "well", "then", "now", "basically", "actually", "yeah", "okay", "anyway", "honestly", "maybe"}
_INTRODUCES = {"that", "because", "if", "when", "while", "since"}  # a clause follows, so "the server, the server ..." is its subject
_THINKS = {"think", "guess", "hope", "believe", "feel", "suppose", "thought"}
_CLAUSE_STARTS = {"if", "when", "while", "because", "after", "before", "once", "what", "where", "you"}
_SEARCHING = {"don't", "think", "guess", "mean", "forget", "forgot", "know", "can't", "wonder"}  # "the, I don't know, the blue one"
_CALLS = {"thank", "come", "stop", "look", "hurry", "go", "wait", "bye", "knock", "ha", "la"}  # "come on, come on"
_SMALL = (DETERMINERS | PREPOSITIONS | PRONOUNS | MODALS | AUXILIARIES | {"because", "if", "when", "what", "how", "so",
          "want", "think", "need", "know", "maybe", "just", "said", "guess"}) - {"over"}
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
    said, first, last, after = w.low[i: i + k], w.low[i], w.low[i + k - 1], i + 2 * k
    if after >= len(w.low) or not (w.runs(i, i + k - 1) and w.runs(i + k, after - 1)):
        return False
    before, gap, rest = w.text[: w.start[i]], w.gap(i + k - 1), w.gap(after - 1)
    opens = not before.strip() or before.rstrip()[-1] in ".!?\n"
    starts = opens or before.rstrip()[-1] in ",;:" or w.low[i - 1] in _OPENERS or first in DETERMINERS and w.low[i - 1] in _INTRODUCES
    hanging = (last in _HANGING | DETERMINERS | {"is", "was", "are"} or first in ("what", "where", "how") and last in ("you", "it")
               or k == 2 and first in _INTRODUCES | {"so", "until", "before", "after"} and last in _SUBJECTS | {"you", "it"}  # "when it, when it kicks on"
               or k == 3 and first in _INTRODUCES | {"so", "until"} and last in MODALS
               or last in ("just", "really", "probably") and first in _SUBJECTS | AUXILIARIES
               or last.endswith("n't") and first in _SUBJECTS or first == "who" and last in AUXILIARIES | MODALS
               or last == "no" and first in ("there's", "there", "it's", "has", "have", "is"))  # "there's no, there's no sign"
    if is_number(first) or sum(map(is_number, said)) * 3 > k or "yes" in said or "no" in said and said[:2] != ["no", "one"] and not hanging and (starts or first != "no"):
        return False
    if first == "don't" and k == 2 and w.paused(i + 1) and not hanging:
        return False  # "Don't cry, don't cry", he whispered
    if first in _CALLS and not hanging and last not in PREPOSITIONS or " ".join(said) in ("i told you", "i love you", "i swear"):
        return False
    if all(w.text[w.start[x]].isupper() for x in range(i, i + k)):
        return False  # "New York, New York is a big city"
    if first == "the" and re.fullmatch(r"more|less|fewer|better|bigger|longer|sooner|faster|older|higher", said[1]) and not hanging:
        return False  # "The more people come, the more people come back"
    if not rest.isspace() and not (w.paused(after - 1) and (
            hanging or k > 3 or opens and k > 2 and first in _CLAUSE_STARTS or w.low[after: after + k] == said)):
        return False
    if gap.isspace():
        if last in _ARTICLES and k < 5:
            return True  # "tell the tell the customer"
        if two_clauses(before):
            return False  # "if you want to do it do it now"
        if k <= 4 and all(x in _SMALL for x in said):
            return not (first in AUXILIARIES | MODALS and not opens or first in ("if", "when", "what", "how") and not (opens and k > 2))
        return k >= 3 and len(set(said)) == k and starts and (k >= 4 or hanging or opens)
    if gap.strip() == ".":
        return opens and (hanging or k > 2)
    if not w.paused(i + k - 1):
        return False
    # "a lot better, a lot better than last year"; but "the day we met, we met twice", "that is what I said, what I said was wrong"
    clause = first in _SUBJECTS | {"it", "you", "there", "what", "who", "how", "that"} or last in ("it", "you")
    if first in _SUBJECTS and last in MODALS - {"can", "will", "can't", "won't"} and i and w.low[i - 1] in _THINKS:
        return True  # "I think we should, we should probably call"
    if not (starts or hanging) and (first in DETERMINERS or first not in FUNCTION_WORDS) and w.low[after] not in (
            PREPOSITIONS | {"that", "who", "which", "than", "where", "when", "if", "because"}):
        return False  # "I'd rather have a small one, a small one is easier to clean"
    return starts or last in _ARTICLES or (first in VERBS | PAST or first.endswith("ed")) and last in PREPOSITIONS or not two_clauses(before) and (hanging or not clause)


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
    if new + 4 > len(low) or not w.runs(new, new + 2):
        return None  # "the, I don't know, the blue one", "the man to whom I, to my shame, lied"
    begin = j
    while begin and w.gap(begin - 1).isspace():
        begin -= 1
    if last == "a" and j > begin and w.text[w.start[j]: w.end[j]] == "A":
        return None  # a letter: "Vitamin A, vitamin B and vitamin C"
    old, n, asks = low[begin: new], new - begin, AUXILIARIES | MODALS
    if begin == 0 and " ".join(old) in _PLANS and low[new] in _SUBJECTS and low[new + 1] not in _EXCUSES:
        return begin  # "I was going to, I think we should order pizza"
    if 2 < n < 8 and w.runs(new, new + 3) and any(low[new + k: new + k + n] == old for k in (1, 2, 3)):
        return begin  # "We should tell the, I think we should tell the client"
    if any(ch.isdigit() for ch in w.text[w.start[begin]: w.end[j]]) or low[new] in _SUBJECTS and low[new + 1] in _SEARCHING and (
            low[new: new + 2] != old[:2] and (low[new + 1] != "don't" or low[new + 2] in _SEARCHING | {"remember"})):
        return None
    same = 0
    while same < n and new + same < len(low) and old[same] == low[new + same]:
        same += 1
    you = _SUBJECTS | {"you", "it"}
    if n == 3 and same >= 2 and old[0] in ("where", "when", "what", "how", "why", "who") and old[1] in asks | {"did", "do", "does"} and last in you:
        return begin  # "Where did you, where did we park?"
    if n == 2 and old[0] == low[new] == "there" and last in _BE and low[new + 1] in _BE and w.runs(new, new + 3):
        return begin  # "There is, there are three boxes left"
    if n == 3 and same == 2 and old[0] in asks and old[1] in you and last in VERBS and low[new + 2] in VERBS and w.runs(new, new + 3):
        return begin  # "Can you send, can you forward me the contract?"
    if n > 2 and same == n - 1 and w.runs(new, new + n) and (
            low[new + n - 1] in (last + "ed", last + "d", last + "s") or last in {"does", "do", "did"} and low[new + n - 1] in {"does", "do", "did"}
            or n == 3 and old[0] in _SUBJECTS and {last, low[new + 2]} <= {"me", "us", "him", "her", "them", "you"}):
        return begin  # "The kids want, the kids wanted to stay", "What time does, what time do", "He told me, he told us that"
    if last == "to" and n > 2 and old[0].split("'")[0] == low[new] in _SUBJECTS and low[new + 1] in asks and low[new + 2: new + 4] == old[-2:]:
        return begin  # "We're going to, we were going to paint"
    if n > 1 and same < n and "'" in "".join(low[begin: new + n + 2]):
        long = _spelled_out(old)
        if len(long) > 2 and _spelled_out(low[new: new + n + 2])[: len(long)] == long:
            return begin  # "The report isn't, the report is not finished", "I would love to, I'd love to help"
    if n > 1 and low[new] == old[0] and _with_one_more(old, low[new: new + n + 1]):
        return begin  # "I ordered, I already ordered the paint"
    if n > 2 and same == n - 1 and w.runs(new, new + n) and (last in _HOW_MANY or is_number(last) and is_number(low[new + n - 1])):
        return begin  # "We don't have any, we don't have enough chairs", "There are three, there are four boxes"
    if n > 2 and same == n - 1 and last in _MUSING and low[new + n - 1] in _MUSING:
        return begin  # "I was thinking, I was wondering if ..."
    if n == 3 and last == "to" and old[0] == low[new] and {old[1], low[new + 1]} <= _WISHES and low[new + 2] == "to" and w.runs(new, new + 3):
        return begin  # "I'd like to, I'd love to help"
    if n == 2 and begin == 0 and old[0] in DETERMINERS and same == 1 and w.runs(new, new + 3) and re.match(r"'s?$|-", low[new + 1].removeprefix(last)):
        return begin  # "My sister, my sister-in-law is bringing it", "The contractor, the contractor's crew starts at 7"
    if n > 2 and same == n - 1 and low[new + n - 1].startswith(last + "'"):
        return begin  # "Let me know when you, let me know when you're on your way"
    if n == 3 and old[0] in asks and old[1] in you and last in _TAKES_MORE and low[new] in asks and low[new + 1] in you and w.runs(new, new + 3):
        return begin  # "Do you want, would you like some tea?"
    if n == 3 and old[0] in _ARTICLES and old[0] == low[new] and last in PREPOSITIONS and low[new + 2] == last and w.runs(new, new + 3):
        return begin  # "The guy from, the woman from the bank"
    if n == 2 and old[0] in asks and last in you | {"there"} and low[new] in asks and low[new + 1] in you | {"this", "that", "there", "the"}:
        return begin  # "Do you, have you heard back from them?"
    if 1 < n < 4 and w.runs(new, new + 3) and old[0] in asks and old[1] in you and last in you | {"still", "maybe", "just"} and low[new] in (
            _SUBJECTS | {"i'd", "i'll", "i'm", "what", "when", "where", "how", "why", "do", "can", "could", "is", "are"}):
        return begin  # "Can we, I'd like to move it", "Are we still, what time are we meeting?"
    if n == 2 and old[0] == low[new] in _SUBJECTS and w.runs(new, new + 3) and low[new + 2] not in ("and", "or") and (
            (last, low[new + 1]) in _SOFTER or _slip(last, low[new + 1])):
        return begin  # "We can, we could always rent one", "I bought, I brought the drill back"
    if n > 2 and same >= n - 1 - (same < n - 1) and w.runs(new, new + n) and len(low) > new + n and sum(a != b for a, b in zip(old, low[new:])) == 1:
        a, b = next((a, b) for a, b in zip(old, low[new:]) if a != b)
        if old[0] == low[new] and ((a, b) in _SOFTER or (a, b) in _WEAKER and n > 3):
            return begin  # "You can take, you could take the early train", "I think we should, I think we could ask"
    if n == 3 and old[0] in ("if", "when") and same == 2 and w.runs(new, new + 3) and last in _TAKES_MORE:
        return begin  # "If you get, if you have time"
    if n == 3 and begin == 0 and old[0] in _SUBJECTS and old[1] in MODALS and last in ("probably", "maybe", "just", "really", "also") and low[new] in (
            _SUBJECTS | {"let's", "i'll", "i'd"}):
        return begin  # "We should probably, let's just ask the neighbors"
    if n > 2 and same == 1 and old[0] in _ARTICLES and last in _BE and low[new + n - 1] in _BE and old[2:-1] == low[new + 2: new + n - 1] and (
            old[1] + "s" == low[new + 1] or low[new + 1] + "s" == old[1]):
        return begin  # "The report is, the reports are in the folder"
    if n == 2 and low[new] == "let's" and old[0] in ("we'll", "we") and last == low[new + 1]:
        return begin  # "We'll leave, let's leave it up"
    if last in _ARTICLES:
        if n > 1 and old[-2] in PREPOSITIONS and low[new] in PREPOSITIONS and low[new + 1] in DETERMINERS:
            return j - 1  # "on the, in the second drawer"
        i = next((i for i in range(j - 1, max(begin, j - 8) - 1, -1) if low[i] == low[new]), None)
        if i == begin == j - 1 and low[new] in ("so", "and", "but"):
            return i  # "So the, so basically the deal is off"
        if i is not None and low[new] not in CONJUNCTIONS | DETERMINERS and not CONJUNCTIONS & set(low[i + 1: j]):
            return i  # "Can you open the, can you check the door?"
    if last in _SUBJECTS and n > 1 and old[-2] == low[new] and low[new] not in ("and", "or", "but", "nor", "than", "as", "to"):
        return j - 1  # "what I, what we did"
    again = low[new: new + n + 1]
    if n > 3 and last in _ARTICLES | PREPOSITIONS and again[:-1][-1:] == [last] and old[0] == low[new] and sum(
            a != b for a, b in zip(old, again)) == 1:
        return begin  # "The best way to, the easiest way to get there"
    if n > 2 and same == n - 1 and len(again) > n and again[n] == last and (old[-2] in ("a", "an") or old[0] in _ARTICLES or old[0].endswith("'s")):
        return begin  # "It's a nice, it's a really nice one", "The choir starts, the choir practice starts at 6"
    if n == 2 and old[0] in DETERMINERS and low[new] in ("my", "your", "our", "his", "her", "their") and last == low[new + 1] and w.runs(new, new + 3) and (
            low[new + 2] not in ("and", "or")):
        return begin  # "The class, my class is reading", but not "Her car, his car and my car"
    if n > 2 and same == n - 1 and last in ("is", "was", "are", "has", "wants", "needs") and (old[0] in _ARTICLES or old[0].endswith("'s")):
        return begin  # "The wifi is, the wifi keeps dropping"
    if last in PREPOSITIONS | {"if", "when", "whether", "that", "because"} and 3 <= n <= 7 and w.runs(new, new + 3) and same >= 2 and not (
            set(old[2 if old[0] in asks else 1: -1]) & (CONJUNCTIONS | _SUBJECTS | {"what", "you", "it"})):
        return begin  # "We drove to, we drove all the way", "Let me know if, let me know when you are home"
    return None


def _said_again(w: _Words, j: int) -> int:
    """ "The Hendersons want to look at, they want to look at the house": how many words after the pause go."""
    if w.low[j + 1] not in ("he", "she", "they", "it", "he's", "she's", "they're", "it's"):
        return 0
    for m in range(min(7, j, len(w.low) - j - 3), 1, -1):
        said = w.low[j + 2: j + 2 + m]
        if w.low[j - m + 1: j + 1] == said and w.runs(j - m, j) and w.runs(j + 1, j + 2 + m) and (said[-1] in PREPOSITIONS or m > 3):
            return m + 1
    return 0


_SOFTER = {("can", "could"), ("will", "would"), ("may", "might"), ("should", "could"), ("was", "is"), ("is", "was"), ("were", "are"), ("are", "were"),
           ("didn't", "don't"), ("don't", "didn't"), ("doesn't", "didn't"), ("isn't", "wasn't"), ("has", "had"), ("had", "has"), ("had", "have")}
_WEAKER = {("should", "might"), ("must", "should"), ("can", "should"), ("could", "should"), ("would", "could"), ("could", "might")}
_BE = {"is", "are", "was", "were"}
_TAKES_MORE = {"get", "have", "want", "need", "take", "make", "find"}


_HOW_MANY = {"any", "some", "many", "much", "enough", "several", "no", "every", "each"}
_WISHES = {"like", "love", "want", "need", "have", "prefer", "hate"}
_MUSING = {"thinking", "wondering", "hoping", "going", "trying", "saying", "looking", "planning", "wanting"}
_BETWEEN = {"already", "ever", "just", "actually", "probably", "exactly", "only", "finally", "recently", "please", "maybe", "almost", "nearly"}  # not "still" or "always": "she loves him, she still loves him"
_LONG = {"n't": "not", "'d": "would", "'ll": "will", "'re": "are", "'m": "am", "'ve": "have", "'s": "is"}


def _spelled_out(words: list[str]) -> list[str]:
    """["isn't"] -> ["is", "not"]"""
    out: list[str] = []
    for x in words:
        end = next((e for e in _LONG if x.endswith(e) and len(x) > len(e)), None)
        out += [{"wo": "will", "ca": "can"}.get(x[: -len(end)], x[: -len(end)]), _LONG[end]] if end else [x]
    return out


def _with_one_more(old: list[str], new: list[str]) -> bool:
    """Is `new` the same words with one adverb more ("I ordered", "I already ordered")?"""
    k = next((k for k, (a, b) in enumerate(zip(old, new)) if a != b), None)
    return k is not None and new[k] in _BETWEEN and new[:k] + new[k + 1:] == old


def _slip(a: str, b: str) -> bool:
    """Two words of nearly the same sound, the first a slip of the tongue: "bought", "brought"."""
    return min(len(a), len(b)) > 4 and a != b and a[0] == b[0] and a[-1] == b[-1] and SequenceMatcher(None, a, b).ratio() > 0.85


_PLANS = {"i was going to", "i was gonna", "we were going to", "we were gonna", "i was about to", "i wanted to"}
_EXCUSES = {"just", "forgot", "didn't", "couldn't", "never", "got", "had", "really", "still", "swear", "promise"}


def _restarts(sentence: str) -> str:
    """A start that was given up for another one: only what nobody could finish that way is taken out."""
    w, j = _Words(sentence), 0
    while j < len(w.low) - 1:
        i = _new_start(w, j) if w.paused(j) else None
        again = _said_again(w, j) if i is None and w.paused(j) else 0
        if again:
            w = _Words(w.text[: w.end[j]] + w.text[w.end[j + again]:])
        elif i is None:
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
