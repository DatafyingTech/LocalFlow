"""Layout by rules: letters and e-mails, bulleted and numbered lists, paragraphs in long speech.

It works on text that is already cleaned and only adds line breaks, list marks, a colon before a list
and capitals; the words stay (except spoken marks such as "bullet point" and "step one"). A plain
sentence, a chat message or a search must come out exactly as it went in.
"""
from __future__ import annotations

import re
from typing import Iterable

from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, FUNCTION_WORDS, NUMBER_WORDS, ORDINALS, PREPOSITIONS, PRONOUNS,
                    TITLES, VERBS, plain, sentences, upper_first)

DEFAULT_LIST_LEADINS = [
    "I need to get", "I need to buy", "I need to pick up", "I need to do", "we need to get", "we need to buy",
    "the list is", "the items are", "the following", "here is the list", "here's the list", "things to do",
    "things to get", "things to buy", "shopping list", "to do list", "to-do list", "the steps are",
    "the options are",
]

# ---------------------------------------------------------------- where the text goes
_MAIL = re.compile(r"\b(?:gmail|outlook|thunderbird|proton ?mail|yahoo mail|e-?mail|mail|compose|new message|untitled - message|android\.gm)\b",
                   re.IGNORECASE)
_CHAT = re.compile(r"\b(?:slack|discord|whats ?app|telegram|signal|messenger|teams|messages|messaging|skype|imessage|sms|instagram|"
                   r"snapchat|wechat|viber|google chat|facebook|orca|katana)\b", re.IGNORECASE)
_TERMINAL = re.compile(r"\b(?:powershell|pwsh|command prompt|cmd\.exe|windowsterminal|windows terminal|terminal|mingw(?:32|64)|msys|"
                       r"git bash|mintty|putty|conhost|wezterm|alacritty|kitty|termux|ssh)\b", re.IGNORECASE)


# phone apps with room for a page of text
_PAGES = re.compile(r"\b(?:docs|notes?|keep|memo|word|onenote|evernote|notion|obsidian|joplin|editors?|writer|journal)\b", re.IGNORECASE)
_CELLS = re.compile(r"\b(?:sheets|excel|slides|powerpoint)\b", re.IGNORECASE)


def destination(app: str, phone: bool = False) -> str:
    """"terminal", "chat", "mail" or "" from a window title or an app name.

    On a phone most text fields are a chat box, a comment or a search in one line, so an app that is not
    known to hold longer text counts as a chat.
    """
    app = app or ""
    if _TERMINAL.search(app):
        return "terminal"
    if _CHAT.search(app):
        return "chat"
    if _MAIL.search(app):
        return "mail"
    return "chat" if phone and (not _PAGES.search(app) or _CELLS.search(app)) else ""


# ---------------------------------------------------------------- letters and e-mails
_HELLO = re.compile(r"(?P<word>hi|hello|hey|greetings|good (?:morning|afternoon|evening|day))\b(?P<sep>,?)", re.IGNORECASE)
_WHOM = re.compile(r"to whom(?:soever)? it may concern\b[,.:;]?\s*", re.IGNORECASE)
_NAME_WORDS = {"sir", "madam", "sirs", "team", "all", "everyone", "everybody", "friends", "friend", "neighbors", "neighbours",
               "neighbor", "neighbour", "colleagues", "colleague", "parents", "customers", "customer", "hiring", "manager",
               "committee", "members", "member", "family", "grandma", "grandpa", "mom", "mum", "dad", "folks", "guys", "valued",
               "support", "staff", "students", "teachers", "ladies", "gentlemen", "there", "again", "service", "tenant",
               "tenants", "resident", "residents", "landlord", "editor", "santa"} | TITLES
_NOT_DEAR = {"me", "god", "lord", "diary"}
_STRONG_CLOSING = (r"(?:yours )?sincerely(?: yours)?|(?:very )?truly yours|yours (?:truly|faithfully)|faithfully yours|"
                   r"respectfully(?: yours)?|(?:with )?(?:my )?(?:best|kind|kindest|warm|warmest) regards|regards|"
                   r"(?:with )?(?:my )?(?:best|warm|warmest) wishes|cordially|with (?:gratitude|appreciation|thanks)|many thanks")
