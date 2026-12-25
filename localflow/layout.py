"""Layout by rules: letters and e-mails, bulleted and numbered lists, paragraphs in long speech.

It works on text that is already cleaned and only adds line breaks, list marks, a colon before a list
and capitals; the words stay (except spoken marks such as "bullet point" and "step one"). A plain
sentence, a chat message or a search must come out exactly as it went in.
"""
from __future__ import annotations

import itertools
import re
from typing import Iterable

from . import headings
from .goods import GOODS
from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, FUNCTION_WORDS, MODALS, NUMBER_WORDS, ORDERS, ORDINALS, PAST, PREPOSITIONS,
                    PRONOUNS, TITLES, VERBS, WEEKDAYS, is_number, plain, sentences, upper_first)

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
_HELLO = re.compile(r"(?P<word>hi|hello|hey|greetings|good (?:morning|afternoon|evening|day)|"
                    r"(?:morning|afternoon|evening)(?= (?:everyone|everybody|all|team|guys|folks|both|boss|(?-i:[A-Z]))))\b(?P<sep>,?)", re.IGNORECASE)
_WHOM = re.compile(r"to whom(?:soever)? it may concern\b[,.:;]?\s*", re.IGNORECASE)
_NAME_WORDS = {"sir", "madam", "sirs", "team", "all", "everyone", "everybody", "friends", "friend", "neighbors", "neighbours",
               "neighbor", "neighbour", "colleagues", "colleague", "parents", "customers", "customer", "hiring", "manager",
               "committee", "members", "member", "family", "grandma", "grandpa", "mom", "mum", "dad", "folks", "guys", "valued",
               "support", "staff", "students", "teachers", "ladies", "gentlemen", "there", "again", "service", "tenant",
               "tenants", "resident", "residents", "landlord", "editor", "santa", "both", "sis", "bro", "buddy", "buddies", "coach", "coaches", "boss",
               "man", "dude", "babe", "honey", "sweetie", "darling", "kids", "boys", "girls", "gang", "crew", "classmates", "roomies", "people",
               "board", "fellow", "volunteers", "drivers", "players", "club", "clients", "employees", "partners", "guests", "readers", "cousin",
               "auntie", "uncle", "bestie", "love", "my", "building", "group", "class", "choir"} | TITLES
_NOT_DEAR = {"me", "god", "lord", "diary"}
_STRONG_CLOSING = (r"(?:yours )?sincerely(?: yours)?|respectfully yours|(?:with |my )+(?:deepest |heartfelt |sincere |sincerest )?(?:sympathy|condolences|respect)|"
                   r"(?:very )?truly yours|yours (?:truly|faithfully)|faithfully yours|"
                   r"respectfully(?: yours)?|(?:with )?(?:my )?(?:best|kind|kindest|warm|warmest) regards|regards|"
                   r"(?:with )?(?:my )?(?:best|warm|warmest) wishes|cordially|with (?:gratitude|appreciation|thanks)|many thanks")
_WEAK_CLOSING = (r"thanks(?: again| so much| a lot| very much| in advance)?|"
                 r"thanks (?:man|guys|everyone|everybody|all|team|buddy|bro|for (?:your|the|all your|all the) [a-z]+)|"
                 r"thank you(?: again| so much| very much| in advance| for (?:your|all your|the) [a-z]+)?|"
                 r"best|cheers|all the best|love|lots of love|with love|all my love|much love|take care|talk soon|"
                 r"see you soon|warmly|yours|hugs(?: and kisses)?|(?:i )?(?:love|miss) you|speak soon|talk later|thank(?:s| you) for everything|"
                 r"see you(?: there| then| soon| around| tomorrow| tonight| later| all(?: there)?|"
                 r" (?:on |this |next )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)?|(?:bye|goodbye)(?: for now)?|until (?:then|next time)|"
                 r"(?:catch you |talk to you )?later|rock on|(?:sent )?with (?:all )?my love|"
                 r"sent with love|(?:big |lots of )?(?:hugs|kisses)|peace|greetings from [a-z]+|enjoy (?:your|the) [a-z]+|"
                 r"drive safe(?:ly)?|take it easy|keep in touch|good luck|hope to (?:see you|hear from you)(?: soon| there)?|"
                 r"have a (?:great|good|nice|lovely|wonderful) (?:day|evening|weekend|week|trip|one)|safe travels|stay (?:safe|well|warm)|"
                 r"your (?:[a-z]+ )?(?:friend|neighbor|neighbour|son|daughter|brother|sister|cousin|mom|dad|mother|father|nephew|niece|student|colleague|coach)")
_NAME = (r"(?:(?:the )?(?:(?:Mr|Mrs|Ms|Dr|Prof)\.|[A-Z]\.|[A-Z][\w'’-]*)"
         r"(?: (?:and |& |of |the )?(?:[A-Z][\w'’-]*\.?|[a-z]+(?= [A-Z]))){0,4}"
         r"(?: (?:team|family|crew|staff|committee|club|group|office|association|management|department))?)")
_CLOSING = re.compile(
    rf"(?:^|(?<=[.!?])\s+|\s*\n+\s*|(?P<comma>,)\s+(?={_STRONG_CLOSING}))"
    rf"(?P<closing>(?P<strong>(?i:{_STRONG_CLOSING}))|(?i:{_WEAK_CLOSING}))(?=[,.!\s]|$)[,.!]?\s*"
    rf"(?P<name>{_NAME}|(?<=,\s)(?:[a-z][\w'’-]*(?: |(?=[.,\n]|$))){{1,6}}(?:[A-Z][\w'’-]*)?|"
    rf"(?<=\.\s)The(?: [a-z'’-]+){{1,5}}(?=[.\n]|$))?"
    rf"(?P<extra>(?:(?:, |(?: |(?<= ))(?=(?:from|at|with|in|and) )|\. |\n+)[^,.\n]+){{0,5}})[.!]?\s*$")
_ONLY_CLOSING = re.compile(rf"\s*(?:{_STRONG_CLOSING}|{_WEAK_CLOSING})\s*", re.IGNORECASE)
# what may stand in a sign-off after a full stop: a phone number, a house, a room
_CONTACT = re.compile(r"(?:(?:phone|cell|mobile|tel|telephone|fax|office|extension|ext|apartment|suite|room|unit)\b.*)?[\d(+][\w() /+-]*$|\d+ \w[\w ]*$", re.IGNORECASE)
_STREET_LINE = re.compile(r"\d+\w? (?:[A-Z][\w']*|\d+(?:st|nd|rd|th))(?: [A-Z][\w']*)+$")
_POSTSCRIPT = re.compile(r"(?<=[.!?\w])\s+(?P<ps>P\.? ?S\.?,?:? +\S.*)$", re.DOTALL)
_SUBJECT = re.compile(r"^subject(?: line)?(?: is)?[:,.]?\s+(?P<subject>[^.\n]{3,90})[.\n]\s*(?=(?:dear|hi|hello|hey|good|to whom)\b)",
                      re.IGNORECASE)


# who may sign without a name: "Thank you, the tenants of number nine"
_ROLES = {"tenants", "tenant", "management", "team", "staff", "committee", "board", "neighbors", "neighbours", "landlord", "office", "family", "crew",
          "organizers", "desk", "residents", "owners", "owner", "folks", "people", "gang", "guys", "class", "club", "department", "kids", "boys",
          "girls", "parents", "whole", "neighbor", "choir", "band", "volunteers", "teachers", "students", "association", "manager", "building"}


def _greeting(text: str, marked: bool = True) -> tuple[str, str, bool] | None:
    """(greeting line, the rest, whether it is a letter for certain) for text that opens with a greeting.
    `marked=False`: the speech model wrote no comma after it ("Hey team great job on the inventory")."""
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
    where = re.compile(r" (?:in|at|of|from) (?:the |our )?[\w' ]{2,25}(?=,)").match(text, pos)  # "Dear neighbors in building C,"
    if names and where and names[0][0].islower():
        names.append(where.group(0).strip())
        pos = where.end()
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
        if not marked and not mark and not sep and (len(names) == 1 or names and plain(names[0]) in _NAME_WORDS):
            mark = ","
        if not mark or (sep and not names):
            if not sep:
                return None
            names, mark, pos = [], ",", re.compile(r"\s*").match(text, m.end()).end()  # "Good afternoon, I am ..."
        line = first[0].upper() + first[1:]
        if names:
            line += (", " if sep and first.lower().startswith("good") else " ") + " ".join(names)
    return line + ("!" if mark == "!" else ":" if mark == ":" else ","), text[pos:].lstrip(), bool(dear)


def _additions(text: str, strong: bool) -> list[str] | None:
    """The lines after the name (a team, a phone number, an address), or None when this is no sign-off."""
    lines: list[str] = []
    for sep, words in re.findall(r"(, | ?(?=(?:from|at|with|in|and) )|\. |\n+)([^,.\n]+)", text):
        words = words.strip()
        low = [plain(w) for w in words.split()]
        contact = bool(_CONTACT.match(words))
        if not contact:
            if sep == ". " and not re.fullmatch(_NAME, words) or len(low) > 6 or low[0] in VERBS and words[0].islower():
                return None
            if any(w in PRONOUNS | AUXILIARIES and not raw.isupper() or w.endswith("ed") for w, raw in zip(low, words.split())):
                return None
            if words[0].islower() and low[0].endswith("s") and low[0][:-1] in ORDERS | _HAPPENED | {"think", "love"}:
                return None  # "Your brother, Tim, knows more"
            if not strong and not words.split()[0].isupper() and low[0] in FUNCTION_WORDS - {"from", "at", "with", "in", "and", "the", "your"}:
                return None
        if not sep.strip(" "):
            lines.append(" " + words)  # "Ravi from the lab team"
        elif len(lines) > 1 and _STREET_LINE.match(lines[-2]) and not re.match(r"[\d(+]", words):
            lines[-1] += ", " + words  # "88 Lake Drive", then "Dayton, Ohio"
        else:
            lines.append(upper_first(words))
    return lines


_LY_NAMES = {"emily", "lily", "molly", "sally", "kelly", "polly", "holly", "billy", "willy", "beverly", "kimberly", "ally", "nelly", "carly", "elly", "lly", "reilly",
             "ly", "shelly", "tilly", "dolly", "milly", "wally", "charly", "italy", "july", "bradly", "connolly", "family", "assembly"}


