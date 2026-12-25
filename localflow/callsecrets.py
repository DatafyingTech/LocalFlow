"""Takes passwords, codes and card numbers out of the text of a call before notes are made of it.

They are found by what is said around them ("the password is ...", "read me the code"), and card numbers
by their length. Everything found once is taken out wherever it is said again. When in doubt it goes:
a note without a detail can be completed by hand, a password in a ticket cannot be taken back.
"""
from __future__ import annotations

import re

REMOVED = "[removed]"
ANSWERS = 3  # lines after a question for a password or code in which the answer is looked for

_DIGITS = {"zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
           "seven": "7", "eight": "8", "nine": "9"}
_SPOKEN = "|".join(_DIGITS)
_HOW = {"capital", "upper", "lower", "case", "uppercase", "lowercase", "sign", "mark", "point", "dollar", "exclamation", "symbol", "dash", "hyphen",
        "then", "and", "all"}  # words about how something is written
_SPELLING = re.compile(r"\b(?:(?:capital|upper ?case|lower ?case) (?:letter )?\w\b|dollar sign|exclamation (?:mark|point)|(?:hash|pound|percent|at) sign"
                       r"|ampersand|asterisk)", re.IGNORECASE)
# codes that say what is wrong or where something is belong into the notes
_HARMLESS = (r"(?<!error )(?<!stop )(?<!event )(?<!status )(?<!exit )(?<!zip )(?<!area )(?<!postal )(?<!product )(?<!item )"
             r"(?<!model )(?<!source )(?<!country )(?<!bar)(?<!fault )(?<!beep )(?<!dress )(?<!cost )(?<!department )")
_SECRET = re.compile(
    rf"\b(?:pass ?words?|(?:access|temporary|guest|hall|day) pass(?:es)?|pass ?codes?|pass ?phrases?|passkeys?|p\.?i\.?n\.?(?: (?:code|number))?|log ?in code|pins"
    rf"|(?:recovery|bit ?locker|encryption|product|licen[cs]e|activation|api|secret|network|wi-?fi) keys?"
    rf"|cvv|cvc|security (?:code|answer)s?|social(?: security)?(?: number)?|(?:card|account|routing) numbers?"
    rf"|(?:one[- ]time|verification|authenti\w+|access|backup|sms|mfa|2fa|door|gate|alarm|\w+-digit|digit) (?:codes?|numbers?|tokens?)"
    rf"|{_HARMLESS}codes?(?! \d{{1,3}}\b)|credentials)(?!\w)", re.IGNORECASE)
_CARD = re.compile(r"\b(?:visa|master ?card|amex|american express|(?:credit|debit|bank|gift) card(?! (?:machine|reader|terminal))|card number)\b", re.IGNORECASE)
_LINK = re.compile(
    r"(?:(?:\s+(?:for|of|on|to|from)(?:\s+(?!is\b|was\b|to\b)[\w'’-]+){1,5}?)?\s*"
    r"(?:,?\s*(?:is|was|are|will be|would be|should be|it's|that's|that is|it is|called|equals|reads|says)\b|\s+(?:back )?to\b|:|=|,)"
    r"|\s+(?=\S*\d))\s*(?P<value>.+)", re.IGNORECASE)
# how a sentence goes on that does not tell the secret
_FILLER = re.compile(
    r"(?:\W*\b(?:now|just|still|also|already|probably|definitely|actually|really|then|currently|going to be|gonna be|uh|um|the word"
    r"|all (?:one word|lower ?case|upper ?case|caps|capitals))\b[\s,]*)+", re.IGNORECASE)
_NO_VALUE = re.compile(
    r"\W*(?:(?:is|was|are|to|it's|that's|be|been|being|very"
    r"|so|too|all|has|have|had|and|but|or|for|because|if|when|that|which|who|where|why|how|what|there|here|the|a|an|my|your|his|her|their|our|its|this"
    r"|one|something|anything|nothing|someone|some|same|new|old|temporary|different|longer|shorter|not|no|never|n't|long|short|\w+ digits?"
    r"|expir\w*|wrong|incorrect|correct|right|invalid|valid|working|work|works|broken|locked|unlocked|reset|resetting|set|changed"
    r"|changing|required|needed|missing|rejected|accepted|saved|stored|written|sent|coming|going|gone|good|fine|okay|ok|blank|empty"
    r"|case|on|in|at|about|up|out|off|under|over|with|without|from|by|as|like|you|i|we|he|she|they|it|me|us|him|them"
    r"|sign|log|get|give|let|see|try|enter|type|use|make|do|can|could|will|would|should|did|does|want|need|please|yes|yeah|sorry|thank|thanks"
    r"|unlock|open|connect|access|check|verify|confirm|finish|continue|be)\b[\s,]*)", re.IGNORECASE)
