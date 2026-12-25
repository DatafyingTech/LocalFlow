"""Spoken punctuation and symbols: "comma", "question mark", "new paragraph", "at sign", ...

Most of these are also ordinary words ("the dash on my car", "the loan period", "a new line of
products"), so each one is judged by the words around it. In doubt it stays a word.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .words import AUXILIARIES, DETERMINERS, FUNCTION_WORDS, LOOSE_DETERMINERS, MODALS, ORDINALS, PREPOSITIONS, PRONOUNS, VERBS, is_abbreviation, is_number, plain

# (phrase, symbol, mode). The mode is the spacing around the symbol:
#   punct   attach to previous word, space after      ("hello comma world" -> "hello, world")
#   newline replace with line break(s)
#   prev    attach to previous word                    ("fifty percent sign" -> "fifty%")
#   next    attach to next word                        ("hashtag win" -> "#win")
#   join    no spaces either side                      ("and slash or" -> "and/or")
#   spaced  spaces both sides                          ("a dash b" -> "a - b")
SPOKEN_PUNCT: list[tuple[str, str, str]] = [
    ("start a new paragraph", "\n\n", "newline"),
    ("new paragraph", "\n\n", "newline"),
    ("next paragraph", "\n\n", "newline"),
    ("new line", "\n", "newline"),
    ("next line", "\n", "newline"),
    ("line break", "\n", "newline"),
    ("question mark", "?", "punct"),
    ("exclamation point", "!", "punct"),
    ("exclamation mark", "!", "punct"),
    ("full stop", ".", "punct"),
    ("period", ".", "punct"),
    ("comma", ",", "punct"),
    ("semicolon", ";", "punct"),
    ("semi colon", ";", "punct"),
    ("colon", ":", "punct"),
    ("ellipsis", "...", "punct"),
    ("dot dot dot", "...", "punct"),
    ("em dash", "\u2014", "spaced"),
    ("en dash", "\u2013", "spaced"),
    ("hyphen", "-", "join"),
    ("dash", "-", "spaced"),
    ("open quote", '"', "next"),
    ("close quote", '"', "prev"),
    ("end quote", '"', "prev"),
    ("open paren", "(", "next"),
    ("open parenthesis", "(", "next"),
    ("close paren", ")", "prev"),
    ("close parenthesis", ")", "prev"),
    ("open bracket", "[", "next"),
    ("close bracket", "]", "prev"),
    ("ampersand", "&", "spaced"),
    ("percent sign", "%", "prev"),
    ("at sign", "@", "join"),
    ("at symbol", "@", "join"),
    ("hashtag", "#", "next"),
    ("hash sign", "#", "next"),
    ("pound sign", "#", "next"),
    ("dollar sign", "$", "next"),
    ("asterisk", "*", "spaced"),
    ("plus sign", "+", "spaced"),
    ("equals sign", "=", "spaced"),
    ("forward slash", "/", "join"),
    ("slash", "/", "join"),
    ("backslash", "\\", "join"),
    ("underscore", "_", "join"),
    ("trademark", "\u2122", "prev"),
]
_BY_PHRASE = {p: (s, m) for p, s, m in SPOKEN_PUNCT}
_ALL = re.compile(
    r"(?<![\w'’-])(?:" + "|".join(r"[ \t]+".join(p.split()) for p, _, _ in sorted(SPOKEN_PUNCT, key=lambda x: -len(x[0])))
    + r")(?![\w'’-])", re.IGNORECASE)

_ABOUT_THE_WORD = {"word", "words", "say", "says", "saying", "letter", "symbol", "character", "insert", "missing", "extra",
                   "oxford", "serial", "inverted", "trailing", "leading", "double", "optional", "without"}
_THING_AFTER = {"key", "keys", "button", "symbol", "symbols", "character", "characters", "separator", "separators", "escapes"}
_ADJECTIVES = {"long", "short", "brief", "same", "entire", "whole", "certain", "specific", "given", "initial", "early", "late",
               "longer", "shorter", "difficult", "busy", "quiet", "dry", "first", "second", "third", "last", "next", "previous",
               "other", "final", "only", "single", "limited", "extended", "new", "old", "little", "small", "big", "red", "thin",
               "rough", "tough", "hard", "good", "bad", "great", "dark", "slow", "fast", "free", "strange", "weird", "crazy", "heavy", "light",
               "happy", "sad", "lean", "warm", "cold", "hot", "mild", "wild", "calm", "tense", "lonely", "scary", "easy", "healthy", "swollen",
               "deep", "wide", "narrow", "sharp", "tiny", "huge", "nice", "simple", "sudden", "modern", "ancient", "recent", "rainy", "stormy",
               "sunny", "chaotic", "hectic", "romantic", "classic", "historic", "intense", "stable", "bleak", "golden", "awkward", "uncertain",
               "decent", "fine", "perfect", "boring", "exciting", "trying", "challenging", "frustrating", "confusing", "amazing", "interesting",
               "wavy", "crooked", "stray", "missing", "wrong", "right", "mad",
               "worst", "best", "better", "worse", "similar", "particular", "different", "common", "popular", "unique", "special", "important", "clear", "plain", "random", "funny", "ugly"}
_HOW_MUCH = {"very", "really", "pretty", "quite", "rather", "so", "such", "most", "more", "extremely", "truly", "fairly", "incredibly"}
_LIKE_ADJECTIVES = re.compile(r"\w{2,}(?:ful|ous|less|ish)|\w{3,}(?:[nitr]al|tive|sive)|\w{4,}ed", re.IGNORECASE)
_BUT_NOUNS = {"hospital", "animal", "terminal", "manual", "journal", "material", "capital", "rental", "festival", "arrival", "trial", "tutorial",
              "memorial", "referral", "approval", "removal", "signal", "handful", "spoonful", "mouthful", "detective", "executive", "representative",
              "relative", "native", "motive", "hundred", "finish", "publish", "rubbish", "radish", "fetal", "metal", "petal", "portal", "total",
              "initiative", "alternative", "perspective", "incentive", "adhesive", "original", "criminal", "professional", "final", "canal"}
_PERIOD_OF = {"trial", "grace", "notice", "waiting", "pay", "rental", "billing", "probation", "probationary", "transition",
              "holiday", "loan", "cooling", "cooldown", "payback", "warranty", "growth", "reporting", "incubation", "blackout",
              "vesting", "retention", "contract", "enrollment", "refund", "return", "booking", "accounting", "time", "class",
              "lunch", "adjustment", "evaluation", "observation", "recovery", "repayment", "contribution", "menstrual"}
_UNITS = {"second", "minute", "hour", "day", "week", "month", "quarter", "year"}
_PERIOD_NEXT = {"of", "between", "from", "during", "when", "where", "is", "was", "has", "had", "ended", "ends", "end", "starts",
                "started", "begins", "began", "covers", "runs", "lasts", "lasted", "piece", "pieces", "drama", "costume", "pain",
                "pains", "cramps", "tracker", "will", "expires", "expired", "or"}
_WORD_USES: dict[str, tuple[set[str], set[str]]] = {  # phrase: (words before, words after) that make it an ordinary word
    "comma": (set(), {"separated", "delimited", "splice", "splices"}),
    "colon": ({"transverse", "sigmoid", "ascending", "descending", "irritable"},
              {"cancer", "cleanse", "surgery", "polyp", "polyps", "infection", "screening", "health", "issues", "problems"}),
    "dash": ({"to", "meter", "yard", "mad", "quick", "let's"} | MODALS | PRONOUNS,
             {"of", "cam", "cams", "board", "boards", "light", "lights", "out", "off", "through", "across"}),
    "hyphen": (set(), {"between", "in"}),
    "slash": ({"to"} | MODALS | PRONOUNS, {"the", "prices", "price", "costs", "our", "their", "his", "her", "its", "marks",
                                           "budgets", "commands", "command", "spending"}),
    "underscore": ({"to"} | MODALS | PRONOUNS, {"the", "how", "that", "why", "our", "this", "these", "its", "their", "his",
                                                "her", "my", "as"}),
    "trademark": (set(), {"law", "laws", "infringement", "office", "application", "registration", "attorney", "dispute", "claim",
                          "filing", "search", "lawyer", "and", "is", "was", "for", "in", "on"}),
    "ellipsis": (set(), {"is", "in"}),
}
# "it's a hundred percent sign here please", "look at sign 12": here the sign is not a symbol
_SIGN_NEXT = {"here", "there", "the", "this", "that", "these", "those", "a", "an", "your", "my", "his", "her", "our", "their", "it",
              "them", "up", "below", "above", "after", "language", "post", "posts", "number", "maker", "shop", "please"}
# these open a sentence only as words ("Period costumes are ...", "Hyphen or no hyphen, ...")
_NEVER_FIRST = {"period", "full stop", "comma", "colon", "semicolon", "semi colon", "hyphen", "asterisk", "ampersand", "ellipsis",
                "dot dot dot", "trademark", "underscore", "slash", "backslash", "plus sign", "equals sign", "percent sign"}
_FILE = (r"(?:txt|pdf|docx?|xlsx?|pptx?|csv|json|xml|ya?ml|ini|log|md|exe|msi|zip|png|jpe?g|gif|svg|mp3|mp4|wav|py|js|ts|css|html?|sql|"
         r"ps1|bat|cmd|sh|dll|iso|bak|env|tsx|jsx|vue|rb|java|kt|cpp|cs|php|toml|conf|cfg|mov|webp|heic|bmp|tar|gz|rar|apk|dmg|ipynb)")
_LINE_NEXT = {"of", "item", "items", "manager", "cook", "is", "was", "are", "has", "will", "should", "needs", "says", "talks",
              "covers", "explains", "describes", "starts", "begins", "ends", "looks", "reads"}
_DOMAIN = r"(?:com|org|net|edu|gov|io|co|ai|app|dev|us|uk|ca|de|tech|info|biz)"


@dataclass
class _Hit:
    start: int
    end: int
    phrase: str
    symbol: str
    mode: str


def _before(text: str, pos: int, n: int = 4) -> list[str]:
    """Up to n words directly before `pos`, nearest first, with no punctuation in between."""
    m = re.search(r"((?:[\w'’.-]+[ \t]+)*)$", text[max(0, pos - 120):pos])
    words = [w for w in (m.group(1).split() if m else [])]
    out: list[str] = []
    for w in reversed(words):
        if w[-1] in ".-" and not is_abbreviation(w, len(w) - 1):
            break
        out.append(w)
        if len(out) == n:
            break
    return out


def _is_adjective(word: str) -> bool:
    return word in _ADJECTIVES or bool(_LIKE_ADJECTIVES.fullmatch(word)) and word not in _BUT_NOUNS


def _in_noun_phrase(prev: list[str]) -> bool:
    """ "a very rough", nearest word first: an article, and nothing but adjectives since. Not "the dog was scared"."""
    for w in prev[1:4]:
        if w in DETERMINERS:
            return True
        if not (_is_adjective(w) or w in _HOW_MUCH):
            return False
    return False


def _is_command(text: str, h: _Hit, next_starts: int | None, prev_ends: int | None) -> bool:
    prev = [plain(w) for w in _before(text, h.start)]
    p1, p2 = (prev + ["", ""])[:2]
    m = re.match(r"[ \t]+([\w'’-]+)", text[h.end:])
    nxt_raw = m.group(1) if m else ""
    nxt = plain(nxt_raw)
    rest = text[h.end:]
    another = next_starts is not None and not re.search(r"\w", text[h.end: next_starts])
    ends_here = another or not re.search(r"\w", rest) or bool(re.match(r"[ \t]*[.!?\n]", rest))
    if prev_ends is not None and not re.search(r"\w", text[prev_ends: h.start]):
        return True  # right after another spoken mark
    before_it = text[: h.start].rstrip()
    first = not before_it or before_it[-1] in ".!?\n" and not is_abbreviation(before_it, len(before_it) - 1)
    if first and nxt and h.phrase in _NEVER_FIRST and not another:
        return h.phrase == "slash" and not before_it and bool(re.fullmatch(r"[ \t]+[\w-]+\W*", rest))  # "/help"
    if p1 and not another and h.phrase not in ("colon", "comma", "semicolon") and h.mode in ("punct", "spaced", "join") and text[h.start].isupper() and _before(text, h.start, 1)[0][0].isupper():
        return False  # "Rainbow Dash"
    if h.phrase.endswith((" sign", " symbol")) and (nxt in _SIGN_NEXT or nxt == "in" and re.match(
            r"[ \t]+in[ \t]+(?:to|with|here|now|first)\b", rest)):
        return False
    if h.phrase in ("at sign", "at symbol") and (is_number(nxt) or nxt in FUNCTION_WORDS):
        return False
    if h.phrase == "start a new paragraph":
        return p1 not in {"to", "you", "i", "we", "they"} | MODALS and nxt not in PREPOSITIONS | {"when", "if", "that", "and", "because", "whenever", "every", "here", "there"}
    if h.phrase == "colon" and p1 == "semi":
        return False
    single = len(nxt_raw) == 1 and h.mode in ("spaced", "join", "punct")
    if p1 in _ABOUT_THE_WORD or nxt in _THING_AFTER:
        return False
    if h.phrase == "dash" and nxt and p1 not in DETERMINERS and len(re.findall(r"\bdash\b", text, re.IGNORECASE)) > 2:
        return True  # it announces items: "what I need from you dash signed lease dash proof of income dash ..."
    if p1 == "one" and p2 in {"least", "exactly", "only", "just", "than", "with", "the", "most"}:
        return False
    if p1 in DETERMINERS:
        if single:
            return True  # "a dash b"
        return p1 in LOOSE_DETERMINERS and ends_here and p2 not in PREPOSITIONS and h.mode != "newline"
    if p1 == "no" and p2:
        return ends_here and p2 not in {"is", "was", "with", "has", "have", "are", "there's", "had"}
    if _is_adjective(p1) and _in_noun_phrase(prev) and (h.phrase != "period" or p1 != "final"):
        # nothing ends with "a rough", but "I like the red" may, when the speech model starts a new sentence after it
        if p2 in ("a", "an") and p1 not in ("little", "second", "third") or not another and not nxt_raw[:1].isupper():
            return False
    if h.mode == "newline" and first and nxt_raw[:1].islower() and text[h.start].isupper():
        return False  # "New paragraph styles are listed in the manual", "New line cooks start on Monday"
    if h.mode == "newline":
        return nxt not in _LINE_NEXT and p1 not in {"to", "of"}
    if h.phrase == "period":
        return _period(text, h, prev, _before(text, h.start), nxt, another)
    if h.phrase == "full stop":
        return p1 not in {"to", "a"}
    before, after = _WORD_USES.get(h.phrase, (set(), set()))
    if h.phrase == "colon" and (p1.endswith(("'s", "s'")) or nxt in AUXILIARIES | {"looked", "looks"}):
        return False  # "the patient's colon looked fine"
    if p1 in before or nxt in after or (before & PRONOUNS and re.search(r"'(?:d|ll)$", p1)):
        return False
    if h.phrase in ("dash", "hyphen", "at sign", "at symbol") and not nxt and not another:
        return False  # nothing follows it
    if h.phrase == "trademark":
        first = _before(text, h.start, 1)
        return bool(first and first[0][0].isupper() and not first[0].isupper())
    return True


def _period(text: str, h: _Hit, prev: list[str], raw: list[str], nxt: str, another: bool) -> bool:
    p1 = prev[0] if prev else ""
    if p1 == "period":
        return True  # "the end of the trial period period"
    if p1 in _PERIOD_OF:
        return another and not any(p in DETERMINERS for p in prev[1:4])  # "we need more time, period, new line"
    if p1 in ORDINALS and len(prev) > 1 and prev[1] in PREPOSITIONS and not another:
        return False  # "in fourth period"
    if p1 in _UNITS and len(prev) > 1 and is_number(prev[1]) and prev[1] not in ("one", "1"):
        return False  # "a 30 day period"
    if p1 and "-" in p1 and p1.rsplit("-", 1)[-1] in _UNITS:
        return False
    if nxt in _PERIOD_NEXT:
        return False
    if len(prev) > 1 and prev[1] in DETERMINERS and raw[0][0].isupper() and not raw[0].isupper() and not another and nxt:
        return False  # "the Edo period was ..."
    if nxt in PREPOSITIONS and any(p in DETERMINERS for p in prev[1:3]) and re.search(r"[A-Z]", text[:h.start]):
        return nxt not in ("in", "for", "after", "before", "to")
    return True


def _hits(text: str) -> list[_Hit]:
    found = []
    for m in _ALL.finditer(text):
        phrase = " ".join(re.split(r"[\s,]+", m.group(0).lower()))
        symbol, mode = _BY_PHRASE[phrase]
        found.append(_Hit(m.start(), m.end(), phrase, symbol, mode))
    out: list[_Hit] = []
    for i, h in enumerate(found):
        if _is_command(text, h, found[i + 1].start if i + 1 < len(found) else None, out[-1].end if out else None):
            out.append(h)
    if not any(h.phrase == "open quote" for h in out):
        out = [h for h in out if h.phrase != "end quote"]  # nothing was opened, so nothing ends
    return out


_JOINS = {"dot": ".", "dash": "-", "hyphen": "-", "underscore": "_", "slash": "/", "forward slash": "/", "backslash": "\\", "at": "@", "at sign": "@"}
_JOIN = r"(?:dot|dash|hyphen|underscore|(?:forward )?slash|backslash|at(?: sign)?)"
_ADDRESS_RUN = re.compile(rf"(?<![\w'’@/.-])[\w]+(?:[._/-]\w+)*(?:[ \t]+{_JOIN}[ \t]+\w+(?:[._/-]\w+)*)+(?![\w'’])", re.IGNORECASE)


_NAMED = re.compile(r"\b(?:called|named|folder|directory|branch|tag|repo|repository|package|check ?out|push(?: it)? to|merge|file name is|user ?name is)\s+$", re.IGNORECASE)


def _join_address(m: re.Match[str]) -> str:
    """ "sarah dot miller at example dot com", "clean underscore up dot py": the symbols of an address or a file name.
    A run of words and symbol words is one only if it holds a domain or the ending of a file."""
    parts = re.split(rf"[ \t]+({_JOIN})[ \t]+", m.group(0), flags=re.IGNORECASE)
    first, sign = plain(parts[0]), parts[1].lower()
    if first in FUNCTION_WORDS | VERBS and (
            sign == "slash" and len(parts) > 6 or sign == "dot" and re.fullmatch(r"env|git\w*|bash\w*|ssh|vscode|config|npmrc", plain(parts[2]))):
        rest = "".join(_JOINS[" ".join(j.lower().split())] + w for j, w in zip(parts[1::2], parts[2::2]))
        if "@" not in rest:
            return f"{parts[0]} {rest}"  # "in slash var slash log", "copy dot env"
    words, joins = parts[::2], [" ".join(j.lower().split()) for j in parts[1::2]]
    before = m.string[: m.start()]
    lead = ""
    while joins and (plain(words[0]) in FUNCTION_WORDS or joins[0] == "at" and not _is_mailbox(words[0], before + lead)):
        if joins[0] != "at" and len(joins) > 1 and joins[0] != "dot":
            break  # "up underscore old dot py"
        lead += f"{words.pop(0)} {parts[1]} "
        joins.pop(0)
        parts = parts[2:]
    ends = [w for w, j in zip(words[1:], joins) if j == "dot"] + [w.rsplit(".", 1)[-1] for w in words if "." in w]
    named = _NAMED.search(before + lead) and "at" not in joins and not any(plain(x) in FUNCTION_WORDS - {"up", "off", "out", "down", "new", "no"} for x in words)
    if not joins or joins.count("at") + joins.count("at sign") > 1 or not named and not any(
            re.fullmatch(rf"(?:{_DOMAIN}|{_FILE}|net)", e, re.IGNORECASE) for e in ends):
        return m.group(0)
    return lead + words[0] + "".join(_JOINS[j] + w for j, w in zip(joins, words[1:]))


def _is_mailbox(word: str, before: str) -> bool:
    """Is a single word before "at example dot com" the name of a mailbox ("write to support at ...")?"""
    if re.search(r"[._\d-]", word):
        return not word.isdigit()
    if re.fullmatch(r"(?i)info|support|sales|contact|office|admin|help|service|billing|jobs|press|orders|bookings|reservations|hello", word) and re.search(
            r"\b(?:at|to|is) $", before, re.IGNORECASE):
        return True  # "you can reach us at info at example dot com"
    sent = re.search(r"\b(?:write|send|sent|mail|e-?mail|reply|replied|forward|cc)\b[^.!?\n]* to $", before, re.IGNORECASE)
    return bool(sent) and plain(word) not in FUNCTION_WORDS | VERBS | {"home", "work", "school", "someone"}


_SAID_DASH = re.compile(r"(?:^|(?<=[,.:;!?]))\s*dash\b,?\s+(?!(?:of|cams?|boards?|lights?|through|out|off)\b)", re.IGNORECASE)


def spoken_punctuation(text: str) -> str:
    # the speech model sometimes glues the command to the address: "bob at signexample.com"
    text = re.sub(rf"\bat sign(?=[\w-]+\.{_DOMAIN}\b)", "at sign ", text, flags=re.IGNORECASE)
    if len(_SAID_DASH.findall(text)) > 1:  # "Findings: dash, cracked tile, dash, blocked exit"
        text = _SAID_DASH.sub(" - ", text).lstrip()
    text = _ADDRESS_RUN.sub(_join_address, text)
    hits = _hits(text)
    if hits:
        text = _build(text, hits)
    # an address said in plain words: "john.smith at example.com", "my e-mail is robin at example.com"
    text = re.sub(rf"(?<![\w@])(\w+(?:[._+-]\w+)+|\w+_\w+|\w*\d\w*) at (?=[\w-]+(?:\.[\w-]+)*\.{_DOMAIN}\b)", _address, text)
    text = re.sub(rf"(\be-?mail(?: address)? is )(\w+) at (?=[\w-]+(?:\.[\w-]+)*\.{_DOMAIN}\b)", r"\1\2@", text, flags=re.IGNORECASE)
    # file names: "report dash final dot pdf"
    text = re.sub(rf"(?<=\w) dot (?={_FILE}\b)", lambda m: " dot " if plain((_before(m.string, m.start() + 1, 1) or ["the"])[0])
                  in FUNCTION_WORDS else ".", text, flags=re.IGNORECASE)
    if any(h.phrase == "dash" for h in hits):
        text = re.sub(rf"(?<=\w) - (?=[\w-]+\.{_FILE}\b)", "-", text)
        for _ in range(4):  # "example.com/help dash center", "feature/login dash page"
            text = re.sub(r"(?<![\w/])((?:https?://)?[\w.-]+/[\w./-]+) - (?=\w)", r"\1-", text)
    text = re.sub(r"(?<=\d) dot (?=\d)", ".", text)  # "Python 3 dot 11"
    text = re.sub(r"(?<![\w.])www dot (?=\w)", "www.", text, flags=re.IGNORECASE)
    text = re.sub(rf"((?:@|www\.)[\w.-]*\w) dot (?={_DOMAIN}\b)", r"\1.", text)
    return re.sub(r"(?<![\w'’-])(?!(?:the|a|an|this|that|use|in|on|of|to|and|or|with|for|is)\b)([\w-]+) dot (?=(?:com|org|edu|gov)\b(?! (?:bubble|boom|era)))",
                  r"\1.", text)


def _address(m: re.Match[str]) -> str:
    name = m.group(1)
    if name.isdigit() or re.fullmatch(r"[\d.:]+", name) or "-" in name or is_abbreviation(name + ".", len(name)):
        return m.group(0)  # "at 5 at example.com"
    return name + "@"


def _build(text: str, hits: list[_Hit]) -> str:
    out = ""
    kept = 0  # text up to here ends with a mark the speaker asked for
    pos = 0

    def trim(chars: str) -> None:
        nonlocal out
        while len(out) > kept and out[-1] in chars:
            if out[-1] == "." and is_abbreviation(out, len(out) - 1):
                break
            out = out[:-1]

    for h in hits:
        out += text[pos: h.start]
        rest = text[h.end:]
        if h.mode == "newline":
            trim(" \t,")
            line = out[out.rfind("\n") + 1:]
            if h.symbol == "\n\n" and len(line.split()) >= 5 and line[-1:].isalnum() and re.search(r"[.!?]", text) \
                    and not re.match(r"dear\b", line, re.IGNORECASE):
                out += "."
            out += h.symbol
            pos = h.end + re.match(r"[ \t]*(?:[.,!?;:](?!\w))*[ \t]*", rest).end()
        elif h.mode == "punct":
            trim(" \t,.;:!?")
            if out.rstrip(" \t") and not out.endswith("\n"):
                if out[-1] in ".,;:!?" and not is_abbreviation(out, len(out) - 1):
                    out = out[:-1]  # two spoken marks in a row: the last one counts
                elif out[-1] == "." and h.symbol == ".":
                    out = out[:-1]
                out += h.symbol
            pos = h.end + re.match(r"(?:[ \t]*[.,!?;:](?!\w))*[ \t]*", rest).end()
            kept = len(out)
            if pos < len(text):
                out += " "
        elif h.mode == "prev":
            trim(" \t," if h.symbol in "%\u2122" else " \t,.")
            out += h.symbol
            pos = h.end + re.match(r"[ \t,]*", rest).end()
            if pos < len(text) and text[pos] not in ".!?;:\n":
                out += " "
        elif h.mode == "next":
            trim(" \t,")
            out += (" " if out and not out.endswith(("\n", "(", '"', "[")) else "") + h.symbol
            pos = h.end + re.match(r"[ \t,.]*", rest).end()
        elif h.mode == "join":
            trim(" \t,")
            pos = h.end + re.match(r"[ \t,]*", rest).end()
            last = plain((re.search(r"[\w'-]+$", out) or [""])[0])
            alone = h.symbol == "@" and not re.match(rf"[\w.-]*\w(?:\.| dot ){_DOMAIN}\b", text[pos:], re.IGNORECASE)
            if h.symbol == "/" and last in PREPOSITIONS | {"type", "run", "use", "command", "enter"}:
                alone = True
            if not (out.endswith(h.symbol) and h.symbol == "/" and not out.endswith((":/", " /"))):  # the model wrote one itself
                out += (" " if alone and out and not out.endswith("\n") else "") + h.symbol
        else:
            trim(" \t,")
            pos = h.end + re.match(r"[ \t,]*", rest).end()
            tight = h.phrase == "dash" and re.search(r"\d$|\b[A-Z]{2,}$", out) and re.match(r"\d", text[pos:])
            begins = not out or out.endswith("\n")
            out += h.symbol if tight else ("" if begins else " ") + h.symbol + " "
    return out + text[pos:]