def _signature(text: str, hello: str = "") -> tuple[str, list[str], bool, bool] | None:
    """(body, sign-off lines, strong, named) for text that ends with a sign-off. `hello` is the greeting it opens with."""
    m, pos = None, 0
    while m := _CLOSING.search(text, pos):
        pos = m.start() + 1
        name, strong = (m.group("name") or "").strip(), bool(m.group("strong"))
        if not name:
            if m.group("comma") or m.group("extra").strip():
                continue
            end = "," if strong else re.sub(r"\s", "", text[m.end("closing"):])[:1] or "."
            return text[: m.start()], [upper_first(m.group("closing")) + end], strong, False
        low = [plain(w) for w in name.split()]
        if low[0].endswith("ly") and low[0] not in _LY_NAMES or low[0] in ("everyone", "everybody", "again", "folks") and not hello:
            continue  # "Thanks for everything, seriously."
        if not name.split()[0].isupper() and low[0] in (FUNCTION_WORDS - {"the"} | (VERBS - {"mark", "grant"})) - ({"your"} if strong or hello else set()):
            continue
        if not re.search(r"[A-Z]", name[1:] if name.startswith("The ") else name) and (
                not strong and not (hello and low[0] in ("the", "your") and set(low[1:3]) & _ROLES) or set(low) & (PRONOUNS | AUXILIARIES | VERBS | _HAPPENED)
                or any(w.endswith("ed") for w in low)):
            continue
        if not strong and hello and low[0] in {plain(w) for w in hello.split()[1:]} and low[0] not in _NAME_WORDS:
            continue  # "Hey Tom, ... See you there, Tom": spoken to him
        extra = _additions(m.group("extra"), strong)
        if extra is None or any(_ONLY_CLOSING.fullmatch(x) for x in [name.rstrip("."), *extra]):
            continue  # "See you there. Cheers, Ben": the second one is the sign-off
        if extra and extra[0].startswith(" "):
            name += extra.pop(0)
        body = text[: m.start()] + ("." if m.group("comma") else "")
        return body, [upper_first(m.group("closing")) + ",", upper_first(name if name.endswith("Jr.") else name.rstrip(".")), *extra], strong, True
    return None


_LET_ME_KNOW = re.compile(r"\b(?:Let me know|Looking forward|I look forward)\b[^.?!]{3,80}, (?P<name>[A-Z][a-z]+)\.?$")


def _thanks_at_the_end(body: str) -> str:
    """The last sentence when it closes a letter: "Thanks for letting him in.", "Thanks, and sorry for the trouble." """
    last = sentences(body)[-1] if body.strip() else ""
    good = re.match(r"(?:many )?(?:thanks|thank you)\b(?! (?:to|god))[^?]*$", last, re.IGNORECASE)
    return last if good and len(last.split()) <= 14 else ""


def _letter(text: str, where: str) -> tuple[list[str], str, list[str]] | None:
    """(lines before, body, lines after) if the text is a letter or an e-mail."""
    subject = _SUBJECT.match(text)
    rest = text[subject.end():] if subject else text
    ps = _POSTSCRIPT.search(rest)
    main = rest[: ps.start()] if ps else rest
    hello = _greeting(main)
    body = hello[1] if hello else main
    signed = _signature(body, hello[0] if hello else "")
    if not hello:
        hello = _greeting(main, marked=False)
        signed = _signature(hello[1], hello[0]) if hello else signed
        if hello and not (signed and signed[3]):
            hello, signed = None, _signature(main)
        body = hello[1] if hello else main
    thanked = "" if signed and signed[3] or not hello or hello[2] else _thanks_at_the_end(hello[1])
    if thanked:
        signed = (hello[1][: -len(thanked)].rstrip(), [thanked], False, False)
    if hello and not signed and (m := _LET_ME_KNOW.search(hello[1])) and plain(m.group("name")) not in {plain(w) for w in hello[0].split()} | WEEKDAYS:
        signed = (hello[1][: m.start("name")].rstrip(" ,") + ".", [m.group("name")], False, True)
    if ps and not signed:
        ps, signed = None, _signature(hello[1] if hello else rest)
        body = hello[1] + rest[len(main):] if hello else rest
    strong, named = (signed[2], signed[3]) if signed else (False, False)
    inner = (signed[0] if signed else body).strip()
    n = len(inner.split())
    if hello and hello[2]:
        ok = n >= 2
    elif hello:
        ok = (thanked and where != "chat" and n >= 18 and len(sentences(inner)) > 1) or (
            named and (n >= 6 or n > 2 and len(signed[1]) > 2) and not (where == "chat" and not strong)) or (strong and n >= 6) or (where == "mail" and n >= 4)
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
        goods = _run_together(body)
        if len(goods) > 2:
            return goods, True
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
    return _corrected(items), joined


_INSTEAD = re.compile(r"(?:(?:no|oh|oops|wait|sorry|actually|i mean|i meant|make that|or rather|scratch that|correction)(?:[, ]+|$))+", re.IGNORECASE)


def _corrected(items: list[str]) -> list[str]:
    """ "lettuce", "ketchup", "no", "mustard" -> "lettuce", "mustard" (but "no onions" is an item)."""
    out: list[str] = []
    replace = False
    items = [re.sub(r"^(?:next(?: item)?|then|dash|and then|new line)(?:$|,? +(?=(?:a|an|the|some|\d+)\b))", "", it, flags=re.IGNORECASE) for it in items]
    for it in filter(None, items):
        m = _INSTEAD.match(it)
        if m and out and (m.end() == len(it) or "," in m.group(0) or not re.match(r"no\b", it, re.IGNORECASE)):
            it, replace = it[m.end():], True
        if it and replace and plain(it.split()[0]) in PRONOUNS and out[-1].split()[-1].lower() in it.lower():
            out.pop()
            replace = False
            continue  # "onions, no wait, we have onions"
        if it and replace:
            replace = False
            old = out.pop()
            if it.lower() == f"not {old.lower()}" or it.lower() == f"not {old.lower().split()[-1]}":
                continue  # "baked salmon, no wait, not salmon"
            if len(old.split()) > max(3, len(it.split()) + 1):
                it = f"{old}, {m.group(0) if m else 'no, '}{it}"  # "go to the gym twice, no, three times": what goes is not clear
        if out and re.match(r"not (?:the|a|an|too)\b|one (?:with|without)\b", it, re.IGNORECASE):
            it = f"{out.pop()}, {it}"  # "two burgers, one without cheese"
        if out and it.lower() == out[-1].lower():
            continue
        if it:
            out.append(it)
    return out


_UNIT = (r"(?:pounds?|bags?|box(?:es)?|cans?|bottles?|gallons?|dozen|cups?|loaf|loaves|packs?|jars?|cartons?|sticks?|heads?|bunch(?:es)?|"
         r"rolls?|tins?|cases?|tubes?|sheets?|bars?|crates?|pallets?|reams?|tubs?|trays?|pairs?|sets?|slices?|sacks?|kegs?|drums?|buckets?|packets?)")
_AMOUNT = re.compile(rf"(?:(?:some|a|an|the|\d+|half a|one|two|three|four|five|six|ten|twelve)\s+(?:{_UNIT} (?:of )?)?|{_UNIT} of )?", re.IGNORECASE)


def _run_together(body: str) -> list[str]:
    """ "milk eggs bread and orange juice", said without a pause: split if every word is a known grocery."""
    words = body.split()
    items, i = [], 0
    while i < len(words):
        if words[i].lower() == "and" and items:
            i += 1
        amount = len((_AMOUNT.match(" ".join(words[i:]) + " ") or [""])[0].split())
        n = next((n for n in (3, 2, 1) if i + amount + n <= len(words) and " ".join(words[i + amount: i + amount + n]).lower() in GOODS), 0)
        if not n:
            return [body]
        items.append(" ".join(words[i: i + amount + n]))
        i += amount + n
    return items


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
              r"ingredients|steps|options|tasks|topics|priorities|supplies|materials|chores|errands|things (?:to|we|i|you)\b[^,.:;]*?)")
_NOUN_IS = re.compile(rf"^(?P<lead>.*\b{_LIST_NOUN}(?: (?:for|on|of|to|at|from|this|next)\b[^,.:;]*?)?(?:,? (?:today|tomorrow))?"
                      r" (?:is|are|includes?|has|we have|i have))[,:]?\s+(?P<body>\S.*)$", re.IGNORECASE | re.DOTALL)
_COLON = re.compile(r"^(?P<lead>[^:\n]{2,140}):\s+(?P<body>\S.*)$", re.DOTALL)
_WHO = (r"(?:(?:i|we|you)(?:'ll| will| would)?(?: still| also| really| just| probably)* (?:need|have|want|should|must|ought|got)(?: to)?|"
        r"(?:i|we)'(?:ve got|d like|re going|m going) to|"
        r".*\bplease|(?:^|[,.] )(?:(?:please|okay|ok|so|also|and|then|now|let's|remember to|don't forget to|remind me to|make sure to)[ ,]*)*)")
_GETS = re.compile(r"(?!(?:well|better|ready|going|started|back|home|up|out|off|in|on|over|here|there|rid|used|lost|dressed|together|to)\b)", re.IGNORECASE)
_GET = (r"get(?! (?:well|better|ready|going|started|back|home|up|out|off|in|on|over|here|there|rid|used|lost|dressed|together|"
        r"some rest|to)\b)")
