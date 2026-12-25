"""Where does the heading of a spoken list end and its first item begin?

The speech models write "Packing list. Wool socks. ...", "Packing list, wool socks, ...", or nothing at all between them:
"Tasks for the intern Sort the mail, ...", "Recipe for pancakes 2 cups of flour, ...". The border is taken where it can be
told: after a complete heading, at a capital after small letters, at an amount, at an order. Where it cannot, there is no
list: a sentence that stays costs little, a heading that takes the first item with it is wrong.
"""
from __future__ import annotations

import re

from .goods import GOODS
from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, FUNCTION_WORDS, MODALS, ORDERS, PAST, PREPOSITIONS, PRONOUNS, TITLES, WEEKDAYS,
                    is_number, plain)

UNSURE = ("", "")

# plural or a list by name: no other noun follows them, so what comes next is an item
_CLEAR = frozenset("""ingredients supplies materials symptoms medications medicines requirements tasks chores errands goals priorities reminders
notes topics questions steps repairs items ideas pros cons issues bugs options objectives highlights features benefits allergies groceries
drinks snacks sides gifts expenses exercises attendees participants to-dos todos necessities essentials toiletries accessories instructions
effects contents rules causes duties responsibilities warnings advantages disadvantages measurements contacts deadlines activities toppings errors
findings results takeaways demands wishes list checklist gear""".split())
# these also stand before another noun ("menu prices", "recipe books"), so the next word has to look like an item
_LOOSE = frozenset("""agenda menu recipe equipment inventory itinerary homework plan plans parts tools order orders workout books songs movies guests rooms
to-do schedule clothes furniture""".split())
_PLACES = frozenset("store shop pharmacy supermarket bakery butcher market drugstore".split())
_NAMES_FOR_IT = _CLEAR | _LOOSE
# nouns that end a heading: "for the birthday party", "for the first aid kit"
_ENDS = frozenset("""meeting party trip store shop festival class test exam lunch dinner breakfast weekend week project office call review wedding
shower event game visit season show move kit month year day today tomorrow tonight morning evening afternoon house kitchen garden garage summer winter
spring fall vacation holiday holidays quarter school kids interview picnic barbecue conference launch appointment""".split()) | WEEKDAYS
_TO_DO = frozenset("""do buy get bring pack fix order take repair check finish pick clean remember ask tell discuss return read watch see try sell
replace prepare order cook make plan paint""".split())
_START = re.compile(r"^(?P<ok>(?:(?:okay|ok|so|alright|all right|well|now|and|then),? )*)(?P<here>here(?:'s| is| are) (?:the|my|our|a) |(?:my|our) )?", re.IGNORECASE)
_WORD = re.compile(r"[^\s,.:;?!]+")
_LINKS = frozenset("for from of to on in before after at about with by since".split())


def _words(text: str) -> list[re.Match[str]]:
    """The words up to the first mark."""
    end = re.search(r"[,:;?!]|\.(?=\s|$)", text)
    return list(_WORD.finditer(text, 0, end.start() if end else len(text)))


_NO_NAME = frozenset("good great nice bad no any many few more most some other such these those this that all both same different".split())
_VERBS_TOO = frozenset("features notes issues orders plans drinks steps highlights benefits lists books rooms guests parts".split())
_NOUNS_TOO = frozenset("study repair work visit call test paint order cook travel move plan check list record drill".split())