_WEAK_CLOSING = (r"thanks(?: again| so much| a lot| very much| in advance)?|"
                 r"thank you(?: again| so much| very much| in advance| for your time| for your help)?|"
                 r"best|cheers|all the best|love|lots of love|with love|all my love|much love|take care|talk soon|"
                 r"see you soon|warmly|yours|hugs")
_NAME = (r"(?:(?:the )?(?:[A-Z][\w'’-]*|(?:Mr|Mrs|Ms|Dr|Prof)\.|[A-Z]\.)"
         r"(?: (?:and |& |of |the )?(?:[A-Z][\w'’-]*\.?|[a-z]+(?= [A-Z]))){0,4})")
_CLOSING = re.compile(
    rf"(?:^|(?<=[.!?])\s+|\s*\n+\s*|(?P<comma>,)\s+(?={_STRONG_CLOSING}))"
    rf"(?P<closing>(?P<strong>(?i:{_STRONG_CLOSING}))|(?i:{_WEAK_CLOSING}))(?=[,.!\s]|$)[,.!]?\s*"
    rf"(?P<name>{_NAME})?(?P<extra>(?:(?:, |\. |\n+){_NAME}){{0,2}})[.!]?\s*$")
_POSTSCRIPT = re.compile(r"(?<=[.!?\w])\s+(?P<ps>P\.? ?S\.?,?:? +\S.*)$", re.DOTALL)
_SUBJECT = re.compile(r"^subject(?: line)?(?: is)?[:,.]?\s+(?P<subject>[^.\n]{3,90})[.\n]\s*(?=(?:dear|hi|hello|hey|good|to whom)\b)",
                      re.IGNORECASE)


def _greeting(text: str) -> tuple[str, str, bool] | None:
    """(greeting line, the rest, whether it is a letter for certain) for text that opens with a greeting."""
    m = _WHOM.match(text)
    if m:
        return "To whom it may concern,", text[m.end():], True
    dear = re.match(r"dear\b", text, re.IGNORECASE)
    m = dear or _HELLO.match(text)
    if not m:
        return None
    pos, names = m.end(), []
    mark = ""
    while len(names) < 8:
        t = re.compile(r"[ \t]+([\w'’-]+)(\.?)").match(text, pos)
        if not t:
            break
        word, low = t.group(1), plain(t.group(1))
        joins = low in ("and", "or", "the") and names
        if not (joins or low in _NAME_WORDS or (word[0].isupper() and low not in FUNCTION_WORDS)):
            break
        dot = t.group(2)
        titled = low in TITLES or len(word) == 1
        names.append(word + (dot if titled else ""))
        pos = t.end() if (dot and titled) else t.end(1)
        if dot and not titled:
            break
    end = re.compile(r"\s*([,.:;!\u2014-]|\n)\s*").match(text, pos)
    if end:
        mark, pos = end.group(1), end.end()
    while names and names[-1].lower() in ("and", "or", "the"):
        names.pop()
    if dear:
        if not names or plain(names[0]) in _NOT_DEAR or (not mark and len(names) == 1 and names[0].islower()):
            return None
        line = "Dear " + " ".join(names)
    else:
        first, sep = m.group("word"), m.group("sep")
        if not mark or (sep and not names):
            if not sep:
                return None
            names, mark, pos = [], ",", re.compile(r"\s*").match(text, m.end()).end()  # "Good afternoon, I am ..."
        line = first[0].upper() + first[1:]
        if names:
            line += (", " if sep and first.lower().startswith("good") else " ") + " ".join(names)
    return line + ("!" if mark == "!" else ":" if mark == ":" else ","), text[pos:].lstrip(), bool(dear)