_SHOPPING = re.compile(rf"^(?P<lead>.*?{_WHO} ?(?:to )?(?P<verb>{_GET}|buy|pick up|order|pack|purchase|bring|grab))\s+(?P<body>\S.*)$",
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


_COUNTED = re.compile(r"^(?P<lead>(?P<verb>\w+)\b[^:.]*?\b(?P<n>two|three|four|five|six|seven|\d) (?:\w+ ){0,3}?\w+s\b[^:.]{0,80}): (?P<body>.+)$", re.IGNORECASE)
_STOCK = re.compile(r"^(?P<lead>(?:(?:okay|so),? )?(?:we're|i'm|we are) (?:down to|out of|left with|low on)|(?:we|i) (?:still )?have(?: left)?|there(?:'s| are| is)(?: still)?|"
                    r"we(?:'ve| have) got|please order|order|reorder|i need|we need|stock check[,:]|inventory[,:]) (?P<body>.+)$", re.IGNORECASE)
_MEASURED = re.compile(rf"(?:a|an|half an?|\d+|{'|'.join(NUMBER_WORDS)}|some|several)(?: \w+)? {_UNIT} of \w", re.IGNORECASE)
_ASKING = re.compile(r"^(?P<lead>.*\b(?:explains?|covers?|includes?|says?|shows?|lists?|describes?|mentions?|answers?|tell (?:them|people|us|me|him|her|everyone|everybody|guests|parents|visitors))) "
                     r"(?P<body>(?:how|what|where|when|who|why|which)\b.+)$", re.IGNORECASE)
_WANTED = re.compile(r"^(?P<lead>(?:[^,.]{3,40}, |for [^,.]{3,40} )?(?:i|we)(?:'d| would)? (?:want|like|need)) (?P<body>(?!to\b|you\b|it\b).+)$", re.IGNORECASE)


def _announced(sentence: str) -> tuple[str, list[str]] | None:
    """Lists that the words before them promise: "Suggest three games: one that ..., one that ..., and one that ...", "We're down
    to six boxes of gloves, four bottles of ...". Three short things in a row are a sentence, not a list."""
    def pieces(body: str) -> list[str]:
        cut = [c.strip() for c in re.split(r",\s+(?:and |or )?", body.rstrip(". ")) if c.strip()]
        if cut and plain(cut[-1].split()[0]) in _TAIL_START:
            return []  # "..., if that is possible", "..., please"
        return cut if re.search(r", (?:and|or) ", body) else []

    def long_enough(items: list[str], least: float) -> bool:
        return all(len(it.split()) > 1 for it in items) and sum(len(it.split()) for it in items) >= least * len(items) and max(len(it.split()) for it in items) < 15

    m = _COUNTED.match(sentence)
    if m and (plain(m.group("verb")) in ORDERS | {"suggest", "recommend", "name", "compare"} or re.match(r"(?:i|we) (?:want|need)\b", sentence, re.IGNORECASE)):
        items = pieces(m.group("body"))
        if len(items) == _value(m.group("n")) and len(items) > 2 and long_enough(items, 3):
            return m.group("lead"), items
    m = _STOCK.match(sentence)
    if m:
        items = pieces(m.group("body")) or re.split(r", ", m.group("body").rstrip(". "))
        if len(items) > 2 and all(_MEASURED.match(it) for it in items) and (
                re.search(r"(?i)\b(?:down to|out of|left with|low on|order|reorder|check[,:]|inventory[,:])$", m.group("lead")) or all(
                    is_number(it.split()[0]) for it in items)):  # not "I have a box of pens, a stack of paper, and a pair of scissors"
            return m.group("lead").rstrip(",:"), items
    m = _ASKING.match(sentence)
    if m:
        items = pieces(m.group("body"))
        if len(items) > 3 and long_enough(items, 3) and all(plain(it.split()[0]) in ("how", "what", "where", "when", "who", "why", "which") for it in items):
            return m.group("lead"), items
    m = _WANTED.match(sentence)
    if m:
        items = pieces(m.group("body"))
        if len(items) > 3 and long_enough(items, 3.5) and sum(
                plain(it.split()[0]) in ("a", "an", "some", "something", "one") or is_number(it.split()[0]) for it in items) >= len(items) - 1:
            return m.group("lead"), items
    return None


def _enumeration(sentence: str, where: str, leadin_re: re.Pattern[str] | None) -> tuple[str, list[str]] | None:
    """(lead-in, items) if the sentence is a list of things and says so."""
    question = sentence.rstrip().endswith("?")
    plan = re.match(rf"^(?P<lead>(?:my |our )?(?:goals|plans?|agenda|reminders|tasks|chores|errands|to-?dos?) (?:for )?{_WHEN}),? (?P<body>\S.*)$", sentence, re.IGNORECASE)
    if plan and not question:
        orders = _orders_in(plan.group("body"))
        if len(orders) > 2:
            return plan.group("lead"), orders
    title = _TITLE.match(sentence)
    if title and not question and _PLAN.match(title.group("lead") + ".") and not AUXILIARIES & {plain(w) for w in title.group("lead").split()}:
        orders = _orders_in(title.group("body"))  # "Study plan for the exam, review the charts, redo the test, and ..."
        if len(orders) > 2 and all(len(o.split()) > 1 for o in orders):
            return title.group("lead"), orders
    announced = None if question or where == "chat" else _announced(sentence)
    if announced:
        return announced
    words = sentence.rstrip(" .").split()
    for k in range(1, min(6, len(words) - 2)):
        if "," in sentence or plain(words[0]) in VERBS:
            break
        if not _WHAT_THERE_IS.match(sentence) and {plain(w) for w in words[:k]} & (PRONOUNS | AUXILIARIES | MODALS | _HAPPENED | CONJUNCTIONS | {"some"}):
            break
        goods = _run_together(" ".join(words[k:]))
        if len(goods) > (2 if words[k - 1].endswith(":") or re.fullmatch(r"list|snacks|groceries|supplies|stuff|bag|kit|needed|bring|pack|buy|menu|symptoms|tools|chores", words[k - 1], re.IGNORECASE) else 3):
            return " ".join(words[:k]).rstrip(":"), goods  # "Farm stand list corn tomatoes peppers"
    thing_needs = _THING_NEEDS.match(sentence)
    tries: list[tuple[re.Pattern[str], str, int, int]] = [(_COLON, "named", 3, 9), (_HEADING, "named", 3, 6), (_TITLE, "title", 3, 9), (_NOUN_IS, "named", 3, 8)]
    if where != "chat" and not question:
        if leadin_re is not None:
            tries.append((leadin_re, "phrase", 3, 6))
        tries += [(_SHOPPING, "shopping", 3, 6), (_TASKS, "tasks", 4, 8), (_NEED, "need", 4, 6)]
    elif leadin_re is not None and re.search(r"\blist\b|\bfollowing\b", sentence, re.IGNORECASE):
        tries.append((leadin_re, "phrase", 3, 6))
    if thing_needs and where != "chat" and sum(plain(it.split()[0]) in DETERMINERS or is_number(it.split()[0])
                                                for it in _split_items(thing_needs.group("body"))[0] if it) > 1:
        tries.append((_THING_NEEDS, "need", 4, 6))
    for pat, how, least, max_words in tries:
        m = pat.match(sentence)
        if not m:
            continue
        lead, body = m.group("lead").rstrip(" ,:"), m.group("body")
        heading = pat is _COLON and (_is_heading(lead) or bool(re.match(r"(?:before|after|when|once|if) (?:i|we|you)\b", lead, re.IGNORECASE)) and all(
            plain(c.split()[0]) in ORDERS for c in re.split(r", (?:and )?", body) if c.split()))
        if pat is _COLON and not _ANNOUNCES.search(lead) and (not heading or re.search(r";|\betc\b|^\w+ly,", body)):
            continue
        kind = _KIND_OF_THING.match(body) if re.search(r"\bfollowing$", lead, re.IGNORECASE) else None
        if kind:
            lead, body = f"{lead} {kind.group('kind')}", body[kind.end():]
        items, joined = _split_items(body)
        if len(items) > 1 and plain((items[-1].split() or [""])[0]) in _TAIL_START and pat is not _COLON:
            continue  # "a room with a view, a quiet floor, and a late checkout, if that is possible"
        if len(items) > 3 and (_VAGUE.match(items[0]) or re.match(r"the following(?: \w+)?$", items[0], re.IGNORECASE)):
            lead, items = f"{lead} {items[0]}", items[1:]  # "I need a few things, milk, eggs, and bread"
        if heading and not _ANNOUNCES.search(lead) and all(len(it.split()) == 1 for it in items) and plain(lead.split()[0]) in ("my", "his", "her", "the"):
            continue  # "My verdict: good, cheap, and useful"
        if heading and not _ANNOUNCES.search(lead) and not lead.split()[0].endswith("s") and not (
                _TITLES_OF_LISTS & {plain(w) for w in lead.split()}) and len(items) < 4 and not re.search(r", (?:and|or) ", body):
            continue
        if heading and question and "question" in lead.lower() and all(plain(it.split()[0]) in _ASKS | ORDERS for it in items if it):
            items = [it.rstrip("?") + ("?" if plain(it.split()[0]) in _ASKS else "") for it in items]
        doing = [plain(it.split()[0]).endswith("ing") and len(it.split()) > 1 for it in items if it]
        if any(doing) and not all(doing) and (pat is leadin_re or pat is _NOUN_IS and len(items[0].split()) == 1) or pat is not _COLON and re.search(r"\bare$", lead) and any(
                re.match(r"\w{3,}ed(?:$| (?:at|by|in|on|and|for|to|from|the|with)\b)", it) for it in items):
            continue  # "along with the following text, making it ...", "The items are packed, labeled, and shipped"
        if doing and all(doing) and pat is _NOUN_IS and re.search(r"\bincludes?$", lead):
            continue  # "Tasks for the intern include sorting the mail, scanning contracts, and ordering pens"
        if any(doing) and pat is not _COLON and plain(lead.split()[0]).endswith("ing") and not re.search(r"(?i)\blist\b", lead):
            continue  # "Answering questions, helping others, and improving the manuals are welcome"
        if any(re.fullmatch(rf"(?:number|item|step) (?:{_COUNT})", it, re.IGNORECASE) for it in items):
            continue
        starts = [plain(it.split()[0]) in VERBS | _HAPPENED for it in items if it]
        if pat is leadin_re and len(items[-1].split()) > 1 and starts[-1:] == [True] and sum(starts) == 1:
            continue  # "The following people, my boss, my wife, and my dog, know the truth"
        if pat is _NOUN_IS and any(re.match(r"(?:\w+(?:less|ful|ous|able|ive|ic|ing)|very|mostly|too|quite)$|(?:very|mostly|too|quite) ", it) for it in items):
            continue  # "Things to do in Rome are endless, exciting, and mostly free."
        if pat is _NOUN_IS and re.match(r"(?:given|made|kept|taken|done|shown|written|held|due|not|also|now|always|very|too|so|up|well)\b", body, re.IGNORECASE):
            continue  # "Priority is given to ..."
        if how == "phrase" and lead.lower().endswith("following") and not kind and not re.search(r"(?i)following[,:]", sentence) and max(
                len(it.split()) for it in items) > 3:
            continue
        if len(items) < least or not (_good_items(items, max_words) or heading and _loose(items, lead, body) or how == "title") or len(lead.split()) > 25:
            continue
        if how == "named" and pat is _COLON:
            return lead, items
        if how == "phrase" and (re.match(_LIST_DOES, body, re.IGNORECASE) or lead.lower().endswith(" get") and (
                not _GETS.match(body) or any(it.lower().startswith("get ") for it in items[1:]))):
            continue  # "I need to get up, get dressed, and get going"
        if how == "title" and sum(it.lower().startswith("next ") for it in re.split(r", (?:and )?", body)) > 2:
            return lead, [re.sub(r"(?i)^next ", "", it) for it in re.split(r", (?:and )?", body.rstrip(". "))]  # "Party, next balloons, next candles"
        if how == "title":
            items = _titled(lead, items, question)
            if items:
                return _own_item(lead, items)
            continue
        if re.search(r"\bsteps\b", lead, re.IGNORECASE) and all(len(it.split()) == 1 for it in items):
            continue  # "The steps are steep, slippery, and dark."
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
_NO_HEADING = {"thing", "note", "question", "point", "idea", "problem", "answer", "answers", "truth", "result", "reason", "news", "verdict", "opinion",
               "advice", "warning", "fact", "lesson", "line", "example", "tip", "word", "words", "colors", "said", "says", "asked", "motto", "rule", "up",
               "kids", "eyes", "sales"}


def _is_heading(lead: str) -> bool:
    """A few words that name several things and say nothing about them: "Tools for tomorrow", "Reasons we're switching"."""
    low = [plain(w) for w in lead.split()]
    if _HEADER.match(lead + "."):
        return True
    if re.fullmatch(r"(?:people|friends|things|guests|places|kids) (?:who|that)(?: [\w']+){1,5}|[\w' ]{3,40} (?:needed|required|left|missing|included)", " ".join(low)):
        return True
    if not 1 <= len(low) <= 9 or "(" in lead or _NO_HEADING & set(low) or low[0] in PRONOUNS | AUXILIARIES | CONJUNCTIONS | VERBS - {"open"}:
        return False
    many = low[0].endswith("s") and low[0] not in FUNCTION_WORDS | VERBS or _TITLES_OF_LISTS & set(low) or low[0] == "stuff"
    if len(low) == 1 and low[0] in ("workout", "breakfast", "lunch", "dinner", "dessert", "equipment", "luggage", "budget"):
        return True
    if len(low) == 1 and not many and low[0] not in WEEKDAYS | {"today", "tomorrow", "tonight"}:
        return False
    if low[0] in ("on", "in", "for", "at"):
        return low[-1] in ("today", "tonight", "tomorrow", "menu", "list", "agenda", "week")
    subject = PRONOUNS & set(low)  # "Things I want to ask", but not "The flag has three colors", "This is what he said"
    return bool(many) and low[1:2] != ["is"] or not (subject or (AUXILIARIES | MODALS | _HAPPENED - {"work", "cost"}) & set(low) or any(w.endswith("ed") for w in low))


def _loose(items: list[str], lead: str, body: str) -> bool:
    """Items that say more than a name ("the back door doesn't close"), fine below a heading with a colon."""
    first = [plain(it.split()[0]) for it in items if it.split()]
    if len(first) < len(items) or any(len(it.split()) > 12 or re.search(r"[()\[\]{}=\"\u201c]|--", it) for it in items):
        return False
    if first[0] in PREPOSITIONS or set(first) & {"and", "but", "so", "or", "then", "such"}:
        return False
    if len(lead.split()) == 1 and set(first) & PRONOUNS:
        return False  # "Dinner: we eat at six, we leave at seven"
    known = _TITLES_OF_LISTS & {plain(w) for w in lead.split()} or _WHAT_THERE_IS.match(lead)
    if not re.search(r", (?:and|or) ", body) and not known:
        return False  # where the last item begins is not clear
    if known:
        return True
    return len({w in ORDERS for w in first}) == 1 or not first[0] in ORDERS  # "One more thing: bring your badge, your keys, and a coat"


_COUNT = "|".join([*(w for w in NUMBER_WORDS if w not in ("zero",)), r"\d{1,2}"])
_AT = r"(?:^|(?<=[.!?:;,\n])\s*|(?<=\band)\s+|(?<=\bthen)\s+|(?<=\bare)\s+(?=first,))"
_STEP = re.compile(rf"{_AT}(?:and |then )?(?P<kind>step|number|item)(?: number)? (?P<n>{_COUNT})\b(?:[,.:;) -]+|$)(?:(?:is|would be) (?:to )?)?", re.IGNORECASE)
_DIGIT = re.compile(r"(?:^|(?<=[.!?:;,\n])\s+)(?P<n>\d{1,2})[.)] +(?=[A-Za-z])")
_ORDINAL = re.compile(rf"{_AT}(?:and |then |the )?(?P<n>{'|'.join(ORDINALS)}|firstly|secondly|thirdly|fourthly)(?P<of> of all)?"
                      r"(?P<comma>[,:])? +(?=\w)", re.IGNORECASE)
_CARDINAL = re.compile(rf"(?:^|(?<=[.!?:\n])\s+)(?P<n>{_COUNT})[,:.] +(?=\w)", re.IGNORECASE)
# said without any pause: "How to make tea step one boil the water step two ..."; "Items for today one, parking, two, ..."
_STEP_RUN = re.compile(rf"(?:^|\s+)(?:and |then )?step (?P<n>{_COUNT})\b[,.:]? +(?=\w)", re.IGNORECASE)
_ITEM_RUN = re.compile(rf"(?:^|[,.:]?\s+)(?:and )?(?:item|number)(?: number)? (?P<n>{_COUNT})\b[,.:]? +(?=\w)", re.IGNORECASE)
_COUNT_RUN = re.compile(rf"(?:^|[,:]? +)(?:and )?(?P<n>{_COUNT}), +(?=[a-z])", re.IGNORECASE)
_FINALLY = re.compile(r"(?:^|(?<=[.!?;,\n])\s+)(?:and )?(?:finally|lastly|last),? +(?=\w)", re.IGNORECASE)
_BULLET = re.compile(r"(?:^|(?P<gap>[.!?:;,]?\s+))(?:and )?(?:(?:first |next |new |another |last )?bullet(?! points\b)(?: point)?(?P<n> (?:one|two|three|four|five|six|\d))?|"
                     r"(?P<item>(?:first|next|new|another|last) item(?=[,:.])|next item(?= [a-z])))"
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


def _asked(before: str, items: list[str]) -> bool:
    """Are the items questions, below a title that says so?"""
    return "question" in before.lower() and all(plain(it.split()[0]) in _ASKS for it in items if it)


def _steps(text: str, where: str) -> tuple[str, list[str], str] | None:
    """(text before, items, text after) for steps that the speaker counted."""
    for pat, least in ((_STEP, 2), (_DIGIT, 2), (_ORDINAL, 3), (_CARDINAL, 3), (_STEP_RUN, 3), (_ITEM_RUN, 3), (_COUNT_RUN, 3)):
        marks = _run(list(pat.finditer(text)))
        spoken = pat not in (_STEP, _DIGIT)
        if spoken and where == "chat":
            continue
        if pat is _ORDINAL and marks:
            verb = [plain((re.match(r"\w+", text[m.end():]) or [""])[0]) in ORDERS for m in marks]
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
            if "question" in text[: ends[0].start()].lower() and re.search(r"\bis\s*$", m.group(0)):
                item = "is " + item  # "number three, is swimming okay?"
            item = re.sub(r"[\s,;]+(?:and|then|and then)$", "", item).strip(" ,;")
            item = re.sub(rf"^(?:step|number|item) {re.escape(m.group('n'))}\b[,.:]? *", "", item, flags=re.IGNORECASE) if pat is _STEP else item  # said twice
            items.append(re.sub(r"(?<!\.\.)[.]$", "", item))
        limit = 20 if spoken else 40
        if any(not it or len(it.split()) > limit for it in items):
            continue
        if pat in (_STEP, _ITEM_RUN) and any(re.match(r"(?:item|number)", m.group(0).strip(" ,.:;"), re.IGNORECASE) for m in marks) and any(
                plain(it.split()[0]) in PREPOSITIONS | CONJUNCTIONS | AUXILIARIES - {"be"} for it in items) and not _asked(text[: marks[0].start()], items):
            continue  # "We are number one in sales, number two in service"
        if pat is _STEP and marks[0].group("kind").lower() == "item" and re.search(r"\b(?:is|would be)\s*$", marks[0].group(0)):
            continue  # "Item one is broken, item two is missing"
        if pat is _STEP and len(marks) < 3 and marks[0].group("kind").lower() == "number" and not text[: marks[0].start()].strip() and not all(
                re.search(r"[,.:;]\s*$", m.group(0)) for m in marks):
            continue  # "Number one is my favorite and number two is a close second", "Number one won, number two lost"
        if pat is _STEP and all(re.search(r"\b(?:is|would be)\s*$", m.group(0)) for m in marks) and any(len(it.split()) == 1 for it in items):
            continue  # "Step one is easy, step two is not."
        if spoken and any(len(sentences(it)) > 1 or plain(it.split()[0]) in PRONOUNS | AUXILIARIES for it in items):
            continue  # an argument in prose: "First, I want to thank everyone. Second, ..."
        if pat is _STEP_RUN and not all(plain(it.split()[0]) in ORDERS for it in items) or pat is _COUNT_RUN and (
                not _good_items(items, 8) or any(is_number(it.split()[0]) for it in items)):
            continue
        if _asked(text[: ends[0].start()], items):
            items = [it.rstrip("?") + "?" for it in items]
        return text[: ends[0].start()].rstrip(), items, after
    return None if where == "chat" else _in_order(text)


_DASHED = re.compile(r"(?:^|(?<=[\w.,:;!?]))\s*(?:^|\s)- (?=\w)")


def _dashes(text: str) -> tuple[str, list[str], str] | None:
    """Items that were announced with "dash": "Findings: - cracked tile - blocked exit", "- call the bank. - renew the passport."
    """
    marks = list(_DASHED.finditer(text))
    before = text[: marks[0].start()].strip() if marks else ""
    last = sentences(before)[-1] if before else ""
    title = last.rstrip(".,: ")
    if len(marks) < 2 or before and not last.endswith(":") and (
            len(marks) < 3 or not (_is_heading(title) or _WHAT_THERE_IS.match(title) or _HEADER.match(title + "."))):
        return None  # "The room - the small one - is free"
    items = [text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip() for i, m in enumerate(marks)]
    for i, it in enumerate(items[:-1]):
        if len(sentences(it)) == 2 and len(sentences(it)[1].split()) < 4:  # "Pros - quiet street - low rent. Cons - long commute"
            items = [*items[: i], text[marks[i].end():].strip()]
            break
    parts = sentences(items[-1])
    items[-1], after = parts[0] if parts else "", " ".join(parts[1:])
    items = [re.sub(r"(?<!\.\.)[.,;]+$", "", it) for it in items]
    return (before, items, after) if all(it and len(it.split()) < 16 for it in items) else None


_LETTERED = re.compile(r"(?:(?<=[,:.;])|(?<=\w))\s+(?:and |or )?(?P<n>[A-F])[,.:)]? (?=\w)")


def _letters(text: str) -> tuple[str, list[str], str] | None:
    """Choices with a letter: "Logo choices: A the blue wave, B the red anchor, C the plain text." """
    marks: list[re.Match[str]] = []
    for m in _LETTERED.finditer(text):
        if m.group("n") == "ABCDEF"[len(marks): len(marks) + 1]:
            marks.append(m)
    if len(marks) < 3 or not re.search(r"(?::|\b(?:is|are|choices|options))$", text[: marks[0].start()]):
        return None  # "Vitamin A helps the eyes, B helps the nerves"
    items = [text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip() for i, m in enumerate(marks)]
    parts = sentences(items[-1])
    items[-1], after = parts[0], " ".join(parts[1:])
    items = [it.strip(" ,;.") for it in items]
    if any(not it or len(it.split()) > 10 or plain(it.split()[0]) in PREPOSITIONS | AUXILIARIES | CONJUNCTIONS for it in items):
        return None
    return text[: marks[0].start()], items, after


_ORDER = re.compile(r"(?:(?:^|(?<=[.!?:\n]) +)(?:and )?(?P<word>first(?: of all)?|next|then|after that|afterwards|finally|lastly|last)|(?<=,) +(?P<begin>first))"
                    r"(?P<comma>,)? +(?=[a-z])", re.IGNORECASE)
_ORDER_INSIDE = re.compile(r"(?:^|(?<=[.!?:,\n]) +)(?:and |then )?(?P<word>first(?: of all)?|next|then|after that|finally|lastly|last)(?P<begin>\x00)?"
                           r"(?P<comma>,)? +(?=[a-z])", re.IGNORECASE)
_TO_THE_THING = re.compile(r"(?!\w+(?:ed|ing|ly)\b)[a-z]+ (?:out |off |on |up |in |down )?(?:the|your|an?|it|them|all|any|each|both|some|\d+)\b", re.IGNORECASE)


def _is_order(m: re.Match[str], text: str) -> bool:
    rest = text[m.end():]
    word = plain(re.match(r"[\w'’-]+", rest).group(0))
    return word in ORDERS or bool(m.group("comma")) and word not in FUNCTION_WORDS and bool(_TO_THE_THING.match(rest))


def _in_order(text: str) -> tuple[str, list[str], str] | None:
    """Steps that are told in order: "First, open the hood. Next, find the dipstick. Finally, wipe it clean." """
    marks = list(_ORDER.finditer(text))
    if len(marks) < 3:  # one sentence: "First, sand it, next, wipe it off, and finally, let it dry"
        inside = list(_ORDER_INSIDE.finditer(text))
        marks = inside if len(inside) > 3 or len(inside) > 2 and text[: inside[0].start()].rstrip().endswith(":") or len(inside) > 2 and sum(bool(m.group("comma")) for m in inside) > 1 else marks
    k = next((k for k, m in enumerate(marks) if (m.group("begin") or m.group("word")).lower().startswith("first")), None)
    if k is None:
        return None
    marks = [marks[k], *(m for m in marks[k + 1:] if not m.group("begin"))]
    if len(marks) < 3 or not all(_is_order(m, text) for m in marks) or (marks[-1].group("word") or "").lower() == "last" and not marks[-1].group("comma"):
        return None
    items, after = [], ""
    for i, m in enumerate(marks):
        parts = sentences(text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)])
        if i == len(marks) - 1:
            parts, after = parts[:1], " ".join(parts[1:])
        if not parts or len(parts) > 2 or any(len(p.split()) > 25 or p.endswith("?") for p in parts) or len(parts) == 2 and plain(
                parts[1].split()[0]) not in ORDERS:
            return None
        items.append(re.sub(r"(?<!\.\.)[.,]$", "", " ".join(parts)))
    return text[: marks[0].start()].rstrip(), items, after