def _core(low: list[str], said: list[str]) -> int:
    """How many words the name of the list takes, 0 when it is none: "packing list", "things to bring", "what we still need"."""
    if low[:2] == ["things", "to"] and low[2:3] and low[2] in _TO_DO:
        return 4 if low[2] == "pick" and low[3:4] == ["up"] else 3
    if low[:1] == ["what"] and low[1:2] and low[1] in ("i", "we"):
        k = 3 if low[2:3] and low[2] in ("still", "also") else 2
        if low[k:k + 1] == ["need"]:
            return k + 3 if low[k + 1:k + 2] == ["to"] and low[k + 2:k + 3] and low[k + 2] in _TO_DO else k + 1
        return 0
    if low[:2] == ["to", "do"]:
        if low[2:3] and (low[2] in ("it", "that", "so", "better", "well") or low[2] == "this" and not (low[3:4] and low[3] in _ENDS)):
            return 0  # "To do this well, call the bank"
        return 3 if low[2:3] == ["list"] else 2
    if low[:1] and (low[0] in _NO_NAME or low[0] in ORDERS and not (low[0].endswith("ing") and len(low[0]) > 5) and low[0] not in _NOUNS_TOO):
        return 0  # "Good questions.", "Bring snacks."
    for k in range(min(3, len(low))):
        if k and low[k] in _VERBS_TOO and low[0] not in ("next", "main", "daily", "first", "last", "final", "key") and low[k + 1:k + 2] and low[k + 1] not in _LINKS and len(said) > k + 1:
            return 0  # "The app features a parser, ..."
        if k and low[0].endswith("ing") and low[0] not in ("shopping", "packing", "baking", "camping", "reading", "cleaning", "wedding", "hiking", "sewing", "painting") and (
                low[k] in ("questions", "issues", "tasks", "notes", "goals", "tools", "bugs", "plans")):
            return 0  # "Answering questions, helping others, ..."
        if low[k] in _NAMES_FOR_IT and not (low[k + 1:k + 2] and low[k + 1] in ("list", "items", "supplies", "ideas", "gear")):
            return k + 1
        if k and low[k] in _PLACES:
            return k + 1
        if low[k] in FUNCTION_WORDS | PAST or low[k] in ORDERS and k == 0 and low[1:2] and low[1] not in _NAMES_FOR_IT:
            return 0
    return 0


def _is_known(words: list[str]) -> bool:
    return any(" ".join(words[:n]).rstrip("s") in GOODS or " ".join(words[:n]) in GOODS for n in (3, 2, 1) if len(words) >= n)


_SAYS = frozenset("""include includes need needs cost costs take takes come comes win wins vary differ arrive arrives lead leads help helps show shows matter matters
begin begins start starts look looks get gets go goes seem seems keep keeps make makes change changes cover covers contain contains end ends last lasts
usually often always never mostly say says run runs mean means require requires depend depends""".split())
_NEW = frozenset("new extra spare fresh another two half".split())


def _goes_on(word: str) -> bool:
    """Does the sentence go on after the noun ("tasks for the intern include ...", "guests arrived early")?"""
    low = plain(word)
    return word[0].islower() and (low in _SAYS | AUXILIARIES | MODALS | PAST or low.endswith("ed") and len(low) > 4)


def _sentence(verb: str) -> tuple[str, str] | None:
    """ "The options are red, blue, and green" may still be a list, "ingredients matter, ..." is none."""
    return None if verb in ("is", "are", "was", "were", "include", "includes") else UNSURE


def _starts_item(words: list[str], k: int, orders: bool, *, sure: bool = False) -> bool:
    """Does an item begin at word k? The word before it is the last one of the heading. `sure`: only by an amount, a capital
    after small letters, an order; not because the word is a known thing."""
    w, low, before = words[k], plain(words[k]), words[k - 1]
    if plain(before) in PREPOSITIONS | DETERMINERS | CONJUNCTIONS | TITLES or before.endswith("'s"):
        return False
    after = words[k + 1] if k + 1 < len(words) else ""
    if k == 1 and w[0].isupper() and not w.isupper() and after[:1].islower() and plain(before) in _LOOSE:
        return True  # "Menu Clam chowder, ..."
    named = before[0].isupper() and not before.isupper() and k > 1  # "for Norway wool socks", "for Norway Wool socks"
    if named and low not in FUNCTION_WORDS | _ENDS and (w[0].islower() or after[:1].islower() and plain(after) not in (FUNCTION_WORDS | _ENDS) - DETERMINERS
                                                        or low in ORDERS):
        return True
    if low in _NEW and not sure:
        return True
    if re.match(r"\d", w) or is_number(w) and low != "one" or low in ("a", "an", "some", "my", "her", "his", "their", "our", "the", "one"):
        return True
    if w[0].isupper() and not w.isupper() and before[0].islower():
        return True
    return orders and low in ORDERS or not sure and not named and _is_known([plain(x) for x in words[k:k + 3]])