def _signature(text: str) -> tuple[str, list[str], bool, bool] | None:
    """(body, sign-off lines, strong, named) for text that ends with a sign-off."""
    m = None
    for m in _CLOSING.finditer(text):
        break
    if not m:
        return None
    name = m.group("name") or ""
    if name and plain(name.split()[0]) in (FUNCTION_WORDS - {"the"}) | (VERBS - {"mark", "grant"}):
        return None
    closing = m.group("closing")
    if not name:
        if m.group("comma"):
            return None
        end = "," if m.group("strong") else re.sub(r"\s", "", text[m.end("closing"):])[:1] or "."
        return text[: m.start()] , [upper_first(closing) + end], bool(m.group("strong")), False
    extra = [e.strip(" .,") for e in re.split(r", |\. |\n+", m.group("extra")) if e.strip(" .,")]
    body = text[: m.start()] + ("." if m.group("comma") else "")
    return body, [upper_first(closing) + ",", name.rstrip(".") if not name.endswith("Jr.") else name, *extra], bool(m.group("strong")), True


def _letter(text: str, where: str) -> tuple[list[str], str, list[str]] | None:
    """(lines before, body, lines after) if the text is a letter or an e-mail."""
    subject = _SUBJECT.match(text)
    rest = text[subject.end():] if subject else text
    ps = _POSTSCRIPT.search(rest)
    main = rest[: ps.start()] if ps else rest
    hello = _greeting(main)
    body = hello[1] if hello else main
    signed = _signature(body)
    if ps and not signed:
        ps, signed = None, _signature(hello[1] if hello else rest)
        body = hello[1] + rest[len(main):] if hello else rest
    strong, named = (signed[2], signed[3]) if signed else (False, False)
    inner = (signed[0] if signed else body).strip()
    n = len(inner.split())
    if hello and hello[2]:
        ok = n >= 2
    elif hello:
        ok = (named and n >= 6 and not (where == "chat" and not strong)) or (strong and n >= 6) or (where == "mail" and n >= 4)
    else:
        ok = bool(signed) and named and n >= 8 and (where == "mail" or (strong and len(sentences(inner)) >= 2))
    if not ok or (hello and re.match(r"[A-Z]?[^.!?]*\?$", inner) and not signed and not hello[2] and where != "mail"):
        return None
    before = (["Subject: " + upper_first(subject.group("subject").strip())] if subject else []) + ([hello[0]] if hello else [])
    after = ["\n".join(signed[1])] if signed else []
    if ps:
        after.append(ps.group("ps").strip())
    return before, upper_first(inner), after


# ---------------------------------------------------------------- lists: the items
# "and" inside one of these does not separate two items
_ALWAYS_ONE = {"macaroni and cheese", "mac and cheese", "half and half", "peanut butter and jelly", "salt and pepper",
               "fish and chips", "research and development", "arts and crafts", "lost and found", "terms and conditions",
               "pros and cons", "sweet and sour", "rock and roll", "track and field", "gin and tonic", "rum and coke",
               "spaghetti and meatballs", "biscuits and gravy", "pork and beans", "barnes and noble", "bed bath and beyond",
               "johnson and johnson", "ben and jerry's", "m and m's", "h and m", "r and d", "q and a", "p and l", "at and t",
               "black and white", "surf and turf", "lock and key", "salt and vinegar", "oil and vinegar", "cookies and cream",
               "head and shoulders", "arm and hammer", "bacon, lettuce and tomato", "dungeons and dragons", "nuts and bolts"}
_BAD_START = (PRONOUNS | CONJUNCTIONS | AUXILIARIES | {"then", "also", "please", "maybe", "not", "now", "plus", "thanks", "to"}) - {
    "something", "there"}
_TAIL = {"from", "for", "at", "on", "by", "before", "after", "when", "because", "if", "tomorrow", "today", "tonight", "this",
         "next", "until", "so", "in", "while", "as"}


def _split_items(body: str) -> tuple[list[str], bool]:
    """Items of "a, b, c and d", and whether an "and"/"or" joins the last one."""
    body = body.strip().rstrip(".!;, ")
    chunks = [c.strip() for c in re.split(r"\s*[,;]\s+", body) if c.strip()]
    joined = False
    if len(chunks) == 1:
        parts = re.split(r"\s+(?:and|or)\s+", _shield(body), flags=re.IGNORECASE)
        return [_unshield(p) for p in parts], len(parts) > 1
    items: list[str] = []
    for i, c in enumerate(chunks):
        m = re.match(r"(?:and|or)\s+(?:also\s+)?", c, re.IGNORECASE)
        if m:
            c, joined = c[m.end():], True
        elif i == len(chunks) - 1 and not joined:
            parts = re.split(r"\s+(?:and|or)\s+", _shield(c), flags=re.IGNORECASE)
            if len(parts) > 1:
                joined = True
                items.append(_unshield(" and ".join(parts[:-1])))
                c = _unshield(parts[-1])
        items.append(c)
    return items, joined