def _spoken_bullets(text: str) -> tuple[str, list[str], str] | None:
    marks = [m for m in _BULLET.finditer(text)
             if m.group("gap") is None or re.search(r"[.!?:;,\n]", m.group("gap"))
             or plain((re.search(r"([\w'’-]+)$", text[: m.start()]) or [""])[0]) not in DETERMINERS | VERBS | PREPOSITIONS]
    if not marks or len(marks) == 1 and (marks[0].start() != 0 or not re.match(r"(?i)bullet(?: point\b|[,.:])", text)) or (
            all(m.group("item") for m in marks) and len(marks) < (2 if re.search(r"item[,:.]", text) else 3)):
        return None  # "Bullet trains are fast."
    counted = [_value((m.group("n") or "").strip()) for m in marks] == list(range(1, len(marks) + 1))
    items, after = [], ""
    for i, m in enumerate(marks):
        item = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip()
        if i == len(marks) - 1:
            parts = sentences(item)
            item, after = (parts[0], item[len(parts[0]):].strip()) if parts else ("", "")
        if m.group("n") and not counted:
            item = m.group("n").strip() + " " + item  # "bullet one minute of planking"
        if i + 1 < len(marks) and (marks[i + 1].group("gap") or "").startswith("?"):
            item += "?"
        items.append(re.sub(r"(?<!\.\.)[.,;]+$", "", item))
    return (text[: marks[0].start()].rstrip(), items, after) if all(items) else None