_CLAUSE = re.compile(r"\s*(?:[.?!;](?=\s|$)|,?\s+\b(?:and (?:then|now|you|it|we|i|that|\w{2,}ed)|so|but|then|which|because|when|if|okay|ok|right|thanks)\b)",
                     re.IGNORECASE)
_SPELLED = re.compile(r",|\s+(?:all|with|no|one|capital|exclamation|in|the)\b", re.IGNORECASE)
_ASKED = re.compile(r"\b(?:what|what's|which|(?:read|tell|give|say|send|text)(?: it| that)?(?: to)? (?:me|us|out)|spell|repeat|confirm|verify)\b", re.IGNORECASE)
_WILL_TELL = re.compile(r"\b(?:read|tell|give|send|sent|text|texted|say) (?:it to |that to )?(?:you|him|her|them)\b", re.IGNORECASE)
_ONE = rf"(?:\d|(?:{_SPOKEN}|double|triple)\b)"
_RUN = re.compile(rf"(?<![\w.-]){_ONE}(?:[\s,.-]*{_ONE})+(?!\w)", re.IGNORECASE)
_CHARACTERS = re.compile(rf"(?<![\w'’-])(?:(?:[a-z]|\d+|{_SPOKEN}|dash|hyphen)(?!\w)[\s,.-]*){{5,}}", re.IGNORECASE)  # "w k seven, dash, two q"
_LONG = re.compile(r"(?<![\w])\d(?:[ .,-]{0,2}\d){12,}(?!\w)")
_SOCIAL = re.compile(r"\b\d{3}[- ]\d{2}[- ]\d{4}\b")
# numbers that belong into the notes, unless they were found to be a secret elsewhere
_WANTED = re.compile(
    r"(?:\b(?:ticket|incident|case|request|reference|asset|tag|serial|model|version|build|extension|ext|order|invoice|error|event|ip|address"
    r"|port|room|suite|floor|building|office|server|windows|pc|computer|laptop|printer|machine|device|desktop|user ?name|phone|call back|callback)\b"
    r"(?:\s+(?:number|code|id|is|was|it's|named|called|at|on|to|dash|[a-z]))*[\s:#,]*|[a-z] dash |(?:INC|RITM|REQ|S?C?TASK|CHG|PRB|KB)[\s-]*)$", re.IGNORECASE)
_TICKET = re.compile(r"(?:INC|RITM|REQ|S?C?TASK|CHG|PRB|KB)\d+\W*$", re.IGNORECASE)
_BEFORE = re.compile(r"\s*(?:is|was)\s+(?:the|your|my|our|his|her|their)\s+(?:\w+\s+){0,2}?$", re.IGNORECASE)
_EXPIRES = re.compile(r"\b(expir\w+(?: date)?(?: is| on|,|:)?)\s+(?:\d|(?:oh|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|january|february"
                      r"|march|april|may|june|july|august|september|october|november|december)\b)[^.?!]*", re.IGNORECASE)
_ODD = re.compile(r"(?<!\S)(?=\S*\d)(?=\S*[A-Za-z])[^\s,]{4,}|(?<!\S)(?=\S*[A-Za-z0-9])\S*[#$%^&*!_+=~]\S*[A-Za-z0-9]\S*|(?<=name, )\S+|(?<=name is )\S+")
_SHORT_TALK = re.compile(
    r"\W*(?:yes|yeah|yep|no|nope|sure|okay|ok|alright|all right|right|got it|one (?:second|moment|sec)|hold on|let me \w+|i \w+"
    r"|fine|good|cool|correct|exactly|done|hello|hi|hey|bye|never mind|go ahead|ready|shoot|go|long|short|what|which|where|sorry|thanks?|thank you|perfect|great|it's|that's|hang on|wait|just|the|uh|um|hm+|still|not|there|here|we|you|he|she|can|could)\b",
    re.IGNORECASE)