def _shield(text: str) -> str:
    for name in _ALWAYS_ONE:
        text = re.sub(rf"\b{re.escape(name)}\b", lambda m: m.group(0).replace(" ", "\x00"), text, flags=re.IGNORECASE)
    return text


def _unshield(text: str) -> str:
    return text.replace("\x00", " ")


def _good_items(items: list[str], max_words: int) -> bool:
    for it in items:
        words = [plain(w) for w in it.split()]
        if not (1 <= len(words) <= max_words) or not re.search(r"\w", it) or words[0] in _BAD_START and len(it) > 1:
            return False
        if re.search(r"[()\[\]{}=]|--", it):
            return False
        if any(w in AUXILIARIES or w in ("i", "he", "she", "they", "we") for w in words) and len(it) > 1:
            return False
    return True


_THINGS_TOO = {"water", "paint", "paste", "book", "store", "watch", "ship", "work", "text", "test", "sign", "lock", "mail", "plug",
               "wrap", "wipe", "drink", "plan", "play", "cook", "record", "shake", "walk", "stop", "stand", "load", "cut"}


def _is_task(item: str) -> bool:
    w = [plain(x) for x in item.split()]
    return w[0] in VERBS and (len(w) > 2 or (len(w) == 2 and (w[1] in FUNCTION_WORDS or item.split()[1][0].isupper())))


def _bullets(items: list[str]) -> str:
    return "\n".join("- " + upper_first(it.strip(" ,;.")) for it in items)


# ---------------------------------------------------------------- lists: the words before them
_LIST_NOUN = (r"(?:shopping list|grocery list|groceries|packing list|to-?do list|to do list|guest list|wish list|list|agenda|items|"
              r"ingredients|steps|options|tasks|supplies|materials|chores|errands|things (?:to|we|i|you)\b[^,.:;]*?)")
_NOUN_IS = re.compile(rf"^(?P<lead>.*\b{_LIST_NOUN}(?: (?:for|on|of|to|at|from|this|next)\b[^,.:;]*?)?(?:,? (?:today|tomorrow))?"
                      r" (?:is|are|includes?|has|we have|i have))\s+(?P<body>\S.*)$", re.IGNORECASE | re.DOTALL)
_COLON = re.compile(r"^(?P<lead>[^:\n]{2,140}):\s+(?P<body>\S.*)$", re.DOTALL)
_WHO = (r"(?:(?:i|we|you)(?:'ll| will| would)?(?: still| also| really| just| probably)* (?:need|have|want|should|must|ought|got)(?: to)?|"
        r"(?:i|we)'(?:ve got|d like|re going|m going) to|"
        r"(?:^|[,.] )(?:(?:please|okay|ok|so|also|and|then|now|let's|remember to|don't forget to|remind me to|make sure to)[ ,]*)*)")
_SHOPPING = re.compile(rf"^(?P<lead>.*?{_WHO} ?(?:to )?(?P<verb>get|buy|pick up|order|pack|purchase|bring|grab))\s+(?P<body>\S.*)$",
                       re.IGNORECASE | re.DOTALL)
_NEED = re.compile(r"^(?P<lead>(?:.*?[ ,])?(?:i|we|you)(?:'ll| will)?(?: still| also| really| just)* need)\s+(?!to\b|you\b|a lot\b)(?P<body>\S.*)$",
                   re.IGNORECASE | re.DOTALL)
_TASKS = re.compile(r"^(?P<lead>(?:.*?[ ,])?(?:(?:i|we|you)(?:'ll| will)?(?: still| also| really| just)* (?:need|have|want) to))\s+(?P<body>\S.*)$",
                    re.IGNORECASE | re.DOTALL)


