"""Numbers that the speech model wrote in words, turned into digits where a reader expects digits: phone numbers and
codes, money, percentages, clock times, dates, years, house numbers, and any number of more than one word.

"one of us", "two of them", "a hundred percent" and "a million things" are ordinary words and stay, and so does
everything that could be read in two ways ("one or two hundred", "at one point five people ...").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .words import MONTHS, NUMBER_SCALES, NUMBER_WORDS, ORDINALS, WEEKDAYS, plain

_UNITS = {w: v for w, v in NUMBER_WORDS.items() if 1 <= v <= 9}
_TEENS = {w: v for w, v in NUMBER_WORDS.items() if 10 <= v <= 19}
_TENS = {w: v for w, v in NUMBER_WORDS.items() if v >= 20}
_MONTH = "|".join(m.capitalize() for m in sorted(MONTHS))

# ---------------------------------------------------------------- digit by digit: phone numbers and codes
_DIGITS = {**{w: str(v) for w, v in _UNITS.items()}, "zero": "0", "oh": "0", "o": "0", **{str(d): str(d) for d in range(10)}}
_DIGIT = r"(?:(?:double|triple) )?(?:zero|oh|o|one|two|three|four|five|six|seven|eight|nine|\d)"
_SPELLED = re.compile(rf"(?<![\w'’.$-])(?:(?:one )?eight hundred(?:,? |-))?{_DIGIT}(?:(?:, ?| - | |-){_DIGIT}){{3,}}(?![\w'’%-]|[.,]\d)", re.IGNORECASE)
_ONE = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
_AFTER_CUE = re.compile(rf"(?i)\b((?:extension|ext\.?|code|pin|room|suite|unit|apartment|gate|bus|flight|route) (?:is )?)"
                        rf"({_ONE}(?: {_ONE}){{1,2}})\b(?![ -](?:hundred|thousand|or|to|of)\b)")
_PHONE = re.compile(r"\b(?:phone|call|text|reach|cell|mobile|fax|number|landline|office|dial)\b", re.IGNORECASE)
_CODE = re.compile(r"\b(?:code|number|pin|password|extension|id|account|zip|phone|call|dial|serial|order|combination)\b", re.IGNORECASE)


def _spelled(m: re.Match[str]) -> str:
    said = m.group(0).lower()
    before = m.string[max(0, m.start() - 60): m.start()]
    if not re.search(r"[a-z]{2}", said):
        return m.group(0)  # the model wrote digits already
    groups = []
    dashed = " - " in said
    for part in re.split(r", ?| - ", said):
        digits, times = "", 1
        for w in re.split(r"[ -]", part.replace("eight hundred", "8 0 0")):
            if w in ("double", "triple"):
                times = 2 if w == "double" else 3
            elif w:
                digits, times = digits + _DIGITS[w] * times, 1
        groups.append(digits)
    digits = "".join(groups)
    steps = {int(b) - int(a) for a, b in zip(digits, digits[1:])}
    if steps in ({1}, {-1}) and not _CODE.search(before) or len(groups) == len(digits):
        return m.group(0)  # somebody counts, or names a few numbers
    if dashed:
        return "-".join(groups)
    ends = {sum(map(len, groups[:i])) for i in range(1, len(groups))}
    n = len(digits)
    if n == 10 and (ends and ends <= {3, 6} or _PHONE.search(before)):
        return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
    if n == 11 and digits[0] == "1" and _PHONE.search(before):
        return f"1-{digits[1:4]}-{digits[4:7]}-{digits[7:]}"
    if n == 7 and (ends == {3} or _PHONE.search(before)):
        return f"{digits[:3]}-{digits[3:]}"
    return digits


# ---------------------------------------------------------------- numbers in words
_WORD = "|".join(sorted([*NUMBER_WORDS, *NUMBER_SCALES], key=len, reverse=True))
_RUN = re.compile(rf"(?<![\w'’.-])(?:{_WORD})(?:(?:(?:(?<=hundred)|(?<=thousand)|(?<=million)) and|[ -]point|[ -]oh)?[ -](?:{_WORD}))*(?![\w'’-])",
                  re.IGNORECASE)
_AM_PM = re.compile(r" ?([ap])\.? ?m\b\.?", re.IGNORECASE)
_STREET = re.compile(r"(?: (?:[NSEW]\.?|[A-Z][\w.']+)){1,3} (?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Boulevard|Blvd|Court|Ct|Place|Way|"
                     r"Circle|Parkway|Highway|Terrace|Trail)\b")
_CLOCK_BEFORE = {"at", "by", "until", "till", "around", "from", "before", "after", "to", "about"}
_CLOCK_AFTER = re.compile(r"\s*(?:$|[.,;:!?\n]|(?:in the (?:morning|afternoon|evening)|tonight|tomorrow|today|at night|sharp|and|or|but|so|to|until|till|"
                          rf"on|because|if|when|with|for|instead|{'|'.join(WEEKDAYS)})\b)", re.IGNORECASE)
_YEAR_BEFORE = {"between", "in", "since", "of", "from", "until", "till", "by", "year", "before", "after", "during", "spring", "summer", "fall", "autumn",
                "winter", *MONTHS}
_DATE_BEFORE = re.compile(rf"\b(?:{_MONTH}) \d{{1,2}}(?:st|nd|rd|th)?,? ?$|\d(?:st|nd|rd|th) of (?:{_MONTH}),? ?$")


@dataclass
class _Number:
    start: int
    end: int
    new: str
    value: float
    changed: bool


def _under_hundred(ws: list[str]) -> tuple[int, int] | None:
    """(value, how many words) of a number from 1 to 99 at the start of the words."""
    if not ws:
        return None
    if ws[0] in _TENS:
        return (_TENS[ws[0]] + _UNITS[ws[1]], 2) if len(ws) > 1 and ws[1] in _UNITS else (_TENS[ws[0]], 1)
    v = _TEENS.get(ws[0]) or _UNITS.get(ws[0])
    return (v, 1) if v else None


def _cardinal(ws: list[str]) -> int | None:
    """ "two hundred and fifty thousand" -> 250000. None unless all the words make one number."""
    total, below, i, last = 0, 10 ** 12, 0, None
    while i < len(ws):
        group = 0
        if ws[i] == "and":
            if not last:
                return None
            i += 1
        part = _under_hundred(ws[i:])
        if part:
            group, i = part[0], i + part[1]
        if i < len(ws) and ws[i] == "hundred":
            group, i = (group or 1) * 100, i + 1
            rest = i + (i < len(ws) and ws[i] == "and")
            part = _under_hundred(ws[rest:])
            if part:
                group, i = group + part[0], rest + part[1]
        if i < len(ws) and NUMBER_SCALES.get(ws[i], 0) >= 1000:
            scale, i = NUMBER_SCALES[ws[i]], i + 1
            group = group or 1
        else:
            scale = 1
        if not group or scale >= below:
            return None
        total, below, last = total + group * scale, scale, scale > 1
    return total or None


def _value(ws: list[str]) -> tuple[float, str] | None:
    """(value, digits) of a whole number or a decimal, with "million" and "billion" kept as words."""
    tail = ""
    if len(ws) > 1 and ws[-1] in ("million", "billion"):
        ws, tail = ws[:-1], " " + ws[-1]
    scale = NUMBER_SCALES.get(tail.strip(), 1)
    if "point" in ws:
        i = ws.index("point")
        whole = 0 if ws[:i] == ["zero"] else _cardinal(ws[:i])
        after = ws[i + 1:]
        if whole is None or not after:
            return None
        if all(w in _DIGITS for w in after):
            digits = "".join(_DIGITS[w] for w in after)
        else:
            part = _under_hundred(after)
            if not part or part[1] != len(after):
                return None
            digits = str(part[0])
        return float(f"{whole}.{digits}") * scale, f"{whole:,}.{digits}{tail}"
    v = _cardinal(ws)
    return None if v is None else (v * scale, f"{v:,}{tail}")


def _pair(ws: list[str]) -> tuple[int, int] | None:
    """Two numbers said one after the other: "nineteen eighty seven", "six oh five", "fourteen twenty two"."""
    first = _under_hundred(ws)
    if not first or first[1] == len(ws):
        return None
    rest = ws[first[1]:]
    if rest[0] == "oh" and len(rest) == 2 and rest[1] in _UNITS:
        return first[0], _UNITS[rest[1]]
    second = _under_hundred(rest)
    return (first[0], second[0]) if second and second[1] == len(rest) and second[0] >= 10 else None


def _read(m: re.Match[str], text: str) -> _Number | None:
    """What this run of number words becomes, with the unit after it when that changes too."""
    said, start, end = m.group(0), m.start(), m.end()
    ws = re.split(r"[ -]", said.lower())
    before, after = text[:start], text[end:]
    left = plain((re.search(r"(\S+)\s*$", before) or [""])[0].strip())
    value, pair = _value(ws), _pair(ws)
    opens = not before.strip() or before.rstrip()[-1] in ".!?\n"
    if _NTH_FOLLOWS.match(after):
        return None  # "on the twenty first"
    if ws == ["nine", "one", "one"]:
        return _Number(start, end, "911", 911, True) if left in ("call", "called", "dial", "dialed", "calling") else None
    if ws == ["twenty", "four", "seven"]:
        return _Number(start, end, "24/7", 24, True)
    time = _AM_PM.match(after)
    if time and (pair and pair[0] <= 12 and pair[1] < 60 or value and len(ws) == 1 and value[0] <= 12):
        clock = f"{pair[0]}:{pair[1]:02d}" if pair else value[1]
        return _Number(start, end, clock + ("" if after[0] == " " else " "), 0, True)
    if pair:
        h, mm = pair
        if _STREET.match(after):
            return _Number(start, end, f"{h}{mm:02d}", h * 100 + mm, True)
        sentence = re.split(r"[.!?\n]", before)[-1]
        if left == "at" and mm % 5 == 0 and re.search(r"\b(?:bake|roast|broil|oven|preheat|grill)\b", sentence, re.IGNORECASE):
            return _Number(start, end, f"{h}{mm:02d}", h * 100 + mm, True)  # "bake at three fifty"
        planned = _APPOINTMENT.search(sentence) and (left in _CLOCK_BEFORE and re.match(r" (?:at|in) [A-Z]", after)
                                                     or mm % 5 == 0 and re.search(r"\b(?:reservation|appointment|booking)\b", sentence) and re.match(r"[.!?]?$|[.!?]\s", after))
        if h <= 12 and mm < 60 and (left in _CLOCK_BEFORE and _CLOCK_AFTER.match(after) or planned):
            return _Number(start, end, f"{h}:{mm:02d}", 0, True)
        if 16 <= h <= 20 and (left in _YEAR_BEFORE or _DATE_BEFORE.search(before)
                              or h < 20 and re.match(r"\s*(?:$|[.,;!?])", after)):
            return _Number(start, end, f"{h}{mm:02d}", h * 100 + mm, True)
        return None
    if value is None:
        return None
    v, digits = value
    article = ws[0] in NUMBER_SCALES
    if article:  # "a hundred and fifty", but not "a few hundred"
        if left != "a" or v in (100, 1000) and not re.match(r" dollars\b", after) or v == 101 or v >= 10 ** 6:
            return None
        start = before.rstrip().rfind(before.split()[-1])
    if "point" in ws and ws[0] == "one" and left == "at":
        return None  # "at one point five people left"
    money = re.match(r" (dollars|cents)\b(?: and ((?:\w+[ -])?\w+) cents\b)?", after)
    if money and money.group(1) == "dollars" and not (re.search(r"\bfeels? like\W+$", before[:start])):
        cents = money.group(2) and _under_hundred(re.split(r"[ -]", money.group(2).lower()))
        if cents and "." not in digits:
            return _Number(start, end + money.end(), f"${digits}.{cents[0]:02d}", v, True)
        return _Number(start, end + money.end(1), f"${digits}", v, True)
    if money and money.group(1) == "cents" or re.match(r" percent\b", after):
        if v >= 10 and v != 100 or "point" in ws or re.match(r" percent\b", after) and v < 10:
            return _Number(start, end, digits, v, True)
        return None
    if _STREET.match(after) and v >= 10:
        return _Number(start, end, digits.replace(",", ""), v, True)
    if left in MONTHS and before.rstrip()[-len(left)].isupper() and v <= 31 and len(before.split()) > 1:
        # a date only where nothing is counted: not "in May three people quit", "in May one of them broke", "the March one"
        day = _DAY_ENDS.match(after) and not (v == 1 and _WHICH_ONE.search(before))
        return _Number(start, end, digits, v, bool(day))
    clear = "point" in ws or len(ws) > 1 and v > 20 and v not in (100, 1000, 10 ** 6, 10 ** 9)
    if not clear or opens or said[0].isupper():
        return _Number(start, end, digits, v, False)
    if 1900 <= v < 2100 and (left in _YEAR_BEFORE or _DATE_BEFORE.search(before)):
        digits = digits.replace(",", "")
    return _Number(start, end, digits, v, True)


_DAY_ENDS = re.compile(r"\s*(?:$|[.,;:!?\n]|(?:at|through|until|from|is|was|if|because|but)\b)", re.IGNORECASE)
_WHICH_ONE = re.compile(r"\b(?:the|this|that|which|every|each|last|next|another|first|second|other) \w+ ?$", re.IGNORECASE)
_ORDINAL = "|".join(ORDINALS)
_NTH_FOLLOWS = re.compile(rf"[ -](?:{_ORDINAL}|hundredth|thousandth)\b", re.IGNORECASE)
_LATE = {"eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15, "sixteenth": 16, "seventeenth": 17,
         "eighteenth": 18, "nineteenth": 19, "twentieth": 20, "thirtieth": 30}
_DAY = rf"(?:(?:twenty|thirty)[ -](?:{_ORDINAL})|{'|'.join(_LATE)}|{_ORDINAL})"
_MONTH_DAY = re.compile(rf"\b({_MONTH}) ({_DAY})(?=\s*(?:$|[.,;:!?\n]|(?:at|to|through|until|and|or|in|for|from|is|was)\b))", re.IGNORECASE)
_DAY_OF = re.compile(rf"\b(the )({_DAY})( of (?:{_MONTH}))\b", re.IGNORECASE)


def _day(said: str) -> int:
    v = 0
    for w in re.split(r"[ -]", said.lower()):
        v += _LATE.get(w) or ORDINALS.get(w) or NUMBER_WORDS[w]
    return v


def _nth(n: int) -> str:
    return f"{n}{'th' if 10 < n < 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _month_day(m: re.Match[str]) -> str:
    n = _day(m.group(2))
    return m.group(0) if n > 31 or m.group(1) in ("may", "march") or m.group(1).isupper() else f"{m.group(1).capitalize()} {_nth(n)}"


# "February 19th and twentieth"
_AND_DAY = re.compile(rf"\b((?:{_MONTH}) \d{{1,2}}(?:st|nd|rd|th) (?:and|to|through|or) (?:the )?)({_DAY})(?=\s*(?:$|[.,;:!?\n]))")
# who pays in dollars means the weight: "£3,900 of food ... a $50 card"
_SCALES = re.compile(r"(?i)\b(?:weigh\w*|weight|food|freight|cargo|lifted|gained|luggage|flour|meat|heavy|heavier|donat\w*)\b")
_PRICED = re.compile(r"(?i)£[\d.,]+ (?:a|per|each)\b|\b(?:costs?|price[sd]?|pays?|paid|charges?|charged|fee|rent|budget|spent) (?:\w+ ){0,3}£")
_WEIGHED = re.compile(r"£(\d+(?:,\d{3})*(?:\.\d+)?)(?![\d%]| ?(?:million|billion|thousand|k|m|bn)\b)")


def _day_of(m: re.Match[str]) -> str:
    n = _day(m.group(2))
    return m.group(0) if n > 31 or n < 10 else m.group(1) + _nth(n) + m.group(3)


_LETTER_AND = re.compile(rf"\b((?:gate|room|seat|section|building|apartment|unit|bay|dock|terminal|exit|form|suite|aisle|level) [A-Z]) ((?:{_WORD})(?:[ -](?:{_WORD}))?)\b", re.IGNORECASE)


def _digits_near(text: str, n: "_Number", found: "list[_Number]") -> bool:
    """Has another number of the same sentence been turned into digits?"""
    begin = max(text.rfind(c, 0, n.start) for c in ".!?\n") + 1
    end = min((e for e in (text.find(c, n.end) for c in ".!?\n") if e >= 0), default=len(text))
    return any(o.changed and o is not n and begin <= o.start < end for o in found)


def _letter_and(m: re.Match[str]) -> str:
    """ "gate B twelve" -> "gate B12"."""
    n = _under_hundred(re.split(r"[ -]", m.group(2).lower()))
    whole = n and n[1] == len(re.split(r"[ -]", m.group(2)))
    return m.group(1) + str(n[0]) if whole and m.group(1)[-1].isupper() and not m.string.startswith(" of ", m.end()) else m.group(0)


# the speech model writes some times with a dot or with nothing: "at 9.30 in the morning", "at 14.45", "the bus leaves at 745"
_DOTTED = re.compile(r"(?i)\b(?P<before>[\w'’]+ )?(?P<at>at|by|until|till|from|around|about|before|after|to) (?P<h>2[0-3]|1\d|0?\d)(?P<dot>[. ]?)(?P<m>[0-5]\d)"
                     r"(?!\d|[.:,]\d|%|-)")
_AM_PM_DOT = re.compile(r"(?i)\b(1[0-2]|0?[1-9])\.([0-5]\d)(?=\s*[ap]\.?m\b)")
_BOOKED = re.compile(r"(?i)(\b(?:reservation|appointment|booking)\b[^.!?\n]* )(1[0-2]|[1-9])\.([0-5][05])(?=\s*(?:[.!?]?$|[.!?]\s))")
_PART_OF_DAY = re.compile(r"(?i)\s*(?:in the (?:morning|afternoon|evening)|tonight|tomorrow|today|at night|sharp|o'clock)\b")
_APPOINTMENT = re.compile(r"(?i)\b(?:meet\w*|appointment|reservation|class|flight|train|bus|lunch|dinner|breakfast|call|game|show|movie|doctor|dentist|vet|opens?|closes?|"
                          r"leaves?|arrives?|lands?|starts?|begins?|ends?|pick|party|interview|alarm|home|church|school|"
                          r"wake|see you|be (?:there|here|back|ready)|come|ready|free|available|busy|visit|practice|lesson|session|shift|concert|ferry|boat|plane|taxi|"
                          r"delivery|check[ -]?(?:in|out)|shop|store|office|library|gym|doors?)\b")
_FROM_TO = re.compile(r"(?i)\b(between) (1[0-2]|[1-9])\.([0-5][05]) and (1[0-2]|[1-9])(?:\.([0-5][05]))?(?!\d|[.:]\d|%)")
_A_DAY = re.compile(rf"(?i)\b(?:tomorrow|tonight|today|{'|'.join(WEEKDAYS)})\b")
_A_VALUE = re.compile(r"(?i)\b(?:stocks?|shares?|prices?|priced|euros?|dollars?|rates?|index|yield|score|average|version|build|ratio|level|percent|odds|valued|rated|sold|"
                      r"trading|traded|half time|halftime|points|sells?|stands|stood|inflation|room|page|gate|weighs?|million|billion|"
                      r"gas|gallons?|fuel|gpa|grades?|sugar|pressure|ph|temperature|degrees|interest|mortgage|exchange|dollar|pounds?|unemployment|growth|weigh\w*|weight|"
                      r"height|tall|speed|magnitude|earthquake|release|python|java|node|windows|update|chapter|section|article|clause|paragraph|figure|table|ounces?|"
                      r"inch|inches|feet|foot|miles?|meters?|metres?|km|kilometers?|cm|mm|liters?|litres?|grams?|kilos?|seconds|times|cents|volts?|amps?|watts?|tax|gdp|yen|"
                      r"bought|buys?|listed|offer|offers|offered|cost|costs|pay|paid|fee|per|each|a share|a piece|apiece|multiple|factor|scale|rating|stars|bid|bids|auction|bitcoin|gold|oil|silver|water|tide)\b")
# "I woke up at 5.52", "be in bed by 8.15": somebody does something then
_SOMEBODY = re.compile(r"(?i)\b(?:i|i'm|i'll|we|we're|we'll|you|you're|he|he's|he'll|she|she's|she'll|they|they're|they'll|me|him|her|us|them|everybody|everyone|kids|children|"
                       r"guests|mom|dad|wake|woke|wakes|bed|supper|brunch|coffee|practice|rehearsal|service|mass|shift|concert|parade|kickoff|pickup|drop-off|deadline|noon|due)\b")
_SET_FOR = re.compile(r"(?i)(\b(?:alarm|timer|reservations?|appointments?|booking|table|meeting|call|interview|flight|train|pickup|dinner|lunch)\b[^.!?\n]* for )(1[0-2]|[1-9])\.?([0-5][05])"
                      rf"(?=\s*(?:$|[.,!?]|(?:on|tomorrow|tonight|today|in|and|but|so|this|next)\b))(?!\.\d)")
_IT_IS = re.compile(r"(?i)\b(it's|it is|it was|make it|is it|was it) (1[0-2]|[1-9])\.([0-5]\d)(?=\s*(?:when|already|now|and|in the|at night|here|there|[ap]\.?m\b))")
_THE_TRAIN = re.compile(r"(?i)\b(the|a|my|our) (1[0-2]|[1-9])\.?([0-5][05])(?= (?:train|ferry|class|show|showing|appointment|slot)\b)")
_IT_WAS = re.compile(rf"(?i)\b(it's|it is|it was|make it) ({'|'.join(w for w, v in NUMBER_WORDS.items() if 1 <= v <= 12)}) "
                     rf"(ten|fifteen|twenty|thirty|forty|fifty)(?: (five))?(?=\s*(?:when|already|now|in the (?:morning|afternoon|evening)|at night)\b)")


def _between_times(m: re.Match[str]) -> str:
    before, after = re.split(r"[.!?\n]", m.string[: m.start()])[-1], m.string[m.end():]
    if _A_VALUE.search(before + " " + re.split(r"[.!?\n]", after)[0]) or not _CLOCK_AFTER.match(after) or before.strip() and not (
            _APPOINTMENT.search(before) or _A_DAY.search(before + after)):
        return m.group(0)
    return f"{m.group(1)} {m.group(2)}:{m.group(3)} and {m.group(4)}" + (f":{m.group(5)}" if m.group(5) else "")


_WOKE = re.compile(r"(?i)\b(?:woke|wake|wakes|got up|get up|born|died|called|calls|leave|leaves|left|arrive|arrives|arrived|landed|started|starts|ended|ends|began)\b")


def _dotted_time(m: re.Match[str]) -> str:
    at, h, mm, dotted = m.group("at").lower(), int(m.group("h")), int(m.group("m")), m.group("dot") == "."
    after, sentence = m.string[m.end():], re.split(r"[!?\n]|\.\s", m.string[: m.start("at")])[-1]
    around = sentence + " " + re.split(r"[.!?\n]", after)[0]
    planned = bool(_APPOINTMENT.search(sentence))
    if _A_VALUE.search(around) or not dotted and (not planned or h == 0 or mm % 5 or h > 12):
        return m.group(0)  # a price, a version; "at 1030" only next to a meeting or a train
    day = at in ("at", "until", "till") and mm % 5 == 0 and _A_DAY.search(around)
    if dotted and h <= 12 and (mm % 5 == 0 or _WOKE.search(sentence)) and (planned or _SOMEBODY.search(sentence)) and re.match(
            r"\s*(?:$|[.,;!?\n](?!\d)|(?:on|in|with|to|and|or|for|when|if|so|because|but|instead|sharp|this|next|every|at|from|before|after|then|please|[ap]\.?m)\b)", after):
        return m.group(0)[: m.start("h") - m.start()] + f"{h}:{mm:02d}"
    if not (_PART_OF_DAY.match(after) or _CLOCK_AFTER.match(after) and (planned or day) or planned and re.match(r" (?:at|in) [A-Z]", after)):
        return m.group(0)
    return m.group(0)[: m.start("h") - m.start()] + f"{h}:{mm:02d}"


# "at 9 15", "the 7 20 train", "it was 12 30 when he called": the model for NVIDIA cards leaves the colon out
_HM = r"(1[0-2]|[1-9]) ([0-5]\d)(?![\d.,:%-]*\d)"
_GOES_ON = (r"(?=\s*(?:$|[.,;!?\n]|(?:on|in|with|to|and|or|for|when|if|so|because|but|instead|sharp|tonight|tomorrow|today|this|next|every|until|till|at|from|by|before|after|"
            r"then|already|now|please|[ap]\.?m)\b))")
_SPACED = re.compile(rf"(?i)\b(at|by|until|till|from|around|about|before|after|between|past|it's|it is|it was|do|make it) {_HM}{_GOES_ON}")
_SPACED_THEN = re.compile(rf"(?i)(\d:\d\d(?: [ap]\.?m\.?)? (?:to|and|or|until|instead of|not|rather than)) {_HM}{_GOES_ON}")
_SPACED_THING = re.compile(rf"(?i)\b(the|a|my|our|your|his|her|their|that) {_HM}(?= (?:train|bus|flight|ferry|class|show|showing|meeting|call|appointment|slot|service|alarm)\b)")
_OH = re.compile(rf"(?i)\b(at|by|until|till|from|around|about|before|after|past|it's|it is|it was) ({_WORD}|1[0-2]|[1-9])[- ](?:o|oh|o'|o\u2019|zero) ?(one|two|three|four|five|six|seven|eight|nine|[1-9])"
                 rf"{_GOES_ON}")


_DAY_NAME = rf"(?:{'|'.join(WEEKDAYS)}|tomorrow|tonight|today)"
_ALONE = re.compile(rf"(?i)((?:^|(?<=[.!?\n] ))(?:how|what) about |(?:^|(?<=[.!?\n] ))is |\b{_DAY_NAME},? (?:at )?|\balready |\bfrom (?:1[0-2]|[1-9])(?::[0-5]\d)? (?:to|until|till) )"
                    rf"(1[0-2]|[1-9])[ .]?([0-5][05])(?=\s*(?:[.,!?]|$)(?!\d)| (?:okay|ok|good|fine|too early|too late|possible|better|all right|works?)\b)")
_ALREADY = re.compile(rf"(?i)\b(already) ({'|'.join(w for w, v in NUMBER_WORDS.items() if 1 <= v <= 12)}) (ten|fifteen|twenty|thirty|forty|fifty)(?: (five))?(?=\s*(?:[.,!?]|$))")


def _spaced(m: re.Match[str]) -> str:
    return m.group(0) if _A_VALUE.search(_around(m)) else f"{m.group(1)} {m.group(2)}:{m.group(3)}"


def _around(m: re.Match[str]) -> str:
    return re.split(r"[.!?\n]", m.string[: m.start()])[-1] + " " + re.split(r"[.!?\n]", m.string[m.end():])[0]


def _oh(m: re.Match[str]) -> str:
    hour = NUMBER_WORDS.get(m.group(2).lower()) or (int(m.group(2)) if m.group(2).isdigit() else 0)
    return f"{m.group(1)} {hour}:0{NUMBER_WORDS.get(m.group(3).lower()) or m.group(3)}" if 0 < hour < 13 else m.group(0)


def in_digits(text: str) -> str:
    """The text with its clear numbers in digits."""
    text = _FROM_TO.sub(_between_times, text)
    text = _DOTTED.sub(_dotted_time, _BOOKED.sub(r"\1\2:\3", _AM_PM_DOT.sub(r"\1:\2", text)))
    if "£" in text and "$" in text and _SCALES.search(text) and not _PRICED.search(text):
        text = _WEIGHED.sub(r"\1 pounds", text)
    text = _ALREADY.sub(lambda m: f"{m[1]} {NUMBER_WORDS[m[2].lower()]}:{NUMBER_WORDS[m[3].lower()] + (5 if m[4] else 0)}", text)
    text = _ALONE.sub(lambda m: m[0] if _A_VALUE.search(_around(m)) else f"{m[1]}{m[2]}:{m[3]}", text)
    for rule in (_SET_FOR, _IT_IS, _THE_TRAIN):
        text = rule.sub(_spaced if rule is not _SET_FOR else r"\1\2:\3", text)
    text = _IT_WAS.sub(lambda m: f"{m[1]} {NUMBER_WORDS[m[2].lower()]}:{NUMBER_WORDS[m[3].lower()] + (5 if m[4] else 0)}", text)
    text = _SPACED_THEN.sub(_spaced, _SPACED_THING.sub(_spaced, _SPACED.sub(_spaced, _OH.sub(_oh, text))))
    text = re.sub(r"\bQ (one|two|three|four)\b", lambda m: "Q" + _DIGITS[m.group(1)], text)
    if not re.search(r"(?i)\b(?:" + _WORD + "|" + "|".join([*_LATE, *ORDINALS]) + r")\b", text):
        return text
    text = _SPELLED.sub(_spelled, text)
    text = _AFTER_CUE.sub(lambda m: m.group(1) + "".join(_DIGITS[w] for w in m.group(2).lower().split()), text)
    text = _LETTER_AND.sub(_letter_and, text)
    text = _DAY_OF.sub(_day_of, _MONTH_DAY.sub(_month_day, text))
    text = _AND_DAY.sub(lambda m: m.group(1) + _nth(_day(m.group(2))), text)
    found: list[_Number] = []
    for m in _RUN.finditer(text):
        n = _read(m, text)
        if n and not (found and found[-1].changed and n.start < found[-1].end):  # "$19.99" took the cents as well
            found.append(n)
    for a, b in zip(found, found[1:]):
        # "twenty to thirty dollars": both or none; "two or three hundred": none, the first counts hundreds as well
        between = text[a.end: b.start]
        if a.changed and re.fullmatch(r"1[5-9]\d\d|20\d\d", a.new) and 1900 <= b.value < 2100 and len(between) < 6:
            b.new, b.changed = b.new.replace(",", ""), True  # "between 1995 and 2004"
        if re.fullmatch(r" (?:to|or|and|through) ", between) and a.changed != b.changed:
            if a.value < 10 <= b.value / 10 or b.changed and a.value < 10 and b.value >= 100:
                a.changed = b.changed = False
            else:
                a.changed = b.changed = True
                if b.new.startswith("$") and not a.new.startswith("$"):
                    a.new = "$" + a.new
    if found:
        for n in found:  # "bake it at 375 degrees for forty minutes": one way of writing them
            n.changed = n.changed or n.value >= 10 and (n.value not in (100, 1000) or text.startswith("one ", n.start)) and text[n.start].islower() and bool(
                re.match(r" [a-z]", text[n.end:])) and _digits_near(text, n, found)
    out, pos = "", 0
    for n in found:
        if n.changed:
            out, pos = out + text[pos: n.start] + n.new, n.end
    return out + text[pos:]