def _key(text: str) -> str:
    """The same for "4 8 2 9", "4829" and "four eight two nine"."""
    return "".join(_tokens(text))


def _tokens(text: str) -> list[str]:
    return [_DIGITS.get(w, w) for w in re.findall(r"[^\W_]+", text.lower()) if w not in _HOW]


class Secrets:
    """What was found in one call."""

    def __init__(self) -> None:
        self._keys: set[str] = set()
        self._parts: list[set[str]] = []

    def add(self, value: str) -> None:
        self._parts.append(set(_tokens(value)))
        for part in (value, *value.split()):
            key = _key(part)
            # single words are remembered only when they cannot be an ordinary word
            if len(key) >= 4 and (part is value or re.search(r"\d", key)):
                self._keys.add(key)

    def without(self, text: str) -> str:
        """`text` with everything taken out that is known, in whatever way it is written."""
        for _ in range(20):
            words = [(m.start(), m.end(), _key(m[0])) for m in re.finditer(r"\S+?(?=[.,;:!?]*(?:\s|$))", text)]
            hit = next((found for k in sorted(self._keys, key=len, reverse=True) if (found := _span(words, k))), None) or self._read_back(words)
            if hit is None:
                break
            text = text[: hit[0]] + REMOVED + text[hit[1]:]
        return text


    def _read_back(self, words: list[tuple[int, int, str]]) -> tuple[int, int] | None:
        """A word of a secret together with digits of it, as when it is repeated in other words."""
        for parts in self._parts:
            run: list[tuple[int, int, str]] = []
            for word in [*words, (0, 0, "?")]:
                if word[2] in parts or not word[2] and run:
                    run.append(word)
                    continue
                said = [w[2] for w in run if w[2]]
                if any(len(w) > 3 and not w.isdigit() for w in said) and any(w.isdigit() for w in said):
                    return run[0][0], run[-1][1]
                run = []
        return None


def _span(words: list[tuple[int, int, str]], key: str) -> tuple[int, int] | None:
    """The smallest run of whole words that contains the key."""
    for i in range(len(words)):
        run = ""
        for start, end, part in words[i:]:
            run += part
            if key in run:
                while i + 1 < len(words) and key in "".join(w[2] for w in words[i + 1:] if w[1] <= end):
                    i += 1
                return words[i][0], end
            if len(run) > len(key) + 40:
                break
    return None


def _numbers(text: str, secrets: Secrets, least: int) -> str:
    """Take out every run of at least `least` digits, written or spoken."""
    def take(m: re.Match[str]) -> str:
        if sum(c.isdigit() for c in _key(m[0])) < least or _WANTED.search(m.string[: m.start()]):
            return m[0]
        secrets.add(m[0])
        return REMOVED

    return _RUN.sub(take, text)


def _odd(text: str, secrets: Secrets) -> str:
    """Take out what looks like a password: letters mixed with digits or signs, also when it is spelled out."""
    def take_spelled(m: re.Match[str]) -> str:
        key, said = _key(m[0]), re.sub(r"[\s,.-]+$", "", m[0])
        if not re.search(r"[a-z]", key) or not re.search(r"\d", key) or _WANTED.search(m.string[: m.start()]):
            return m[0]
        secrets.add(said)
        return REMOVED + m[0][len(said):]

    text = _CHARACTERS.sub(take_spelled, text)

    def take(m: re.Match[str]) -> str:
        if m[0].startswith("[") or _TICKET.match(m[0]) or _WANTED.search(m.string[: m.start()]):
            return m[0]
        secrets.add(m[0])
        return REMOVED

    return _ODD.sub(take, text)