_ANNOUNCES = re.compile(rf"\b(?:{_LIST_NOUN}|following|follows|things|need|needs|get|buy|order|bring|pack|pick up|here (?:is|are)|here's|"
                        r"remember|don't forget|include|includes|including|recipe|homework|plan)\b", re.IGNORECASE)


def _leadin_re(leadins: Iterable[str]) -> re.Pattern[str] | None:
    alt = "|".join(r"[\s,]+".join(re.escape(w) for w in str(p).split()) for p in leadins if p)
    return re.compile(rf"^(?P<lead>.*?(?<![\w'])(?:{alt})(?![\w']))[,:]?\s+(?P<body>\S.*)$", re.IGNORECASE | re.DOTALL) if alt else None


def _enumeration(sentence: str, where: str, leadin_re: re.Pattern[str] | None) -> tuple[str, list[str]] | None:
    """(lead-in, items) if the sentence is a list of things and says so."""
    question = sentence.rstrip().endswith("?")
    tries: list[tuple[re.Pattern[str], str, int, int]] = [(_COLON, "named", 3, 9), (_NOUN_IS, "named", 3, 8)]
    if where != "chat" and not question:
        if leadin_re is not None:
            tries.append((leadin_re, "phrase", 3, 6))
        tries += [(_SHOPPING, "shopping", 3, 6), (_TASKS, "tasks", 4, 8), (_NEED, "need", 4, 6)]
    elif leadin_re is not None and re.search(r"\blist\b|\bfollowing\b", sentence, re.IGNORECASE):
        tries.append((leadin_re, "phrase", 3, 6))
    for pat, how, least, max_words in tries:
        m = pat.match(sentence)
        if not m:
            continue
        lead, body = m.group("lead").rstrip(" ,:"), m.group("body")
        if pat is _COLON and not _ANNOUNCES.search(lead):
            continue
        items, joined = _split_items(body)
        if len(items) > 3 and _VAGUE.match(items[0]):
            lead, items = f"{lead} {items[0]}", items[1:]  # "I need a few things, milk, eggs, and bread"
        if len(items) < least or not _good_items(items, max_words) or len(lead.split()) > 25:
            continue
        if how == "named" and pat is _COLON:
            return lead, items
        if any(plain(it.split()[0]) in PREPOSITIONS for it in items):
            continue  # "on the table, in the box, and on the floor"
        if any(plain(w) in _TAIL | {"with", "based"} for w in items[0].split()[1:]) and not any(
                plain(w) in _TAIL | {"with"} for it in items[1:-1] for w in it.split()[1:]):
            continue  # "information about a file, a folder or a drive": the list starts inside the first item
        if not _is_task(items[0]) and any(_is_task(it) for it in items[1:]):
            continue  # "get milk, call the bank and wash the car": tasks, not things to get
        if how != "named":
            if not joined and how != "phrase":
                continue
            tail = [plain(w) for w in items[-1].split()[1:]]
            if any(w in _TAIL for w in tail) and not any(plain(w) in _TAIL for it in items[:-1] for w in it.split()[1:]):
                continue  # "milk, eggs and bread from the shop on the corner": where does the last item end?
        if how == "shopping" and (m.group("verb").lower() in ("bring", "grab") and len(items) < 4 or any(
                plain(it.split()[0]) in VERBS - _THINGS_TOO for it in items[1:])):
            continue
        if how == "tasks" and not all(_is_task(it) or plain(it.split()[0]) in VERBS for it in items):
            continue
        return lead, items
    return None


# ---------------------------------------------------------------- numbered steps and spoken bullets
_COUNT = "|".join([*(w for w in NUMBER_WORDS if w not in ("zero",)), r"\d{1,2}"])
_AT = r"(?:^|(?<=[.!?:;,\n])\s*|(?<=\band)\s+|(?<=\bthen)\s+)"
_STEP = re.compile(rf"{_AT}(?:and |then )?(?P<kind>step|number)(?: number)? (?P<n>{_COUNT})\b(?:[,.:;) -]+|$)(?:(?:is|would be) (?:to )?)?", re.IGNORECASE)
_DIGIT = re.compile(r"(?:^|(?<=[.!?:;,\n])\s+)(?P<n>\d{1,2})[.)] +(?=[A-Za-z])")
_ORDINAL = re.compile(rf"{_AT}(?:and |then |the )?(?P<n>{'|'.join(ORDINALS)}|firstly|secondly|thirdly|fourthly)(?P<of> of all)?"
                      r"(?P<comma>[,:])? +(?=\w)", re.IGNORECASE)
