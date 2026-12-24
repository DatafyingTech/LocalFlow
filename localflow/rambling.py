"""Rambling speech: takes out what is certainly filler, judged by its place and the pauses around it.

"like", "you know", "I mean", "kind of" and "so yeah" are also ordinary words: a clause of their own ("if you
know, you know"), a comparison ("it was like really being there"), an answer ("I mean, I quit"), a hedge ("sort
of dark"). So they go only where the sentence is complete without them. When in doubt they stay: a filler that
stays costs little, a changed meaning costs a lot.
"""
from __future__ import annotations

import re

from .words import AUXILIARIES, CONJUNCTIONS, DETERMINERS, PRONOUNS, plain, sentences, upper_first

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
_OPENING = re.compile(rf"^(?P<fill>(?:(?:you know|i mean|like|so,? yeah)(?:,\s+|\s+(?=(?:you know|like|i mean),)))+)(?={_SPEAKER}\b|(?:my|our|the) \w)", re.IGNORECASE)
_AFTER_AND = re.compile(rf"\b(and|but|so|because)(,?)\s+(you know|like|i mean),\s+(?={_SPEAKER}\b|we\b)", re.IGNORECASE)
_ENDING = re.compile(r",\s+you know(?=\.$)", re.IGNORECASE)
_LIKE_VERY = re.compile(rf"\b(was|were|is|are|am|been|be|it's|he's|she's|they're|we're|i'm)\s+like\s+(?={_PREDICATE})", re.IGNORECASE)
_KIND_KIND = re.compile(r"(?<!\ba )(?<!\bone )(?<!\bwhat )(?<!\bthis )(?<!\bthat )\b(kind|sort) of,?\s+\1 of\b(?!\s*[.?!])", re.IGNORECASE)
_SAYING = re.compile(r"\b(?:said|says|say|asked|asks|word|words|called|quote)\b", re.IGNORECASE)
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
    lines = []
    for line in text.split("\n"):
        if re.match(r"\s*(?:[-*]|\d+[.)])\s", line) or not line.strip():
            lines.append(line)
            continue
        parts = sentences(line)
        done = [_certain(s, parts[i - 1] if i else "", i == len(parts) - 1) for i, s in enumerate(parts)]
        lines.append(" ".join(_full_stops(_restarts(s)) for s in done if s))
    return "\n".join(lines)
