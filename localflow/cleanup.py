"""Deterministic rules pass (~1 ms). It runs with and without the optional LLM.

Order:
  1. trailing "press enter" -> flag
  2. filler words / phrases
  3. spoken punctuation ("comma", "period", "new line", "at sign", ...): spoken.py
  4. clear self-corrections ("Tuesday, no, Wednesday", "scratch that"): corrections.py
  5. stutters ("the the")
  6. dictionary replacements (whole word, case-insensitive)
  7. snippets (whole-word trigger phrase -> expansion)
  8. spacing / capitalization tidy-up
  9. layout of lists, letters, e-mails and long speech: layout.py

Every step leaves the text alone when it is not sure: a filler or a missed list is a small flaw, a
changed or lost word is not.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from . import corrections, layout
from .jargon import correct_jargon
from .numerals import in_digits
from .rambling import drop_repeats, tidy_rambling
from .spoken import spoken_punctuation
from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, FUNCTION_WORDS, MODALS, MONTHS, PAST, PREPOSITIONS, PRONOUNS, TITLES, VERBS, WEEKDAYS, _set, is_abbreviation,
                    is_number, plain, sentence_ends, two_clauses, upper_first)

# Said twice in a row, these are always a stutter.
_NEVER_TWICE = {"the", "a", "an", "my", "your", "our", "their", "its", "his", "and", "or", "but", "because"}
# These may also end one clause and open the next, so the sentence decides (words.two_clauses). Any other repeated
# word may be meant ("a long, long day", "555 555 1234", "Duran Duran", "had had", "that that").
_SELDOM_TWICE = ({"to", "of", "for", "with", "from", "about", "into", "he", "she", "we", "they", "please"} | MODALS | AUXILIARIES
                 | {"want", "need", "think", "send", "get", "know", "make", "take", "tell", "call", "put", "see", "give", "let", "like",
                    "said", "went", "got"}) - {"had", "is", "do", "were", "never", "not"}
_STUTTERED_VERBS = {"want", "need", "think", "send", "get", "know", "make", "take", "tell", "call", "put", "see", "give", "let",
                    "like", "said", "went", "got", "please"}
_SUBJECTS = {"i", "you", "he", "she", "it", "we", "they", "who", "there", "to"}
# a pause between two of these is a stutter as well ("just, just roll it back"); "in, in his socks" may be meant
_ALWAYS_STUTTER = {"just", "every", "since", "nobody", "somebody", "everybody", "if", "maybe", "until", "honestly", "basically", "anyway"}
_GOES_ON = PRONOUNS | DETERMINERS | AUXILIARIES | {"yeah", "so", "what", "how", "when", "where", "did", "do", "can", "could", "would", "here's"}
# with a pause between them: words that nobody says twice for effect ("very, very", "never, never" and "no, no" are not here)
_PAUSED = _set("""
at for of with without to from about into between during against behind beside near above below across along toward after before than as
unless although though while whereas whether until since any every just also already usually probably normally generally possibly apparently
currently recently eventually originally actually basically honestly obviously hopefully certainly mostly mainly especially often sometimes
perhaps maybe needs wants has goes says looks works makes takes gets comes seems costs knows thinks means keeps then another something
someone somebody everyone everybody nobody anything anyone
""")
_AFTER_SUBJECT = _set("want need think know got said went took made put")
_PLACES = PREPOSITIONS | {"but"}
_BEFORE_SUBJECT = {"that", "because", "if", "when", "and", "but", "so", "while", "since"}
_SMALL_WORDS = _NEVER_TWICE | _SELDOM_TWICE | PRONOUNS | DETERMINERS | PREPOSITIONS


@dataclass
class CleanResult:
    text: str
    press_enter: bool = False
    snippet_fired: bool = False
    backtracks: int = 0
    list_fired: bool = False


def _phrase_re(phrase: str, flags=re.IGNORECASE) -> re.Pattern:
    """Whole-word regex for a (multi-word) phrase; tolerant of ASR punctuation between words."""
    words = [re.escape(w) for w in phrase.strip().split()]
    body = r"[\s,]+".join(words)
    return re.compile(rf"(?<![\w'])({body})(?![\w'])", flags)


def _lit(s: str):
    """Literal replacement callable (avoids re.sub escape processing of e.g. a backslash)."""
    return lambda m, _s=s: _s


# ---------------------------------------------------------------- steps
# "then you press enter" is part of a sentence, "sounds good, press enter" is an order
_NOT_AN_ORDER = PRONOUNS | MODALS | PREPOSITIONS | DETERMINERS | CONJUNCTIONS | {
    "then", "just", "please", "now", "say", "says", "said", "saying", "word", "words", "always", "only", "also", "simply",
    "people", "users", "called", "again", "let's"}
_KEYBOARD_VERBS = {"type", "click", "enter", "paste", "select", "press", "choose", "hit"}


def strip_press_enter(text: str, phrases: Iterable[str]) -> tuple[str, bool]:
    """A final "press enter" is an order, unless the sentence around it is about the key."""
    for ph in phrases:
        pat = re.compile(rf"[\s,]*(?<![\w])({_phrase_re(ph).pattern})[\s.!?]*$", re.IGNORECASE)
        m = pat.search(text)
        if not m:
            continue
        head = text[: m.start(1)].rstrip()
        set_off, head = head.endswith(","), head.rstrip(", ")
        if not head or head[-1] in ".!?\n":
            return head, True
        start = ([0] + [e for e in sentence_ends(head) if e < len(head)])[-1]
        words = [plain(w) for w in head[start:].split()]
        if words and not set_off and words[-1] in _NOT_AN_ORDER:
            continue
        if words and words[0] in _KEYBOARD_VERBS:
            continue
        if re.search(r"^\s*(?:when|if|until|before|after|once)\b" if set_off else
                     r"\b(?:not|don't|never|when|if|until|before|after|how|why)\b[\w' ]*$", head[start:], re.IGNORECASE):
            continue
        # "Can you check the logs press enter?": the question mark belongs to the question
        return head + ("?" if "?" in text[m.end(1):] else ""), True
    return text, False


def remove_fillers(text: str, fillers: Iterable[str], phrases: Iterable[str] = ()) -> str:
    fl = [f for f in fillers if f]
    if fl:
        alt = "|".join(re.escape(f) for f in sorted(fl, key=len, reverse=True))
        # ", uh," -> ""  |  "um, hello" -> "hello"  |  "great, um." -> "great."  |  "um42" -> "42"
        pat = re.compile(rf"(,[ \t]*)?(?<![\w'’(-])({alt})(?:(?<=[umUM])(?<![eE][rR])(?=\d)|(?![\w'’-])([,.!?]?))[ \t]*", re.IGNORECASE)
        shouted = text.isupper()
        # said again after a filler: "schedule, uh, schedule a call", "on the, um, on the table"
        again = re.compile(rf"(?<![\w'’-])([\w'’-]+(?:[ \t]+[\w'’-]+){{0,3}})((?:,?[ \t]+(?:{alt}),?|,[ \t]+(?:like|you know|i mean),)+)"
                           r"[ \t]+\1(?![\w'’-])", re.IGNORECASE)

        def once(m: re.Match) -> str:
            if any(is_number(w) or plain(w) in ("no", "yes", "bye", "know") for w in m.group(1).split()):
                return m.group(0)  # "555, uh, 555 1234"
            if not shouted and re.search(r"\b[A-Z]{2,}\b", m.group(2)):
                return m.group(0)  # "the ER the nurse works in"
            clause = re.split(r"[.!?\n]", m.string[: m.start()])[-1]
            if plain(m.group(1).split()[0]) in AUXILIARIES | {"did", "do", "does"} and re.search(r"(?i)\b(?:what|who|which|whatever|where|how)\b", clause):
                return m.group(0)  # "what he did, uh, did not help"
            return m.group(1)

        text = again.sub(once, text)

        def repl(m: re.Match) -> str:
            lead, word, trail = m.group(1), m.group(2), m.group(3) or ""
            before = text[: m.start()].rstrip()
            if text[m.end(2): m.end(2) + 1].isdigit():
                return (lead or "") if before else ""
            if len(word) > 1 and word.isupper() and not shouted:
                return m.group(0)  # "the ER doctor"
            if word[0].isupper() and not shouted and before and before[-1] not in ".!?,;:\n":
                return m.group(0)  # a name: "ask Um"
            if before.endswith(".") and plain(before.split()[-1]) in TITLES:
                return m.group(0)
            if not before:
                return ""  # "Um, hello" / "Hmm. Let me" -> "hello" / "Let me"
            if trail in (".", "!", "?"):
                return (trail if before[-1] not in ".!?" else "") + " "  # "great, um." -> "great."
            if lead and trail == ",":
                if re.match(r"(?:like|you know),", text[m.end():]):
                    return ", "  # another filler follows
                clause = re.split(r"[.!?,;\n]", before)[-1].split()
                follow = re.match(r"([\w'’]+)(,?)", text[m.end():])
                word_after = plain(follow.group(1)) if follow else ""
                again = clause and word_after and (word_after == plain(clause[0]) and len(clause) > 1
                                                   or word_after in ("no", "sorry", "wait") and follow.group(2))
                if again or _OPENING.search(before) or _between_items(text, m.start(), m.end()):  # "we might have to, uh, we might need to"
                    return ", "  # "Hi Karen, um, thanks"
                return " "  # "I think, uh, we" -> "I think we"
            return " " if lead is None else lead
        text = pat.sub(repl, text)
        # set off on both sides these two are fillers as well: "he said that, like, the parts are late"
        text = re.sub(r"(?<=\w)(?:,? like, you know,|, like,|, you know,(?: like,)?) (?=\w)", _drop_aside, text)
        # "he had like a really bad cold": nothing is compared after these verbs; "the rent is, I mean, higher"
        text = re.sub(r"(?i)\b((?:have|has|had|need|needs|needed|want|wants|wanted|got|bought|brought)),? like,? (?=(?:a|an|some|this \w+|these \w+)\b(?! (?:hole|dog)\b)[^,.]* )", r"\1 ", text)
        text = re.sub(r"(?i)\b(is|are|was|were|it's|be|been), i mean, (?=(\w+))",
                      lambda m: m.group(0) if m.group(2).lower() in AUXILIARIES | MODALS | DETERMINERS | PRONOUNS else m.group(1) + " ", text)
    for ph in phrases:
        if ph:
            text = _phrase_re(ph).sub("", text)
            text = re.sub(r"\s+,", ",", text)
    return text


_OPENING = re.compile(r"(?:^|[.!?]\s+)(?:(?:hi|hey|hello|dear)(?: [\w'.]+){0,3}|oh|yes|no|yeah|okay|ok|well|so|thanks|sorry|please)$",
                      re.IGNORECASE)


_SENSES = re.compile(r"(?:taste|smell|sound|look|feel|felt|seem|act|sing|talk|walk|run|smelt)(?:s|ed)?$", re.IGNORECASE)
_BE = {"is", "are", "was", "were", "am", "be", "been", "it's", "he's", "she's", "they're", "we're", "i'm", "that's"}
_COMPARED = {"me", "you", "him", "her", "them", "us", "this", "that", "who", "what", "how", "where", "when", "why", "whom", "everything"}


def _drop_aside(m: re.Match) -> str:
    """"he said that, like, the parts are late" -> "he said that the parts are late", but only if the words carry nothing:
    no comparison ("it sounded, like, thunder"), no second "know" ("you either know or, you know, you don't")."""
    text, said = m.string, m.group(0).lower()
    if re.search(r"(?:^|[.!?]\s+)(?:i mean|you know|like|so,? yeah)$", text[: m.start()], re.IGNORECASE):
        return m.group(0)  # both go together (rambling.py)
    before = re.search(r"([\w'’]+)$", text[: m.start()])
    before = plain(before.group(1)) if before else ""
    follow = re.match(r"\w[\w'’]*", text[m.end():]).group(0).lower()
    sentence = text[max(text.rfind(c, 0, m.start()) for c in ".!?\n") + 1: m.start()] + " " + re.split(r"[.!?\n]", text[m.end():])[0]
    others = re.sub(r"(?:^\s*|, )you know,", " ", sentence, flags=re.IGNORECASE)
    if "know" in said and re.search(r"\bkn[eo]w[sn]?\b", others, re.IGNORECASE) or follow in _COMPARED - {"you", "this", "that"}:
        return m.group(0)
    superlative = re.match(r"(?:really|so|super|totally|very|pretty)\b|the (?:best|worst|most|only|\w+est)\b", text[m.end():], re.IGNORECASE)
    if re.match(r",? like, you know,", said):
        if before in PRONOUNS:
            return m.group(0)  # "I like, you know, ..."
        return " " if superlative and before in _BE else " like "  # "they look like, you know, twins"
    if "like" in said:
        inserted = before not in _BE | PREPOSITIONS and re.match(r"[\w'’]+(?: [\w'’]+){0,2},(?! (?:you know|like),)", text[m.end():])  # "he knows, like, his brother, the way"
        verb = follow in MODALS | AUXILIARIES | {"just", "totally", "literally", "really", "completely", "actually"}  # "so I, like, couldn't hear"
        verb = verb or before in PRONOUNS and (follow in PAST or follow.endswith("ed")) or (  # "and then he, like, left", "can you, like, give me"
            follow in VERBS and re.search(r"(?i)\b(?:can|could|would|will|did|do) (?:you|we|i|they|he|she)$", text[: m.start()]))
        if (before in PRONOUNS and not verb or before == "like" or _SENSES.search(before) or follow in _COMPARED or inserted
                or before in _BE and follow in DETERMINERS and not re.search(r"\b(?:it|he|she|they|this|that) \w+$|'s$", text[: m.start()])):
            return m.group(0)
    return ", " if follow in ("but", "so", "which", "because", "and", "or") or follow == "not" and before not in _BE else " "


def _between_items(text: str, start: int, end: int) -> bool:
    """Is a filler at start..end between two items of a list ("milk, um, eggs, uh, and bread")?"""
    after = re.match(r"(?:and |or )?([\w' -]{1,30})(?:[,.]| and | or |$)", text[end:])
    before = re.search(r"([\w'-]+)$", text[:start])
    if not after or not before or plain(before.group(1)) in _SMALL_WORDS or re.search(r"ing$|^(?:is|are|was|were)$", before.group(1)):
        return False
    words = [plain(w) for w in after.group(1).split()]
    if any(w in PRONOUNS | AUXILIARIES | MODALS | CONJUNCTIONS for w in words):
        return False
    sentence = text[max(text.rfind(".", 0, start), 0): start]
    return "," in sentence or bool(re.search(r"\b(?:and|or)\b", text[end: end + 60])) or text[end - 2: end + 4] == ", and"


def _paused_stutter(w: str, before: str, rest: str) -> bool:
    """Is a word that is said again after a pause a stutter ("unless, unless it rains", "at, at 7")? `before` and `rest`
    are the text around the two words."""
    last = plain((re.search(r"([\w'’]+)$", before) or [""])[0])
    follow = re.match(r"[ \t]+([\w'’]+)", rest)
    follow = plain(follow.group(1)) if follow else ""
    if two_clauses(before) or follow in ("who", "which"):
        return False  # "what are you looking at, at this hour?"
    if w in ("on", "in"):  # "he put his coat on, on the way out" needs both
        return last in ("meet", "start", "leave", "open", "close", "arrive", "land", "due", "is", "are") and (
            follow in WEEKDAYS | MONTHS or is_number(follow))
    if w in ("after", "before") and last in _TIMES:
        return False  # "the day after, after lunch"
    if w == "with" and re.match(r"(?:[ \t]+[\w'’]+){1,3},", rest):
        return False
    if w.startswith(("some", "any", "every", "nobody")) and w not in ("any", "every"):
        return follow not in _PLACES and not re.match(r"(?:[ \t]+[\w'’]+){1,2}(?:[.,;!?]|$)", rest)  # "I heard something, something strange."
    if w in _PAUSED:
        return True
    if w in _AFTER_SUBJECT or w in PAST or w.endswith("ed"):
        return last in ("i", "he", "she", "we", "they", "nobody", "somebody", "everybody") and follow != "and"
    if w in MODALS - {"never", "not"}:  # "the package should, should arrive"
        return last not in PRONOUNS | DETERMINERS | CONJUNCTIONS and follow not in PRONOUNS and "?" not in re.split(r"[.!\n]", rest)[0] and before[-1:].isalpha()
    if last in MODALS | {"to"} and w in VERBS and last != "not":
        return follow in PREPOSITIONS | DETERMINERS | PRONOUNS | {"more", "some", "any"}  # "we need to order, order more paper"
    # "Our landlord, landlord is coming": the subject of the clause, and then its verb
    clause = re.split(r"[.!?;,\n]", before)[-1].split()
    return len(clause) == 1 and plain(clause[0]) in DETERMINERS and follow in AUXILIARIES | MODALS and w not in FUNCTION_WORDS


_TIMES = {"day", "night", "week", "month", "year", "morning", "evening", "hour", "minutes", "days", "weeks", "months", "years", "hours"}


def collapse_repeats(text: str) -> str:
    """Stutters: "the the" -> "the", "we should, we should go" -> "we should go"."""
    def one(m: re.Match) -> str:
        w = m.group(1).lower()
        before = m.string[: m.start()].rstrip()
        if m.group(2)[0].isupper() and not w.startswith("i'"):
            return m.group(0)
        if "'" in w and w in AUXILIARIES and not w.endswith("n't"):
            return m.group(1)  # "it's, it's not that I don't care": no clause ends with one of these
        if not before or before[-1] in ".!?\n" or w == "so" and before[-1] == ",":
            follow = (re.match(r"[ \t]+([\w'’]+)", m.string[m.end():]) or ["", ""])[1].lower()
            if w in ("so", "okay", "ok", "hey") and follow in _GOES_ON:
                return m.group(1)  # "So so the thing is", but "So, so many people"
        if w in ("this", "these", "those") and "," in m.group(0) and (not before or before[-1] in ".!?\n") and not re.match(
                r"[ \t]+(?:is|are|was|were|one|ones|has|have|will|can|i|you|we|he|she|they|it)\b", m.string[m.end():], re.IGNORECASE):
            return m.group(1)  # "This, this recipe calls for buttermilk"
        if w in ("when", "where", "that") and "," in m.group(0) and re.match(
                r"[ \t]+(?:[Ii]|he|she|we|they|you|it|the|my|our|your)\b", m.string[m.end():]):
            return m.group(1)  # "it trips when, when she runs the dryer"
        if "," in m.group(0):
            if _paused_stutter(w, before, m.string[m.end():]):
                return m.group(1)
            if w in PREPOSITIONS and not (w in ("on", "at", "in") and before[-1:].isdigit()):
                return m.group(0)
        if w in ("on", "at", "in") and re.search(r"\d$", before):
            return m.group(1)  # "we open at 7 on, on weekdays"
        if w in ("is", "was", "are") and "," in m.group(0):  # "the door is, is open", but "my question is, is it open?"
            follow = re.match(r"[ \t]+([\w'’]+)[^.!?\n]*(\??)", m.string[m.end():])
            fine = follow and not follow.group(2) and follow.group(1).islower() and follow.group(1) not in PRONOUNS | DETERMINERS
            happened = before.endswith(("ed", " want", " wants", " need", " needs"))  # "what happened was, was the truck ..."
            thing = re.search(r"(?:^|[.!?]\s)the (?:\w+ )?(?:thing|problem|point|truth|reason|trouble|idea|good news|bad news)\b[^.!?]*$", before, re.IGNORECASE)
            if thing and follow and follow.group(1) == "that":
                return m.group(1)  # "The thing I like about this job is, is that ..."
            return m.group(1) if fine and not two_clauses(before) or happened and not (follow and follow.group(2)) else m.group(0)
        if w in MODALS | AUXILIARIES | _STUTTERED_VERBS:
            # a stutter follows its subject ("we can can go") or opens a question ("can can you ..."). Everything else may be
            # a name or a thing: "Will will be there", "the will will be read", "Rose rose to her feet"
            subject = re.search(r"([\w'’]+)$", before)
            asks = (not before or before[-1] in ".!?,;:\n") and re.match(r"[ \t]+(?:you|we|i|he|she|they|it)\b", m.string[m.end():], re.IGNORECASE)
            if w == "may" or not asks and not (subject and plain(subject.group(1)) in _SUBJECTS and m.group(1).islower()):
                return m.group(0)
        if w.endswith("body") and re.match(r"[ \t]+(?:at|but|in|on|from|with)\b", m.string[m.end():]):
            return m.group(0)  # "nobody, nobody at all"
        if w in _NEVER_TWICE or w in _ALWAYS_STUTTER:
            return m.group(1)
        last = plain((re.search(r"([\w'’]+)$", before) or [""])[0])
        if w == "how" and "," in m.group(0) and before[-1:].isalnum() and re.match(r"[ \t]+(?!(?:is|are|was|were|do|did|does|to|i|you|we|he|she|they|it|can|could)\b)\w", m.string[m.end():]):
            return m.group(1)  # "he sees how, how serious this is"
        if w == "who":  # "this guy who, who kept calling"
            follow = plain((re.match(r"[ \t]+([\w'’]+)", m.string[m.end():]) or ["", ""])[1])
            return m.group(1) if "," in m.group(0) and before[-1:].isalnum() and follow not in AUXILIARIES | PRONOUNS | {"else"} else m.group(0)
        if w == "it":  # "that it, it only starts", but "if you do it, it works"
            return m.group(1) if last in _BEFORE_SUBJECT else m.group(0)
        # "I did, did I?", "we should, should it rain, stay home"
        paused = "," in m.group(0) and w not in ("to", "of", "for", "with", "from", "about", "into") and (
            w not in ("he", "she", "we", "they") or last in _BE)  # "it was he, he alone"
        small = w in _SELDOM_TWICE and not paused and not two_clauses(m.string[: m.start()])
        return m.group(1) if small else m.group(0)

    text = re.sub(r"\b([A-Za-z])-(?:\1-)+(?=\1\w)", lambda m: "", text, flags=re.IGNORECASE)  # "w-w-we have"
    text = re.sub(r"\b([A-Za-z])-(\1[a-z']+)\b", lambda m: m.group(2) if m.group(2).lower() in FUNCTION_WORDS else m.group(0), text, flags=re.IGNORECASE)
    text = drop_repeats(text)
    text = re.sub(r"\bI(?:,?[ \t]+I\b)+(?=[ \t]+[a-z'’]+(?![\w'’]*,))", "I", text)
    text = re.sub(r"\b([A-Za-z']{1,})(?:,?[ \t]+(\1)\b)+(?=[ \t]+\w)", one, text, flags=re.IGNORECASE)

    return drop_repeats(text)


def apply_dictionary(text: str, mapping: dict[str, str] | None) -> str:
    for wrong, right in (mapping or {}).items():
        if not wrong:
            continue
        text = _phrase_re(str(wrong)).sub(_lit(str(right)), text)
    return text


def apply_snippets(text: str, snippets: dict[str, str] | None) -> tuple[str, bool]:
    fired = False
    for trig, exp in (snippets or {}).items():
        if not trig:
            continue
        pat = _phrase_re(str(trig))
        # whole dictation is just the trigger (optionally with a trailing period)
        if re.fullmatch(rf"{pat.pattern}[.!?]?", text.strip(), re.IGNORECASE):
            return str(exp), True
        # several lines only at the end of a sentence that is no question: not in "My signature is hard to read" or "Where is my signature?"
        end = r"(?=\s*(?:[.!]|$))" if "\n" in str(exp) else ""
        new = re.sub(pat.pattern + end, _lit(str(exp)), text, flags=re.IGNORECASE)
        if new != text:
            fired = True
            text = re.sub(rf"({re.escape(str(exp))})\.\s*$", r"\1", new) if end else new
    return text, fired


def tidy(text: str, heard: str = "") -> str:
    """Spaces around punctuation, and capitals at the start of sentences. Dots inside words, numbers,
    addresses and abbreviations are never touched.

    `heard` is the text of the speech model. Where it wrote a small letter after a full stop itself, it
    knew an abbreviation that is not in our list, so that stays.
    """
    cased = bool(re.search(r"[A-Z]", heard))
    known = set(re.findall(r"(\S+[.!?]) +([a-z]\w*)", heard)) if cased else set()
    text = text.replace("\r", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # no space before punctuation; one space after
    text = re.sub(r" +([,;:!?\u2122)\]\u201d])(?![\w)(])", r"\1", text)
    text = re.sub(r"(?<=\d) +%", "%", text)
    text = re.sub(r" +\.(?![\w.])", ".", text)
    text = re.sub(r"([(\[\u201c]) +", r"\1", text)
    text = re.sub(r"(?<=[a-z])\$(?=\d)", " $", text)  # the speech model writes "by$2 million"
    # one mark where a removed word left two
    text = re.sub(r",(?:\s*,)+(?=\s|$)", ",", text)
    text = re.sub(r",\s*([.!?])(?=\s|$)", r"\1", text)
    text = re.sub(r"(?<!\.)([.!?])\s*,(?=\s|$)",
                  lambda m: m.group(0) if m.group(1) == "." and is_abbreviation(m.string, m.start()) else m.group(1), text)
    text = re.sub(r"\.(?: +\.)+(?=\s|$)", ".", text)
    text = re.sub(r"(?i)\b([ap]\.m\.)\.(?!\.)", r"\1", text)
    # capitals: start of text and line, after a sentence end (not after "..." or "p.m."), a lone "i"
    if not cased:
        text = re.sub(r"(?<![\w.])i(?=[' ,?!]|$)", "I", text)

    def capital(m: re.Match) -> str:
        end = m.start()
        if m.group(1)[0] == "." and (m.string[end - 1: end] == "." or is_abbreviation(m.string, end)):
            return m.group(0)
        before = re.search(r"\S+$", m.string[max(0, end - 40): end + 1])
        if known and before and (before.group(0), re.match(r"\w+", m.group(2)).group(0)) in known:
            return m.group(0)
        return m.group(1) + upper_first(m.group(2))

    text = re.sub(r"([.!?] +)([a-z][\w.@'’/\\-]*)", capital, text)
    text = re.sub(r"^[\s,;:]+", "", text)
    text = re.sub(r"(?m)^([a-z][\w.@'’/\\-]*)", lambda m: upper_first(m.group(1)), text)
    return "\n".join(ln.strip() for ln in text.split("\n")).strip()


# ---------------------------------------------------------------- entry points
def clean(text: str, cfg: dict[str, Any] | None = None, *, arrange: bool = True, app: str = "",
          line_breaks: bool = True, phone: bool = False) -> CleanResult:
    """Apply the rules pass. `cfg` is the `cleanup` section of config.yaml.

    `arrange=False` skips the layout of lists, letters and paragraphs, for a caller that still sends
    the text through the LLM and runs `finish` on the result. `app` is the title of the window the text
    goes to; `line_breaks=False` says that it cannot take line breaks, `phone` that it is an app on the phone.
    """
    cfg = cfg or {}
    text = (text or "").strip()
    if not text:
        return CleanResult("")
    if cfg.get("rules") is False:
        return CleanResult(text)

    heard = text
    text, press_enter = strip_press_enter(text, cfg.get("press_enter_phrases") or ["press enter"])
    if cfg.get("remove_fillers", True):
        text = remove_fillers(text, cfg.get("fillers") or [], cfg.get("filler_phrases") or [])
    if cfg.get("spoken_punctuation", True):
        text = spoken_punctuation(text)
    n_bt = 0
    if cfg.get("collapse_repeats", True):
        text = collapse_repeats(text)
    if cfg.get("backtrack", True):
        strong = cfg.get("backtrack_strong")
        text, n_bt = corrections.correct(text, ["scratch that"] if strong is None else strong, cfg.get("backtrack_weak") or [])
    if cfg.get("remove_fillers", True):
        text = tidy_rambling(text)  # after the corrections: "Monday. I mean, Tuesday."
    text = in_digits(text)
    text = correct_jargon(text, cfg.get("dictionary") or ())  # the user's own dictionary comes last and wins
    text = apply_dictionary(text, cfg.get("dictionary"))
    text, fired = apply_snippets(text, cfg.get("snippets"))
    text = tidy(text, heard)
    list_fired = False
    if arrange and not fired:
        text, list_fired = finish(text, cfg, app=app, line_breaks=line_breaks, phone=phone)
    return CleanResult(text, press_enter=press_enter, snippet_fired=fired, backtracks=n_bt, list_fired=list_fired)


def finish(text: str, cfg: dict[str, Any] | None = None, *, app: str = "", line_breaks: bool = True,
           phone: bool = False) -> tuple[str, bool]:
    """The layout step on its own. Returns (text, whether a list was made)."""
    cfg = cfg or {}
    if cfg.get("rules") is False:
        return text, False
    return layout.arrange(text, app=app, phone=phone, line_breaks=line_breaks, lists=bool(cfg.get("auto_lists", True)),
                          leadins=cfg.get("list_leadins"))


_CURLY = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u201a": "'", "\u201e": '"'})


def normalize_llm_text(text: str) -> str:
    """Straighten curly quotes/apostrophes (gemma emits them) and collapse 3+ newlines to 2."""
    text = (text or "").translate(_CURLY).replace("\r", "")
    return re.sub(r"\n{3,}", "\n\n", text)


def post_llm(text: str, cfg: dict[str, Any] | None, sent: str = "") -> str:
    """Cheap idempotent pass after the LLM: quote/newline normalisation, dictionary again, tidy.
    `sent` is the text the model was given."""
    cfg = cfg or {}
    return tidy(apply_dictionary(normalize_llm_text(text), cfg.get("dictionary")), sent)