_CARDINAL = re.compile(rf"(?:^|(?<=[.!?:\n])\s+)(?P<n>{_COUNT})[,:.] +(?=\w)", re.IGNORECASE)
_FINALLY = re.compile(r"(?:^|(?<=[.!?;,\n])\s+)(?:and )?(?:finally|lastly|last),? +(?=\w)", re.IGNORECASE)
_BULLET = re.compile(r"(?:^|(?P<gap>[.!?:;,]?\s+))(?:and )?(?:first |next |new |another |last )?bullet(?: point)?(?: (?:one|two|three|four|five|six|\d))?"
                     r"(?![\w'’-])(?!s\b)[,.:;-]*\s*(?=\w)", re.IGNORECASE)
_LEAD_WORD = re.compile(r"\b(?:steps?|things?|list|how|follow(?:s|ing)?|reasons?|ways?|points?|items?|questions?|here|instructions?|rules?|"
                        r"goals?|priorit\w+|tasks?|topics?|plan|procedure|recipe|to-?do)\b", re.IGNORECASE)


def _value(word: str) -> int:
    w = word.lower()
    if w.isdigit():
        return int(w)
    for table in (NUMBER_WORDS, ORDINALS):
        if w in table:
            return table[w]
    return ORDINALS.get(re.sub(r"ly$", "", w), 0)


def _run(marks: list[re.Match[str]]) -> list[re.Match[str]]:
    """The marks that count 1, 2, 3, ..."""
    out: list[re.Match[str]] = []
    for m in marks:
        if _value(m.group("n")) == len(out) + 1:
            out.append(m)
    return out


def _steps(text: str, where: str) -> tuple[str, list[str], str] | None:
    """(text before, items, text after) for steps that the speaker counted."""
    for pat, least in ((_STEP, 2), (_DIGIT, 2), (_ORDINAL, 3), (_CARDINAL, 3)):
        marks = _run(list(pat.finditer(text)))
        spoken = pat in (_ORDINAL, _CARDINAL)
        if spoken and where == "chat":
            continue
        if pat is _ORDINAL and marks:
            verb = [plain((re.match(r"\w+", text[m.end():]) or [""])[0]) in VERBS for m in marks]
            if not all(m.group("comma") or v for m, v in zip(marks, verb)):
                continue
        ends = list(marks)
        if marks and len(marks) >= 2:
            last = _FINALLY.search(text, marks[-1].end())
            if last and pat is not _DIGIT:
                ends.append(last)
        if len(ends) < least:
            continue
        items, after = [], ""
        for i, m in enumerate(ends):
            stop = ends[i + 1].start() if i + 1 < len(ends) else len(text)
            item = text[m.end(): stop].strip()
            if i == len(ends) - 1:
                parts = sentences(item)
                item, after = (parts[0], item[len(parts[0]):].strip()) if parts else ("", "")
            item = re.sub(r"[\s,;]+(?:and|then|and then)$", "", item).strip(" ,;")
            items.append(re.sub(r"(?<!\.\.)[.]$", "", item))
        limit = 20 if spoken else 40
        if any(not it or len(it.split()) > limit for it in items):
            continue
        if spoken and any(len(sentences(it)) > 1 or plain(it.split()[0]) in PRONOUNS | AUXILIARIES for it in items):
            continue  # an argument in prose: "First, I want to thank everyone. Second, ..."
        return text[: ends[0].start()].rstrip(), items, after
    return None