def _with_lead(before: str, block: str, after: str) -> str:
    """The text before a list ends in a colon when it announces the list."""
    if before:
        parts = sentences(before)
        last = parts[-1]
        if len(parts) > 1 and _is_heading(last.rstrip(" .,;:")):
            before = " ".join(parts[:-1]) + "\n\n" + last
        if last[-1] in ",;:" or last[-1].isalnum() or (last[-1] == "." and len(last.split()) <= 14 and _LEAD_WORD.search(last)):
            before = before.rstrip(" .,;:") + ":"
    return (before + "\n" if before else "") + block + ("\n\n" + upper_first(after) if after else "")


_HAS_LIST_LINE = re.compile(r"(?m)^\s*(?:[-*\u2022]|\d+[.)])\s")
_VAGUE = re.compile(r"^(?:some|a few|a couple of|several|these|the following|a bunch of|\d+|two|three|four|five|six|seven|eight)(?: more| other)? "
                    r"(?:things|items|groceries|supplies|ingredients|bits and pieces)$", re.IGNORECASE)
_OK_SO = r"(?:(?:okay|ok|so|alright|all right|right|well|now|and|then),? )*"
_WHEN = r"(?:(?:the |this |next |my |our )?(?:weekend|week|party|trip|office|house|kitchen|day|month|today|tomorrow|tonight|then|(?:mon|tues|wednes|thurs|fri|satur|sun)day))"
_HEAD = (r"(?:checklist|agenda|topics|reminders|medications|(?:shopping|grocery|packing|guest|wish|supply|to-?do|to do|task) list|"
         r"groceries|ingredients|supplies|materials|errands|chores|tasks|to-?do(?: before| after)?|to do(?: before| after)?)")
# a heading that is a sentence of its own: "Shopping list for Friday.", "Things I have to finish today."
_HEADER = re.compile(rf"^{_OK_SO}(?:here(?:'s| is| are) )?(?:(?:my|the|our) )?(?:{_HEAD}(?: (?:for|from|at|on) [\w' ]{{3,30}}| {_WHEN})?|"
                     r"(?:the )?(?:things|what) (?:to|we|i|you)\b(?=[\w' ]*\b(?:to|need|must|should|want|get|buy|do|bring|pack)\b)[\w' ]{2,45})[.:]$", re.IGNORECASE)
_LIST_DOES = r"(?:keep|need|include|say|show|look|get|grow|goe|come|contain|cover|start|end|read|seem|run|make|help|change)s\b"  # "my list needs work"
# a heading that runs on into the items: "Shopping list 2 pounds of chicken, a bag of rice, ..."
_HEADING = re.compile(rf"^(?P<lead>{_OK_SO}(?:(?:here(?:'s| is) )?(?:(?:my|our) )?(?:(?:shopping|grocery|packing|guest|to-?do|to do) list|ingredients|groceries|homework)|"
                      rf"(?!(?:the|a|an|my|our|your|his|her|their|this|that|make|keep|see) )(?:[a-z]+ ){{1,2}}list(?= (?![a-z]+s )[a-z]+ [a-z]+,)|"
                      rf"(?:my |[a-z]+day's |tomorrow's )(?:tasks|errands|chores)(?=,))"
                      rf"(?: for {_WHEN})?),? (?!{_LIST_DOES})(?P<body>\S.*)$", re.IGNORECASE | re.DOTALL)
