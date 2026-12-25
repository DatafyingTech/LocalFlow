"""Where does the heading of a spoken list end and its first item begin?

The speech models write "Packing list. Wool socks. ...", "Packing list, wool socks, ...", or nothing at all between them:
"Tasks for the intern Sort the mail, ...", "Recipe for pancakes 2 cups of flour, ...". The border is taken where it can be
told: after a complete heading, at a capital after small letters, at an amount, at an order. Where it cannot, there is no
list: a sentence that stays costs little, a heading that takes the first item with it is wrong.
"""
from __future__ import annotations

import re

from .goods import GOODS
from .words import (AUXILIARIES, CONJUNCTIONS, DETERMINERS, FUNCTION_WORDS, MODALS, NUMBER_WORDS, ORDERS, PAST, PREPOSITIONS, PRONOUNS, TITLES, WEEKDAYS,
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


_NO_NAME = frozenset("good great nice bad no any many few more most some other such these those this that all both same different cold hot warm fresh free cheap soft".split())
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
hit hits usually often always never mostly say says run runs mean means require requires depend depends""".split())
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
        if low[k:] and low[k].endswith("ing") and low[k] not in _ENDS and low[k + 1:k + 2] and low[k + 1] in DETERMINERS and low[k + 2:]:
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


# ---------------------------------------------------------------- any other heading: an opening without a verb
_NO_OPENING = frozenset("""thanks thank congratulations congrats sorry greetings regards love cheers happy merry welcome hello hi hey dear good great nice bad best fine
okay ok yes no not well please maybe tired hungry proud ready late early full short afraid sure sad glad close straight down up off back out away half
one once twice more most less next last first second then now today tomorrow tonight yesterday morning, wrong""".split())
_NOT_A_NOUN = frozenset("""best good fine bad great nice tired proud ready late early full short afraid sure happy sad glad close next straight down up off out away far
same different much many few more less most all none both some any each every such only just even still""".split())
_GOING = frozenset("missing left coming going invited needed new next broken included open wrong working playing speaking bringing staying".split())
_ASK_WORDS = frozenset("what who where which when how".split())


_BEGINS = frozenset("the a an my our her his their some".split())


def _verb(words: list[str]) -> bool:
    """Is one of these the verb of a sentence?"""
    return any(plain(w) in AUXILIARIES | MODALS | PRONOUNS - {"her"} | (PAST - {"left", "felt"}) | _SAYS - {"show", "end", "need", "cost", "start", "look", "change", "lead", "run"}
               or w[0].islower() and re.fullmatch(r"\w{3,}ed", w) and k and plain(words[k - 1]) not in DETERMINERS for k, w in enumerate(words))


def _opening(said: list[str]) -> int:
    """How many words a heading without a name of a list takes at least, 0 when the words open a sentence:
    "Damage to ...", "Morning routine for ...", "Three reasons to ...", "What to pack", "Who is coming", "Next to paint"."""
    low = [plain(w) for w in said]
    if len(low) < 2:
        return 0
    if low[0] in _ASK_WORDS:
        if low[1] == "to" and low[2:3] and low[2] not in FUNCTION_WORDS:
            return 3
        if low[0] in ("what", "who") and low[1] in ("is", "are") and low[2:3] and low[2] in _GOING:
            return 3
        return 2 if low[0] in ("what's", "who's") and low[1] in _GOING else 0
    if low[:2] == ["next", "to"] and low[2:3] and low[2] in ORDERS:
        return 3
    count = is_number(said[0])
    if low[0] in _NO_OPENING and not (low[0] == "best" and low[1:2] and low[1] not in FUNCTION_WORDS) and not count or low[0] in (
            FUNCTION_WORDS if not count else ()) or low[0] in ORDERS | {"remember", "forget", "try"} and not (low[0].endswith("ing") and len(low[0]) > 5) and low[0] not in _NOUNS_TOO | {"care", "damage", "change"}:
        return 0
    if low[0].endswith("ed") and not count:
        return 0  # "Used to store ...", "Tested on ..."
    p = next((k for k, w in enumerate(low[:5]) if k and w in _LINKS), 0)
    if p and low[p] == "to" and low[p + 1:p + 2] and low[p + 1] not in DETERMINERS and not said[p + 1][0].isupper():
        return p + 2 if low[p - 1] not in _NOT_A_NOUN and not set(low[1:p]) & FUNCTION_WORDS else 0  # "three reasons to move", "sounds to record"
    if p:
        return p if low[p - 1] not in _NOT_A_NOUN and not set(low[1:p]) & FUNCTION_WORDS and not _verb(said[1:p]) else 0
    return 2 if len(low) == 2 and not set(low[:2]) & (FUNCTION_WORDS) and low[1] not in _NOT_A_NOUN else 0


def _particular(said: list[str], low: list[str], n: int) -> bool:
    """Is it about one certain thing ("damage to the car", "stops on the way to Maine", "jobs before winter")? "Supports input of
    float, double, ..." and "Lexer for shell sessions, ..." are the beginning of a sentence."""
    if low[0] in _ASK_WORDS | {"next"} or is_number(said[0]):
        return True
    if low[n - 2:n - 1] == ["to"]:
        return len(low) == n  # "sounds to record"
    after = said[n + 1:]
    return bool(after) and (low[n + 1] in DETERMINERS or low[-1] in _ENDS or after[0][0].isupper() and not re.search(r"[a-z][A-Z]|^[A-Z]+$", after[0]))


def holds_an_item(heading: str, rest: str = "", known: bool = False) -> bool:
    """May the first item be in this heading, said without a pause? "Colors for the nursery pale yellow, mint green, ..."
    known: the heading was recognised by its name, or a full stop ends it."""
    said = heading.split()
    low = [plain(w) for w in said]
    n = _opening(said)
    if any(j > 1 and low[j - 1] not in FUNCTION_WORDS and j + 1 < len(low) and (w in NUMBER_WORDS or w in _BEGINS and said[j][0].isupper()) for j, w in enumerate(low)):
        return True  # "Spare keys one at the neighbor's"
    if not rest and any(j > 2 and w[0].isupper() and w[1:].islower() and said[j - 1][0].islower() and low[j - 1] not in FUNCTION_WORDS and said[j + 1][0].islower()
                        for j, w in enumerate(said[:-1])):
        return True  # "Problems with the elevator Stuck doors." and more sentences after it
    if len(low) < 3:
        return False
    if rest and low[-1] in ("up", "out", "off", "down") and low[-2] in ORDERS and low[-3] not in FUNCTION_WORDS:
        return True  # "Tasks for the volunteer set up | the tables"
    if rest and low[0] not in ORDERS and low[-1] in (ORDERS | {"sit"}) - {"list"} and low[-2] not in FUNCTION_WORDS and (
            plain(rest.split()[0]) in DETERMINERS or low[-3:-2] and low[-3] in DETERMINERS and low[-1] not in _ENDS):
        return True  # "Notes for the painter use | the matte white", "Training plan for the puppy sit, stay, ..."
    if rest and low[-3:-2] and low[-3] in DETERMINERS and low[-1] in GOODS and low[-1] not in _ENDS:
        return True  # "Allergies in the group peanuts, shellfish, ..."
    if known or not n:
        return False
    tail = low[n:]
    if low[0] in _ASK_WORDS | {"next"} or low[n - 2] == "to":  # "what to pack", "sounds to record"
        if low[0] == "what" and len(tail) == 2 and low[2] in _TO_SOMEBODY and tail[0] in DETERMINERS:
            return False
        if tail and tail[0] in ("this", "next", "today", "tomorrow", "tonight"):
            return len(tail) > 2  # "bugs to fix this sprint"
        if tail and (tail[0] not in _LINKS or low[0] == "where"):
            return True
    part: list[str] = []
    for w, x in [*zip(tail, said[n:]), ("for", "for")]:
        if w not in _LINKS:
            part += [x] if part or w not in DETERMINERS and not is_number(x) else []
            continue
        if len(part) > 2 or len(part) == 2 and not (
                plain(part[1]) in _ENDS | _PLACES_TOO or part[0].endswith(("'s", "s'")) or plain(part[0]) in _WHICH or part[0][0].isupper() and part[1][0].isupper()):
            return True
        part = []
    return False


def ends_a_sentence(items: list[str]) -> bool:
    """Does the last item carry the verb of the whole sentence? "Rules for the pool, the gym, and the roof are posted at the desk" """
    said = [{plain(w) for w in it.split()[1:]} & _IS for it in items]
    return len(items) > 1 and bool(said[-1]) and not any(said[:-1]) and all(plain(it.split()[0]) in DETERMINERS for it in items) and items[-1][-1] != "?"


_IS = frozenset("is are was were has have had will would can could should must might".split())
_PLACES_TOO = frozenset("sale fair concert reunion station room building report team club".split())
_TO_SOMEBODY = frozenset("ask tell give show send get buy".split())
_WHICH = frozenset("""first second third fourth last next new old big small main back front upper lower left right top bottom good bad long short other whole living
dining guest summer winter spring fall christmas birthday holiday""".split()) | WEEKDAYS


def split_opening(text: str) -> tuple[str, str] | None:
    """(heading, rest) for a heading without a name of a list. With a mark after it the heading ends there; without one only a
    capital after small letters or an amount tells where the first item begins."""
    start = _START.match(text)
    begin = start.end()
    if start.group("here"):
        return None
    found = _words(text[begin: begin + 300])  # a heading is short, however long the sentence is
    said = [m.group(0) for m in found]
    n = _opening(said)
    if not n or len(low := [plain(w) for w in said]) and len(low[0]) < 2 or any(not re.search(r"\w", w) for w in said) or said[0][0].islower() and re.search(r"[A-Z]", text):
        return None
    mark = text[begin + found[-1].end():][:1]
    k = n
    if k < len(low) and low[k] in _LINKS or low[0] in _ASK_WORDS or low[0] == "next":
        linked = low[k:k + 1] != [] and low[k] in _LINKS
        k += linked
        while linked and k < len(low) and low[k] in DETERMINERS:
            k += 1
        if low[k:k + 1] and low[0] not in _ASK_WORDS | {"next"}:
            k += 1
    for j in range(max(k, n), len(said)):
        before = said[j - 1]
        begins = low[j] in _BEGINS and (said[j][0].isupper() or n < 2 or low[n:n + 1] and low[n] in _LINKS or low[0] in _ASK_WORDS | {"next"} or is_number(said[0])) and (said[j][0].isupper() or j > n) and plain(before) not in FUNCTION_WORDS  # "... for the wedding the first dance"
        if begins or said[j][0].isupper() and not said[j].isupper() and before[0].islower() and plain(before) not in PREPOSITIONS | DETERMINERS and (
                said[j + 1:j + 2] and said[j + 1][0].islower() or j + 1 == len(said) or low[j] in DETERMINERS or is_number(said[j])) or (
                j > k - 1 and plain(before) not in FUNCTION_WORDS and re.match(r"\d", said[j])):
            head = said[:j]
            if len(head) < 9 and _particular(head, low[:j], n) and not _verb(head[1:] if low[0] not in _ASK_WORDS else head[3:]):
                return text[: begin + found[j - 1].end()], text[begin + found[j].start():]
            return None
    plain_name = n == 2 == len(low) and not is_number(said[0]) and low[0] not in _ASK_WORDS  # "Spare keys": only as a sentence of its own
    if not mark or plain_name and mark != "." or mark != "." and not _particular(said, low, n) or len(said) > 8 or _verb(said[1:] if low[0] not in _ASK_WORDS else said[3:]):
        return None
    if mark == "," and holds_an_item(" ".join(said)):
        return None
    return text[: begin + found[-1].end()], text[begin + found[-1].end():].lstrip(" ,.:")


def may_be_item(sentence: str) -> bool:
    words = sentence.rstrip(".").split()
    return bool(words) and plain(words[0]) not in _NOT_ITEMS | PRONOUNS - {"her"} | CONJUNCTIONS and (plain(words[0]) in ORDERS or not _verb(words))


def alike(heading: str, items: list[str], in_sentence: bool = False) -> bool:
    """Are these three or more short items of one kind, and not the rest of a sentence, or a row that the heading belongs to
    itself ("rain in the morning, sun at noon, fog at night")?"""
    words = [it.split() for it in items]
    low = [plain(w) for w in heading.split()]
    count = NUMBER_WORDS.get(low[0]) if low else None
    if len(items) < 3 or count is not None and count != len(items) or any(not 0 < len(w) < 9 for w in words) or sum(map(len, words)) > 5.5 * len(words):
        return False
    first = [plain(w[0]) for w in words]
    orders = sum(w in ORDERS for w in first)
    if orders < len(items) - 1 and any(_verb(w) for w in words) or set(first) & (_ASK_WORDS | CONJUNCTIONS | PRONOUNS - {"her", "something", "someone"} | _NOT_ITEMS):
        return False
    if any(w in _LINKS | PREPOSITIONS | _LIKE_THAT or w.endswith("ing") and len(x) > 1 for w, x in zip(first, words)) and low[0] not in _ASK_WORDS:
        return False  # "..., including parameters, gradients, ...", "..., with potential states"
    if any(not re.search(r"[A-Za-z]{2}", it) for it in items) or any(re.match(r"\W", it) for it in items):
        return False
    if in_sentence and low[0] not in _ASK_WORDS and count is None and sum(len(w) == 1 and w[0].lower() not in GOODS for w in words) * 2 >= len(words):
        return False  # "Estimates scales for the given weight, target, zero mask, and importance"
    linked = [any(plain(x) in _LINKS for x in w[1:]) and w[0].lower() not in ("one", "two", "three", "a", "an", "the") for w in words]
    if any(w in _LINKS for w in low[1:]) and sum(linked) * 2 > len(words):
        return False
    pairs = [len(w) == 2 and plain(w[0]) not in DETERMINERS and not is_number(w[0]) for w in words]
    return not (len(low) == 2 and low[0] not in _ASK_WORDS and sum(pairs) * 2 >= len(words))


_LIKE_THAT = frozenset("vol no. pp pp. including namely such i.e e.g i.e. e.g. etc shared using based given called like some all".split())
_NOT_ITEMS = frozenset("then so please thanks thank see back off yes sorry bye okay ok well now maybe if when because let's".split())