def _told(text: str, secrets: Secrets) -> str:
    """Take out what follows "the password is" and the like."""
    at = 0
    while m := _SECRET.search(text, at):
        at = m.end()
        link = _LINK.match(text, at)
        if link is None:
            continue
        value = link["value"]
        end = _CLAUSE.search(value)
        told = value[: end.start()] if end else value.rstrip(" .,!?")
        filler = _FILLER.match(told)
        plain = _NO_VALUE.match(told, filler.end() if filler else 0)
        if text[at:link.start("value")].strip() == "," and not re.match(r"\W*(?:[A-Z]|\S*\d)", told):
            plain = True  # "I'm sending you a code, tell me when you see it"
        if plain or not told or told.startswith(REMOVED):
            # "the password is now Autumn-22": the value can still come later in the clause
            odd = _ODD.search(told) or _RUN.search(told)
            if odd is None or REMOVED in told:
                continue
            start = link.start("value") + odd.start()
            told, filler = told[odd.start():], None
        else:
            start = link.start("value")
        secrets.add(told)
        first = _SPELLED.split(told[filler.end() if filler else 0:])[0]
        if len(first) > 5 or re.search(r"\d", first):  # a short one may be an ordinary word
            secrets.add(first)
        text = text[:start] + REMOVED + text[start + len(told):]
        at = start + len(REMOVED)
    return text


def _spelled(text: str, secrets: Secrets) -> str:
    """Take out what is spelled with capitals and signs, up to the end of its sentence."""
    for m in _SPELLING.finditer(text):
        start = max((end.end() for end in re.finditer(r"[.?!]\s+", text[: m.start()])), default=0)
        said = re.match(r"[^.?!]*", text[start:])[0]
        if intro := re.match(r".*?\b(?:is|it's|that's|to)\s+(?:(?:going to|gonna|will) be\s+)?", said, re.IGNORECASE):
            start, said = start + intro.end(), said[intro.end():]
        if REMOVED not in said:
            secrets.add(said)
            return _spelled(text[:start] + REMOVED + text[start + len(said):], secrets)
    return text


def hide(lines: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], Secrets]:
    """The lines of a call without its secrets, and what was taken out."""
    secrets, out = Secrets(), []
    card = 0  # lines left in which a card may be read out
    asked, asker = 0, ""  # lines left in which the answer to a question for a secret may come, and who asked
    for side, said in lines:
        text = said
        for pattern in (_SOCIAL, _LONG):
            text = pattern.sub(lambda m: secrets.add(m[0]) or REMOVED, text)
        text = _spelled(_told(text, secrets), secrets)
        about = _SECRET.search(text)
        if asked:
            text = _numbers(_odd(text, secrets), secrets, 4)
            if (asker and side != asker and not about and text == said and len(said.split()) <= 6 and "?" not in said
                    and not _SHORT_TALK.match(said)):
                secrets.add(said.strip(" .,!"))  # the whole line is the answer
                text = REMOVED
        elif about:  # "123456 is your code", "a new password, Autumn-22"
            before = _BEFORE.search(text[: about.start()])
            head, tail = text[: about.start()], text[about.start():]
            text = (_numbers(_odd(head, secrets), secrets, 4) if before else head) + _numbers(_odd(tail, secrets), secrets, 4)
        card = 2 * ANSWERS if _CARD.search(said) else max(card - 1, 0)
        if card:
            text = _EXPIRES.sub(rf"\1 {REMOVED}", text)
            text = _numbers(text, secrets, 4 if len(re.findall(r"[a-z]{3,}", re.sub(_SPOKEN, "", text.lower()))) < 4 else 12)
        if about and _ASKED.search(said):
            asked, asker = ANSWERS, side
        elif about and _WILL_TELL.search(said):
            asked, asker = ANSWERS, ""
        elif text != said:  # it is being read out: more of it may follow
            asked = 1
        else:
            asked = max(asked - 1, 0)
        asker = asker if asked else ""
        out.append((side, text))
    return [(side, secrets.without(text)) for side, text in out], secrets


def clean(text: str, secrets: Secrets) -> str:
    """The notes or the e-mail without secrets, and without a gap where one stood. "" if nothing else was said."""
    text = secrets.without(hide([("", secrets.without(text))])[0][0][1])
    if REMOVED not in text:
        return text
    gap = re.escape(REMOVED)
    kept = [s for s in re.split(r"(?<=[.!?])\s+", text) if not re.search(rf"(?:\b(?:is|was|are)|'s|:|=)[\s\"'“]*{gap}", s)]
    text = re.sub(rf"[\s,]*(?:\b(?:to|as|of|with|using|namely)\b)?[\s(\"'“]*{gap}[)\"'”]*", "", " ".join(kept))
    text = re.sub(r"\s+([.,;:!?])", r"\1", text).strip()
    return text if len(re.findall(r"\w+", text)) > 2 else ""