# "Bring the following documents your license, a pay stub, ...": the kind of thing belongs to the heading
_BARE_TITLE = re.compile(rf"^{_OK_SO}(?:(?!(?:the|this|that|these|a|an|make|no|good|great|any)\b)[\w']+ ){{0,3}}(?:list|order|notes|tickets|supplies|inventory|sides|snacks|homework|features|"
                         rf"reminders|items|tasks|parts|materials|assignments|menu|plants|books|questions|"
                         rf"(?!thanks|leads)[a-z]+s to [a-z]+|(?!thanks|this|is|was|has|yes)[a-z]+s (?:for (?:the|my|our)|i|we) [\w' ]{3,30})(?: (?:for|from|at|on) [\w' ]{{3,30}}| {_WHEN})?[.:]$", re.IGNORECASE)
_TWO_WORDS = re.compile(r"^[A-Z][a-z]+ [a-z]+[.]$")  # "Camping gear.", and then only names of things
_KIND_OF_THING = re.compile(r"^(?P<kind>(?:[a-z]+ )?[a-z]+s)[,:]? (?=(?:an?|the|your|my|our|his|her|their|\d+|one|two|three)\b|[A-Z])")


# a title and its items in one breath: "Symptoms since Monday, fever, dry cough, headache, and trouble sleeping."
_TITLE = re.compile(rf"^{_OK_SO}(?P<lead>[^,.:;?!\n]{{4,70}}), (?P<body>[^\n]+)$", re.IGNORECASE)
_THING_NEEDS = re.compile(r"^(?P<lead>(?:the|my|our) (?:[a-z]+ ){1,3}(?:still |also )?needs?) (?!to\b)(?P<body>\S.*)$", re.IGNORECASE | re.DOTALL)
_EVENT = r"meeting|party|trip|store|shop|festival|class|test|exam|lunch|dinner|weekend|week|project|office|call|review|wedding|shower|event|game|visit|season|show|move"
_TITLES_OF_LISTS = {"ideas", "goals", "plan", "recipe", "recap", "order", "tickets", "features", "inventory", "homework", "kit", "highlights", "pros", "cons", "sides", "snacks", "assignments",
                    "agenda", "menu", "list", "checklist", "questions", "notes", "symptoms", "bugs", "issues", "problems", "reminders", "topics", "medications", "medicines",
                    "updates", "rules", "goals", "requirements", "chores", "errands", "tasks", "supplies", "ingredients", "materials", "parts", "tools"}
_WHAT_THERE_IS = re.compile(r"(?:the )?(?:things|people|stuff|places|items) (?:to|i|we|i'm|we're|you|that)\b|here(?:'s| is) what\b|what (?:we|i) (?:still )?need\b|"
                            r"the following [a-z ]+$", re.IGNORECASE)
_HAPPENED = {"went", "came", "got", "took", "made", "sold", "rose", "fell", "grew", "ran", "left", "felt", "kept", "lost", "won", "get", "go", "come", "make",
             "take", "live", "work", "said", "say", "know", "want", "need", "cost", "bring"}
_ASKS = {"what", "when", "where", "who", "why", "how", "which", "can", "could", "should", "would", "will", "is", "are", "do", "does", "did", "has", "have"}


_ENDS_WELL = re.compile(rf"(?:(?:\b(?:for|from|to|at|on|in|before|after) )(?:(?:the|my|our|this|next) )?\w+(?: (?:{_EVENT}))?|\b(?:list|checklist|supplies|gear|snacks|{_EVENT}))$", re.IGNORECASE)


def _own_item(lead: str, items: list[str]) -> tuple[str, list[str]]:
    """The first item may have run into the title: "Things to bring to the potluck paper plates, a cooler, ..." """
    words = lead.split()
    k = next((k for k in (3, 2, 1) if len(words) - k > 1 and " ".join(words[-k:]).lower() in GOODS), 0)
    if k and plain(words[-k - 1]) not in FUNCTION_WORDS and _ENDS_WELL.search(" ".join(words[:-k])):
        return " ".join(words[:-k]), [" ".join(words[-k:]), *items]
    return lead, items


def _titled(lead: str, items: list[str], question: bool) -> list[str]:
    """The items below a title that ends in a comma, or [] when the whole may be an ordinary sentence
    ("Prices for gas, food, and rent went up")."""
    low = [plain(w) for w in lead.split()]
    first = [plain(it.split()[0]) for it in items]
    about = bool(_WHAT_THERE_IS.match(lead) or _HEADER.match(lead + "."))
    known = low[0] in _TITLES_OF_LISTS or low[-1] in _TITLES_OF_LISTS and low[0] not in DETERMINERS - {"my", "our"} | VERBS
    if question:
        ask = "questions" in low and all(w in _ASKS for w in first)
        return [it.rstrip("?") + "?" for it in items] if ask else []
    if "(" in lead or any(len(it.split()) > 9 for it in items) or first[0] == "such":
        return []
    if set(first) & (_BAD_START - {"i", "you"}) or {first[0], first[-1]} & PREPOSITIONS:
        return []
    whole = {plain(w) for it in items for w in it.split()} & (_HAPPENED | AUXILIARIES | MODALS | {"we", "i"}) or any(
        plain(w).endswith("ed") for w in items[-1].split()[1:])
    if re.search(r"\b(?:for|from|at|on|in) (?:the|my|our) \w+ \w+ \w+", lead) and not re.search(rf"\b(?:{_EVENT})$", lead) and _own_item(lead, items)[0] == lead:
        return []  # the first item may be in it: "Supplies for the classroom glue sticks, markers, ..."
    if sum(w in ORDERS for w in first) > 1 and any(w in ORDERS and low[k - 1] not in ("to", "the", "a", "my", "our") for k, w in enumerate(low) if k > 1):
        return []  # "Goals for the garden finish the fence, clean out the shed": the title took the first one
    if len(low) > 3 and _own_item(lead, items)[0] == lead and any(
            _known(" ".join(low[-n:])) and low[-n - 1] not in FUNCTION_WORDS for n in (1, 2)):
        return []  # "What I need from the hardware store half inch screws, ..."
    if low[0] not in _TITLES_OF_LISTS and "to" in low and not low[-1] == "do" and first[0] in ORDERS and not about:
        return []  # "Class with methods to open, read, write, and close files"
    if lead.lower().startswith("the following") and first[-1] in VERBS | _HAPPENED and first[0] not in VERBS | _HAPPENED:
        return []  # "The following people, my boss, my wife, and my dog, know the truth"
    if about or low[0].endswith("s") and low[0] not in FUNCTION_WORDS | VERBS and low[1:2] and low[1] in ("we", "i", "to") and not whole:
        return items  # "Tools we need on the truck, a circular saw, ..."
    if set(low) & (AUXILIARIES | MODALS | PRONOUNS | CONJUNCTIONS - {"since"}):
        return []
    if len(low) < 4 and len(items) > 3 and not whole and _all_goods(items) and not _known(low[-1]) and low[0] not in FUNCTION_WORDS | VERBS:
        return items  # "Hardware store, sandpaper, masking tape, primer, two paint rollers"
    if not known and not (low[0].endswith("s") and low[0] not in FUNCTION_WORDS | VERBS):
        return []
    if lead.split()[-1][0].isupper() and items[0][0].isupper():
        return []  # "Gifts for Mom, Dad, and Sue ..."
    if " for " in lead and len(items) > 3 and not whole and sum(it.lower() in GOODS for it in items) * 2 >= len(items):
        return items  # "Fruit for the salad, strawberries, grapes, ..."
    if not whole and re.search(r"[a-z]s to [a-z]+$", lead):
        return items  # "Paint colors to sample, white dove, sea salt, and pale oak"
    if known:
        return items if len(low) > 1 or len(items) > 3 else []
    return items if len(items) > 3 and len(low) > 2 and low[1] in ("for", "to", "since", "from", "on") and not whole else []


def _known(name: str) -> bool:
    return name.lower() in GOODS or name.lower() + "s" in GOODS


def _all_goods(items: list[str]) -> bool:
    """Are most of these things that people put on lists?"""
    return sum(_known(it[_AMOUNT.match(it).end():]) for it in items) * 3 >= len(items) * 2


_NOTES = re.compile(r"^(?:things to (?:tell|ask|say|know|remember)\b[\w' ]{0,30}|(?:(?:my|our|some|the) )?(?:[a-z]+ )?(?:notes|issues|questions|reminders|bugs|"
                    r"problems|updates|rules|goals|action items|highlights|requirements|changes|recap|minutes|takeaways)"
                    r"(?: (?:for|from|about|on|with) [\w' ]{3,40})?)[.:]$", re.IGNORECASE)


def _under_notes(heading: str, parts: list[str]) -> list[str]:
    """ "Notes for the sitter. Bedtime is at 8. No screens after dinner. Call me if he coughs." Every sentence is a note."""
    if not _NOTES.match(heading) or plain(heading.split()[0]) in _PRAISE | VERBS - {"open", "call", "visit", "work", "test"} or not 3 <= len(parts) <= 12:
        return []
    if not heading.endswith(":") and not re.search(r" (?:for|from|about|on|with|to) ", heading) and any(plain(p.split()[0]) in PRONOUNS for p in parts):
        return []  # "The rules. They matter. We follow them."
    if AUXILIARIES & {plain(w) for w in heading.split()} or any(len(p.split()) > 11 for p in parts) or "questions" in heading.lower() and not all(p.endswith("?") for p in parts):
        return []
    return [p.rstrip(".") for p in parts]


_NOT_AN_ITEM = _BAD_START | {"no", "because", "whatever", "anything", "nothing", "just", "only", "if", "unless", "except", "since", "especially", "preferably"}
_PRAISE = {"good", "great", "nice", "no", "any", "more", "many", "few", "big", "real", "serious", "other", "these", "those"}


# what is planned, and the orders that follow: "Agenda for the team lunch. Welcome the interns. Go over the schedule ..."
_PLAN = re.compile(rf"^{_OK_SO}(?:(?:my|our|the|here(?:'s| is) (?:my|our|the)) )?(?:[\w'-]+ ){{0,3}}?(?:agenda|plans?|goals?|reminders?|recap|recipe|to-?dos?|to-?do list|checklist|schedule|tasks|chores|"
                   r"errands|packing list|priorities|next steps|action items|instructions|to do(?= (?:before|after|for|by)\b))(?: (?:for|before|after|on|from|of|this|next|to|by) [\w' -]{2,60})?[.:]$|"
                   r"(?:can you |could you |please )*(?:make|write|create|start|give) (?:me )?(?:a|the) (?:[\w-]+ )?(?:check)?list (?:for|of) [\w' -]{2,60}[.?:]$", re.IGNORECASE)