def _spoken_bullets(text: str) -> tuple[str, list[str], str] | None:
    marks = [m for m in _BULLET.finditer(text)
             if m.group("gap") is None or re.search(r"[.!?:;,\n]", m.group("gap"))
             or plain((re.search(r"([\w'’-]+)$", text[: m.start()]) or [""])[0]) not in DETERMINERS | VERBS | PREPOSITIONS]
    if not marks or (len(marks) == 1 and marks[0].start() != 0):
        return None
    items, after = [], ""
    for i, m in enumerate(marks):
        item = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip()
        if i == len(marks) - 1:
            parts = sentences(item)
            item, after = (parts[0], item[len(parts[0]):].strip()) if parts else ("", "")
        items.append(re.sub(r"(?<!\.\.)[.,;]+$", "", item))
    return (text[: marks[0].start()].rstrip(), items, after) if all(items) else None


def _with_lead(before: str, block: str, after: str) -> str:
    """The text before a list ends in a colon when it announces the list."""
    if before:
        parts = sentences(before)
        last = parts[-1]
        if last[-1] in ",;:" or last[-1].isalnum() or (last[-1] == "." and len(last.split()) <= 14 and _LEAD_WORD.search(last)):
            before = before.rstrip(" .,;:") + ":"
    return (before + "\n" if before else "") + block + ("\n\n" + upper_first(after) if after else "")


_HAS_LIST_LINE = re.compile(r"(?m)^\s*(?:[-*\u2022]|\d+[.)])\s")
_VAGUE = re.compile(r"^(?:some|a few|a couple of|several|these|the following|a bunch of|\d+|two|three|four|five|six|seven|eight)(?: more| other)? "
                    r"(?:things|items|groceries|supplies|ingredients|bits and pieces)$", re.IGNORECASE)
_HEADER = re.compile(r"^(?:(?:okay|ok|so|alright|all right|right|well|now|and|then),? )*(?:here(?:'s| is) )?(?:my |the |our )?(?:shopping|grocery|packing|to-?do|to do) list(?: for [\w' ]{3,30})?[.:]?$", re.IGNORECASE)


_TASK_HEADER = re.compile(r"^(?:my |our )?(?:to-?do|to do|tasks|errands|chores)(?: list)?(?: for)?(?: today| tomorrow| this week| the weekend|"
                          r" (?:mon|tues|wednes|thurs|fri|satur|sun)day)?[.:]$", re.IGNORECASE)


def make_lists(text: str, *, where: str = "", leadins: Iterable[str] | None = None) -> tuple[str, bool]:
    """Turn spoken lists in one paragraph into list lines. Returns (text, fired)."""
    if _HAS_LIST_LINE.search(text) or "\n" in text:
        return text, False
    counted = _steps(text, where)
    if counted:
        before, items, after = counted
        block = "\n".join(f"{i}. {upper_first(it)}" for i, it in enumerate(items, 1))
        return _with_lead(before, block, make_lists(after, where=where, leadins=leadins)[0]), True
    spoken = _spoken_bullets(text)
    if spoken:
        before, items, after = spoken
        return _with_lead(before, _bullets(items), make_lists(after, where=where, leadins=leadins)[0]), True
    leadin_re = _leadin_re(DEFAULT_LIST_LEADINS if leadins is None else leadins)
    parts = sentences(text)
    out, prose, fired, i = "", "", False, 0

    def put(block: str, tight: bool = False) -> None:
        nonlocal out
        out += ("\n" if tight else "\n\n" if out else "") + block

    while i < len(parts):
        s = parts[i]
        found, used = _enumeration(s, where, leadin_re), 1
        if not found and _HEADER.match(s) and i + 1 < len(parts):
            items, joined = _split_items(parts[i + 1])
            if len(items) >= 3 and _good_items(items, 6):
                found, used = (s.rstrip(".: "), items), 2
            else:  # "Shopping list. Milk. Eggs. Bread."
                short = []
                for p in parts[i + 1:]:
                    if len(p.split()) > 5 or not p.endswith(".") or not _good_items([p.rstrip(".")], 5) or _is_task(p):
                        break
                    short.append(p.rstrip("."))
                if len(short) >= 3:
                    found, used = (s.rstrip(".: "), short), 1 + len(short)
        if not found and _TASK_HEADER.match(s):  # "To do today. Call the bank. Pay the rent. Pick up the kids."
            tasks = []
            for p in parts[i + 1:]:
                if len(p.split()) > 8 or not p.endswith(".") or plain(p.split()[0]) not in VERBS:
                    break
                tasks.append(p.rstrip("."))
            if len(tasks) >= 3:
                found, used = (s.rstrip(".: "), tasks), 1 + len(tasks)
        if found:
            lead, items = found
            put((prose + " " if prose else "") + lead + ":\n" + _bullets(items))
            prose, fired = "", True
        else:
            prose += (" " if prose else "") + s
        i += used
    if not fired:
        return text, False
    if prose:
        put(upper_first(prose))
    return out, True