def split(text: str) -> tuple[str, str] | None:
    """(heading, the rest) for text that opens with the heading of a list; the rest is empty when the heading is all there is
    before a full stop. None: no heading. UNSURE: a heading, but its first item cannot be told from it."""
    start = _START.match(text)
    begin = start.end()
    found = _words(text[begin:])
    said = [m.group(0) for m in found]
    low = [plain(w) for w in said]
    n = _core(low, said)
    if not n or any(not re.search(r"\w", w) for w in said):
        return None  # "Notes ----- This function ..."
    mark = text[begin + found[-1].end():][:1]
    body = text[begin + found[-1].end():].lstrip(" ,.:")
    pieces = [plain(p.split()[0]) for p in re.split(r"[,.] (?:and )?", body) if p.split()]
    orders = len(pieces) > 1 and sum(p in ORDERS for p in pieces) * 2 > len(pieces)

    def cut(k: int) -> tuple[str, str]:
        return text[: begin + found[k - 1].end()], text[begin + found[k].start():]

    if body and not re.match(r"[\w\"'(]", body) or not re.search(r"\w", body) and body:
        return None
    whole = (text[: begin + found[-1].end()], body)
    k = n
    if k == len(low):
        return whole
    if low[n - 1] in ("parts", "bugs", "books", "items", "issues", "songs", "movies", "gifts") and low[n:n + 1] == ["to"] and low[n + 1:n + 2] and low[n + 1] in _TO_DO:
        k = n + 2  # "parts to order"
        if k == len(low):
            return whole
    if low[k] in ("needed", "required", "missing", "left"):
        k += 1
    elif low[k] in ("we", "i", "you") and low[k + 1:]:
        k += 2 if low[k + 1] in ("still", "also") else 1
        if low[k] not in ("need", "want"):
            return None
        k += 1
        if low[k:k + 1] == ["to"] and low[k + 1:k + 2] and low[k + 1] in _TO_DO:
            k += 2
    if k >= len(low):
        return whole
    if low[k] in ("this", "next", "today", "tomorrow", "tonight"):
        k += 2 if low[k] in ("this", "next") else 1
        if k >= len(low):
            return whole
    if low[k] in _LINKS:
        k += 1
        while k < len(low) and low[k] in DETERMINERS | {"next", "first", "new"} and low[k + 1:]:
            k += 1
        if low[k:] and low[k].endswith("ing") and low[k + 1:k + 2] and low[k + 1] in DETERMINERS and low[k + 2:]:
            k += 2  # "steps for closing the shop"
        if k >= len(low):
            return UNSURE
        for j in range(k + 1, min(k + 4, len(low))):
            if _goes_on(said[j]) or low[j - 1] in _ENDS:
                break
            if _starts_item(said, j, orders, sure=True):
                return cut(j)  # "Recipe for apple cake 3 apples": not at "cake"
        for j in range(k + 1, len(low)):
            if _goes_on(said[j]) and not (orders and low[j] in ORDERS):
                return _sentence(low[j])
            if _starts_item(said, j, orders):
                if mark and len(low) == k + 2 and j == k + 1 and said[j].isalpha() and said[j - 1][0].islower() and said[j][0].islower() and (
                        low[j] not in ORDERS or not orders) and low[j] not in FUNCTION_WORDS:
                    # "Recipe for apple cake. ..." or "Recipe for soup carrots, onions, ..."?
                    return whole if mark != "," or " ".join(low[k:]) in GOODS or not _is_known(pieces[:1]) else UNSURE
                return cut(j) if j == k + 1 or not _is_known(low[j:j + 3]) or said[j][0].isupper() or low[j] in FUNCTION_WORDS or not said[j].isalpha() else UNSURE
            if low[j - 1] in _ENDS and low[j] not in _LINKS and (low[j] not in _ENDS or said[j][0].isupper()):
                return cut(j)
        more = low[k:]
        return whole if mark and (len(more) < 3 or more[-1] in _ENDS or len(set(more) & _LINKS) and len(more) < 7) else UNSURE
    if low[k - 1] in _LOOSE | _PLACES and not _starts_item(said, k, orders):
        return None if low[k].endswith("s") or low[k] in ORDERS | PAST else UNSURE
    if _goes_on(said[k]) and not (orders and low[k] in ORDERS):
        return _sentence(low[k])  # "Ingredients matter", "Symptoms usually start with ..."
    if said[k][0].islower() and not _starts_item(said, k, orders) and not _is_known(pieces[:1]) and low[n - 1] != "list" and low[0] not in ("things", "what", "to"):
        return UNSURE  # "Priorities shift, people leave": is the next word an item or a verb?
    return cut(k)