_THEN = re.compile(r"^(?:(?:then|next|and then|and|also|first|second|third|finally|lastly|after that),? )+(?=[a-z])", re.IGNORECASE)


def _orders_in(sentence: str) -> list[str]:
    """ "Then check the weather and print the map." -> two orders. [] when the sentence is none."""
    said = _THEN.sub("", sentence.rstrip(". "))
    if not said or sentence.endswith("?") or plain(said.split()[0]) not in ORDERS:
        return []
    out: list[str] = []
    for part in re.split(r",\s+(?:and then |and |then )?", said):
        if out and plain(part.split()[0]) not in ORDERS:
            out[-1] += ", " + part
            continue
        m = re.match(r"(\S+(?: \S+){2,}?) and (?:then )?(\S+) (\S.*)$", part)
        if m and plain(m.group(2)) in ORDERS and plain(m.group(3).split()[0]) not in ("it", "them", "him", "her", "that", "and"):
            out += [m.group(1), f"{m.group(2)} {m.group(3)}"]
        else:
            out.append(part)
    return out


def _planned(heading: str, parts: list[str]) -> tuple[list[str], int]:
    """(the orders below the heading of a plan, how many sentences they take)."""
    low = [plain(w) for w in heading.split()]
    if not _PLAN.match(heading) or set(low) & (AUXILIARIES | MODALS) - {"here's"} or low[0] in VERBS - {"packing"} and "list" not in heading:
        return [], 0
    items: list[str] = []
    used = 0
    for k, p in enumerate(parts):
        orders = _orders_in(p)
        if orders and len(p.split()) < 40:
            items, used = items + orders, k + 1
        elif items and len(p.split()) < 12 and plain(p.split()[0]) in PRONOUNS | AUXILIARIES and k + 1 < len(parts) and _orders_in(parts[k + 1]):
            items[-1] += ". " + p.rstrip(". ")  # "Find the old passports. They are in the safe."
        else:
            break
    return (items, used) if len(items) > 2 else ([], 0)


def _under_heading(heading: str, parts: list[str]) -> tuple[tuple[str, list[str]] | None, int]:
    """((heading, items), sentences used) for what follows a heading: "Milk, eggs, bread." or "Milk. Eggs. Bread."
    or "Call the bank. Pay the rent. Pick up the kids." """
    lead = heading.rstrip(".: ")
    items, _ = _split_items(parts[0])
    known = _TITLES_OF_LISTS & {plain(w) for w in lead.split()}
    if len(items) >= 3 and not {plain(it.split()[0]) for it in items} & _NOT_AN_ITEM and (
            _good_items(items, 6) or known and parts[0].endswith(".") and _loose(items, lead, parts[0])):
        return (lead, items), 2
    short: list[str] = []
    for p in parts:
        first = plain(_INSTEAD.sub("", p).split()[0]) if _INSTEAD.sub("", p).split() else ""
        task = first in ORDERS and len(p.split()) > 2
        if len(p.split()) > (9 if task or _PLAN.match(heading) else 5) or not p.endswith(".") or not (task or _good_items([_INSTEAD.sub("", p).rstrip(".") or "x"], 9)):
            break
        short.append(p.rstrip("."))
    items = _corrected(short)
    if not (_HEADER.match(heading) or _BARE_TITLE.match(heading) or _PLAN.match(heading)) and (
            len(items) < 4 or any(len(it.split()) > 3 or plain(it.split()[0]) in DETERMINERS for it in items)):
        return None, 1
    return ((lead, items), 1 + len(short)) if len(items) >= 3 else (None, 1)


_TAIL_START = {"if", "when", "because", "unless", "until", "while", "although", "as", "since", "please", "thanks", "thank", "before", "after", "so", "whenever", "whether"}
_SAYS_MORE = re.compile(r"\b(?:bugs|issues|notes|questions|requirements|symptoms|problems|steps|rules|errors|findings|results|warnings|takeaways)\b", re.IGNORECASE)


def _fits(item: str, lead: str) -> bool:
    """Is this an item below a heading, and not the end of an ordinary sentence ("pie fill the book")?"""
    low = [plain(w) for w in item.split()]
    if low and "question" in lead.lower() and low[0] in _ASKS and len(low) < 13:
        return True
    if not low or len(low) > 12 or low[0] in _TAIL_START | CONJUNCTIONS or not re.search(r"\w", item):
        return False
    if low[0] == "like":
        return False
    if low[0] in ("her", "something", "somebody", "someone") and len(low) > 1:
        low = low[1:]
    if low[0] in ORDERS or _SAYS_MORE.search(lead) and low[0] not in _LINKING:
        return True
    if low[0] in PRONOUNS | AUXILIARIES | MODALS | PREPOSITIONS or len(low) > 9 or set(low[1:]) & (AUXILIARIES | MODALS | PAST - {"left", "felt"} | {"need", "went", "won"}):
        return False
    follow = DETERMINERS | PRONOUNS | {"up", "down", "too", "most"}
    return not any((a in ORDERS | _HAPPENED or a.endswith("ed")) and b in follow for a, b in zip(low[1:], low[2:])) and not (
        len(low) > 1 and low[-1].endswith("ed"))


_LINKING = {"is", "are", "was", "were", "has", "have", "include", "includes"}


def _below(lead: str, parts: list[str]) -> tuple[list[str], int]:
    """(the items below a heading, how many sentences they take): "wool socks, a rain jacket, and a hat." or "Wool socks. A rain jacket. ..." """
    first = parts[0]
    if "," in first and not first.endswith("?") or "question" in lead.lower() and "," in first:
        items = _split_items(first.rstrip("?"))[0]
        says = [bool(AUXILIARIES & {plain(w) for w in it.split()}) for it in items]
        if plain(items[0].split()[0]) in PRONOUNS - {"her"}:
            return [], 0  # "Notes in hand, he walked up, smiled, and began."
        if any(says) and sum(says) * 2 < len(says) and says[-1] and max(len(it.split()) for it in items) > 4:
            return [], 0  # "Notes: the graph, the nodes, and the edges are shared"
        if len(items) > 2 and all(_fits(it, lead) for it in items):
            orders = _orders_in(first)
            items = orders if len(orders) >= len(items) else items
            return ([it + "?" if "question" in lead.lower() and plain(it.split()[0]) in _ASKS else it for it in items], 1)
        return [], 0
    items, used = [], 0
    tasks = sum(plain(p.split()[0]) in ORDERS for p in parts[:3]) > 1
    for p in parts:
        orders = _orders_in(p) if tasks else []
        if orders:
            items += orders
        elif len(p.split()) < 10 and "," not in p and p[-1:] in ".?" and _fits(p.rstrip(".?"), lead) and plain(p.split()[0]) not in _REMARKS:
            items.append(p if p.endswith("?") else p.rstrip("."))
        else:
            break
        used += 1
    told = sum(plain(it.split()[0]) in PRONOUNS for it in items) * 2 > len(items)  # "Travel notes. We left early. It rained. We came back late."
    return (items, used) if len(items) > 2 and not told else ([], 0)


def _any_items(parts: list[str]) -> tuple[list[str], int]:
    """(items, sentences used): the parts of one sentence, or a chain of very short sentences."""
    if "," in parts[0]:
        return (_split_items(parts[0])[0], 1) if parts[0].endswith(".") or parts[0][-1:].isalnum() else ([], 0)
    chain = list(itertools.takewhile(lambda p: "," not in p and len(p.split()) < 8 and p[-1:] == "." and headings.may_be_item(p), parts))
    return [p.rstrip(".") for p in chain], len(chain)


_REMARKS = {"thanks", "thank", "please", "ok", "okay", "yes", "no", "bye", "that's"}