# ---------------------------------------------------------------- paragraphs
_NEW_SUBJECT = re.compile(
    r"^(?:(?:now|okay|ok|so|and|all right|alright|well|then),? )*(?:moving on|on (?:another|a different|a separate|a side|an unrelated|a personal) "
    r"(?:note|subject|topic)|next (?:topic|subject|item|up)\b|new (?:topic|subject)|(?:the )?next (?:thing|topic|subject|point|issue)|"
    r"another (?:thing|topic|point|subject|issue)|(?:the )?(?:second|third|fourth|last|final|other) (?:thing|topic|point|subject|issue)|"
    r"switching (?:gears|topics|subjects)|changing (?:the )?(?:subject|topic)|let's (?:talk about|move on|switch)|"
    r"let me (?:talk about|move on|switch)|as for|regarding|with regards? to|as far as|in other news|turning to|separately|"
    r"now (?:for|about|on to|to) the|in conclusion|to (?:sum up|summarize|wrap up))\b", re.IGNORECASE)
_NEXT_POINT = re.compile(r"^(?:and )?(?:finally|lastly|secondly|thirdly),? ", re.IGNORECASE)
_MAYBE_SUBJECT = re.compile(r"^(?:(?:and|so|but|okay|ok),? )*(?:anyway|by the way|meanwhile|speaking of|"
                            r"one (?:more|last|other) thing|in addition|also),? ", re.IGNORECASE)


def paragraphs(text: str, least_words: int = 35) -> str:
    """A blank line where the speaker announces a new subject. Only in longer text."""
    if "\n" in text or len(text.split()) < least_words:
        return text
    parts = sentences(text)
    groups: list[list[str]] = [[]]
    for i, s in enumerate(parts):
        words = sum(len(x.split()) for x in groups[-1])
        after = parts[i:]
        enough = len(after) >= 2 or len(s.split()) >= 12
        if _NEW_SUBJECT.match(s) and enough and (len(groups[-1]) >= 2 or words >= 15):
            groups.append([])
        elif _NEXT_POINT.match(s) and len(after) >= 2 and len(groups[-1]) >= 2 and words >= 15:
            groups.append([])
        elif _MAYBE_SUBJECT.match(s) and len(after) >= 2 and len(groups[-1]) >= 3 and words >= 25:
            groups.append([])
        groups[-1].append(s)
    return "\n\n".join(" ".join(g) for g in groups if g)


# ---------------------------------------------------------------- everything together
def arrange(text: str, *, app: str = "", phone: bool = False, line_breaks: bool = True, lists: bool = True,
            leadins: Iterable[str] | None = None) -> tuple[str, bool]:
    """Lay out one dictation. Returns (text, whether a list was made).

    Nothing is laid out where a line break does harm: a terminal runs every pasted line, and a game's
    chat box takes only one.
    """
    where = destination(app, phone)
    if not line_breaks or where == "terminal" or not text.strip():
        return text, False
    letter = _letter(text, where)
    before, body, after = letter if letter else ([], text, [])
    fired = False
    blocks = []
    for block in re.split(r"\n{2,}", body):
        if lists:
            block, made = make_lists(block, where=where, leadins=leadins)
            fired = fired or made
        blocks.append(paragraphs(block, 80 if where == "chat" else 35))
    body = "\n\n".join(blocks)
    if not letter and body.startswith(text[:1]) and body == text:
        return text, False
    return "\n\n".join([*before, body, *after]), fired