def make_lists(text: str, *, where: str = "", leadins: Iterable[str] | None = None) -> tuple[str, bool]:
    """Turn spoken lists in one paragraph into list lines. Returns (text, fired)."""
    if "\n" in text or _HAS_LIST_LINE.search(text) and not (text.startswith("- ") and _dashes(text)):
        return text, False
    counted = _steps(text, where)
    if counted:
        before, items, after = counted
        block = "\n".join(f"{i}. {upper_first(it)}" for i, it in enumerate(items, 1))
        return _with_lead(before, block, make_lists(after, where=where, leadins=leadins)[0]), True
    lettered = _letters(text) if where != "chat" else None
    if lettered:
        before, items, after = lettered
        return _with_lead(before, "\n".join(f"{c}. {upper_first(it)}" for c, it in zip("ABCDEF", items)), after), True
    spoken = _spoken_bullets(text) or _dashes(text)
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
        found, used, named = None, 1, False
        head = headings.split(s)
        if head and head != headings.UNSURE and ":" not in s:
            unmarked = head[1] and s[len(head[0]):][:1] == " " and head[1][0].islower() and len(head[1].split(",")[0].split()) > 5
            items, n = ([], 0) if unmarked else _below(head[0], ([head[1]] if head[1] else []) + parts[i + 1:]) if head[1] or i + 1 < len(parts) else ([], 0)
            if items:
                found, used, named = (head[0], items), n + (not head[1]), True
        opening = None if found or where == "chat" else headings.split_opening(s)
        inside = opening and opening[1] and s[len(opening[0]):][:1] == " "  # the border was found without a mark: surer than the first comma
        if not found and not inside and (head != headings.UNSURE or ":" in s):
            found = _enumeration(s, where, leadin_re)
        if not found and opening:
            items, n = _any_items(([opening[1]] if opening[1] else []) + parts[i + 1:]) if opening[1] or i + 1 < len(parts) else ([], 0)
            joined_or = re.search(r"\bor [^,.]*\.?$", opening[1] or "")  # "check the type for a series, an index, or a frame"
            if not joined_or and headings.alike(opening[0], items, "," in s):
                found, used = (opening[0], items), n + (not opening[1])
        if found and s.startswith(found[0]) and s[len(found[0]):][:1] in (",", " ", ".") and headings.holds_an_item(
                found[0], s[len(found[0]):].strip(" ,."), named or s[len(found[0]):] == "."):
            found, head = None, headings.UNSURE
        if found and used == 1 and s.startswith(found[0] + ",") and headings.ends_a_sentence(found[1]):
            found, head = None, headings.UNSURE
        if head == headings.UNSURE and ":" not in s:  # the first item cannot be told from the heading: no list
            prose += (" " if prose else "") + s
            i += 1
            continue
        if not found and i + 1 < len(parts) and (
                _HEADER.match(s) or _BARE_TITLE.match(s) or _PLAN.match(s) and re.search(r"(?i)\b(?:agenda|checklist|recipe|packing)\b", s) or _TWO_WORDS.match(s) and len(parts) - i > 5 and not {plain(s.split()[0])} & (
                FUNCTION_WORDS | VERBS | _PRAISE)) and i + 1 < len(parts):
            found, used = _under_heading(s, parts[i + 1:])
        asked = re.match(r"([^:?]*\bquestions\b[^:?]*): (.+\?)$", s, re.IGNORECASE)
        if not found and asked and _is_heading(asked.group(1)):  # "Questions for the landlord: Is heat included? Can we paint?"
            more = list(itertools.takewhile(lambda p: p.endswith("?"), parts[i + 1:]))
            if len(more) > 1:
                found, used = (asked.group(1), [asked.group(2), *more]), 1 + len(more)
        if not found and i + 1 < len(parts) and s.endswith(".") and s.strip(" .") and len(s.split()) < 4 and not {plain(w) for w in s.split()} & (
                FUNCTION_WORDS | VERBS) and not _known(s.rstrip(".").split()[-1]):
            goods = _split_items(parts[i + 1])[0]
            if len(goods) > 3 and _all_goods(goods):
                found, used = (s.rstrip("."), goods), 2  # "Toiletries. Toothbrush, toothpaste, shampoo, and a razor."
        opened = re.match(r"([^:]{4,60}:) (\S.*)$", s)
        if not found and opened and i + 2 < len(parts) and (notes := _under_notes(opened.group(1), [opened.group(2), *parts[i + 1:]])):
            found, used = (opened.group(1).rstrip(":"), notes), len(parts) - i  # "Call notes: The client likes it. They want a quote."
        if not found and _TWO_WORDS.match(s) and plain(s.split()[0]) not in FUNCTION_WORDS | VERBS | _PRAISE | {"thanks", "hello", "dear"} and len(parts) - i > 3 and all(
                p.endswith(".") and 2 < len(p.split()) < 9 and plain(p.split()[0]) in ORDERS for p in parts[i + 1:]):
            found, used = (s.rstrip("."), [p.rstrip(".") for p in parts[i + 1:]]), len(parts) - i  # "Vet visit. Ask about the limp. Get the shot. ..."
        if not found and i + 1 < len(parts):
            notes = _under_notes(s, parts[i + 1:])
            if notes:
                found, used = (s.rstrip(".: "), notes), 1 + len(notes)
        if not found and i + 1 < len(parts):
            orders, n = _planned(s, parts[i + 1:])
            if orders:
                found, used = (s.rstrip(".: "), orders), 1 + n
        if found and s == found[0] + "." and headings.holds_an_item(found[0], known=True):
            found, used = None, 1  # "Problems with the elevator Stuck doors. A loud hum. ..."
        if found:
            lead, items = found
            last = items[-1].split()
            if (len(items) > 3 and len(last) > 2 and plain(last[0]) in ORDERS and plain(last[1]) in FUNCTION_WORDS | {"at"}
                    and not any(plain(it.split()[0]) in ORDERS or AUXILIARIES & {plain(w) for w in it.split()} for it in items[:-1])):
                items = items[:-1]  # "two eggs, a cup of flour, and bake at 350 ...": what is done with the things
                parts.insert(i + used, upper_first(" ".join(last)).rstrip(".") + ".")
            if prose and (_is_heading(lead) or _HEADER.match(lead + ".")):
                put(prose)
                prose = ""
            put((prose + " " if prose else "") + lead + ("" if lead.endswith("?") else ":") + "\n" + _bullets(items))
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


# opens something new more often than not, and goes on with what was said before
_HERE_IS = re.compile(r"^(?:(?:so|and|okay|ok|now),? )?here(?:'s| is| are) (?:what|how|the|my|our|where|why)\b", re.IGNORECASE)
_OPENS = re.compile(
    r"^(?:(?:so|and|okay|ok|now),? )?(?:as of|next (?:milestone|step|meeting|week|month|up)|if (?:anyone|anybody|any of you|you)|either way|on (?:the other hand|top of that)|"
    r"(?:we|i|they) (?:also|did|still)|also|for (?:now|the|those|anyone)|in the meantime|(?:yesterday|tomorrow|tonight)|(?:last|this) (?:week|night|month|morning|year|weekend)|"
    r"on (?:mon|tues|wednes|thurs|fri|satur|sun)day|in the (?:morning|afternoon|evening|end)|at (?:first|home|work|school)|"
    r"(?:today|nowadays|these days|back then)|(?:one|the next|the following) (?:day|night|morning|evening|week|month|summer|winter|spring|fall|year)|what (?:we|i|they) |after that|thank you|thanks|let me know|please|i'll (?:send|let|be)|i hope|what's left|can you|could you|would you|(?:what|how) about|the (?:other|good|bad|only|main) )\b",
    re.IGNORECASE)
_GOES_BACK = re.compile(r"^(?:that|that's|this|it|it's|its|they|they're|their|he|he's|she|she's|his|her|which|because|and|but|then|like|just|no|not|or|there's|those|these|"
                        r"same|even|especially|the (?:first|second|third|last|next|other) one|(?:some|most|many|all|one|two|three|none|both|each|half|neither) of (?:them|it|those|these)|the (?:rest|others)|"
                        r"you don't|you can|plus|otherwise|instead|both|neither|only)\b", re.IGNORECASE)
# says that something else comes now: this counts more than the length
_ANNOUNCED = re.compile(r"^(?:(?:now|okay|ok|so|and|but|then),? )*(?:next,|on the [\w-]+(?: [\w-]+)? (?:side|front)\b|when it comes to|(?:the |my |our )(?:first|second|third|fourth|next|other|"
                        r"last|main|biggest|big|final|real) (?:thing|point|problem|issue|question|topic|reason|step|part|item|concern|news|surprise)\b|(?:first|second|third|fourth)ly,|"
                        r"(?:first|second|third) of all,|that brings me to|what about the|how about the)", re.IGNORECASE)
_LONG, _SHORT, _ENOUGH = 100, 28, 65  # words


_TELLS_OF = re.compile(r"(?:The|My|Our) (?:\w+ )?(?P<what>\w{4,}) (?:is|are|was|were|has|have|had|changed|came|went|did|does|needs?|looks?)\b")


def _is_opening(sentence: str) -> bool:
    return any(p.match(sentence) for p in (_ANNOUNCED, _NEW_SUBJECT, _NEXT_POINT, _MAYBE_SUBJECT, _HERE_IS, _OPENS))


def _long_paragraphs(parts: list[str]) -> list[list[str]]:
    """A long dictation in paragraphs. A step that is announced starts one; otherwise only a sentence that takes up nothing of
    the ones before and does not point back to them, and the longer the paragraph is, the sooner. Fewer breaks at good places
    are better than many."""
    size = [len(p.split()) for p in parts]
    words = [{plain(w)[:6] for w in p.split() if len(plain(w)) > 4} - _COMMON for p in parts]

    def gain(i: int) -> float:
        s = parts[i]
        if re.match(r"(?:so )?(?:the |my |our )?first(?:ly|,| of all| (?:thing|point|problem|issue|question|topic|reason|step|part|item)\b)", s, re.IGNORECASE):
            return 0.0  # often right after "there are a few things to settle"
        if _ANNOUNCED.match(s) or _NEW_SUBJECT.match(s) or _NEXT_POINT.match(s):
            return 5.0
        shared = len(words[i] & (words[i - 1] | words[max(0, i - 2)]))
        g = 2.0 if _MAYBE_SUBJECT.match(s) or _HERE_IS.match(s) else 1.2 if _OPENS.match(s) or re.search(r"\bin (?:19|20)\d\d\b", s) else -1.0
        named = _TELLS_OF.match(s)
        if g < 0 and named and not any(plain(named.group("what"))[:6] in {plain(w)[:6] for w in p.split()} for p in parts[:i]):
            g = 0.3  # "The bees are a sad story.": nobody spoke of them before
        if g < 0 and _GOES_BACK.match(s) or shared and g < 2:
            g -= 2.0
        if size[i] < 5 and g != 0.3:
            g -= 1.5
        if i > 1 and (size[i - 1] < 20 and _is_opening(parts[i - 1]) or size[i - 1] < 6):
            g -= 2.5  # "On Sunday it rained the whole day. We played cards ...": the first sentence only sets the scene
        return g

    gains = [0.0] + [gain(i) for i in range(1, len(parts))]
    best: list[tuple[float, int]] = [(0.0, 0)]
    for end in range(1, len(parts) + 1):
        options = []
        for start in range(end):
            n = sum(size[start:end])
            cost = 2.5 * ((_SHORT - n) / _SHORT) ** 2 + (2.0 if n < 14 else 0) if n < _SHORT else ((n - _ENOUGH) / 25) ** 2 if n > _ENOUGH else 0.0
            options.append((best[start][0] - cost + gains[start], start))
        best.append(max(options))
    cuts, end = [], len(parts)
    while end:
        cuts.append((best[end][1], end))
        end = best[end][1]
    return [parts[a:b] for a, b in reversed(cuts)]


_COMMON = {"about", "there", "their", "would", "could", "should", "which", "because", "going", "really", "think", "thing", "things"[:6], "where", "after", "before"[:6],
           "every", "still", "other", "people"[:6], "right", "these", "those", "doing", "being", "always"[:6]}


def paragraphs(text: str, least_words: int = 35) -> str:
    """A blank line where the speaker announces a new subject, only in longer text. A long one gets paragraphs anyway."""
    if "\n" in text or len(text.split()) < least_words:
        return text
    parts = sentences(text)
    if len(text.split()) >= _LONG and len(parts) > 4:
        return "\n\n".join(" ".join(g) for g in _long_paragraphs(parts))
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
