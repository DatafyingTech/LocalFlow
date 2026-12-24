"""Work notes and a short email from a call transcript: prompts, answer format and checks.

A small model lists facts with the numbers of the transcript lines that prove them. It only proposes:
a fact is kept when those lines hold its names, numbers and key words, were said by the right person,
and speak of something that happened. The email is put together here from the kept facts.
No model is called in this file: `write` gets a function that does.
"""
from __future__ import annotations

import re
from typing import Callable, NamedTuple

Line = tuple[str, str]  # ("me" or "caller", text)


class Fact(NamedTuple):
    kind: str  # one of KINDS
    lines: tuple[int, ...]  # numbers of the transcript lines, counted from 1
    text: str
    sure: bool = True  # False: may be right, but the technician has to look
    proof: tuple[int, str] = (0, "")  # line and words of the call it rests on


KINDS = ("problem", "cause", "found", "did", "caller did", "result", "advice", "open")

# ---------------------------------------------------------------- words
_DIGIT = dict(zero=0, oh=0, one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, first=1, second=2, third=3, fourth=4, fifth=5)
_TEEN = dict(ten=10, eleven=11, twelve=12, thirteen=13, fourteen=14, fifteen=15, sixteen=16, seventeen=17, eighteen=18, nineteen=19)
_TENS = dict(twenty=20, thirty=30, forty=40, fifty=50, sixty=60, seventy=70, eighty=80, ninety=90)
_IRREGULAR = dict(
    took="take", taken="take", sent="send", ran="run", found="find", told="tell", said="say", stuck="stick", rebuilt="rebuild", lost="lose",
    broke="break", broken="break", heard="hear", wrote="write", written="write", gave="give", given="give", got="get", gotten="get", went="go",
    gone="go", came="come", saw="see", seen="see", put="put", made="make", began="begin", begun="begin", chose="choose", kept="keep",
    brought="bring", bought="buy", froze="freeze", frozen="freeze", held="hold", knew="know", knows="know", spoke="speak", tried="try", tries="try",
    copied="copy", copies="copy", applied="apply", verified="verify", freed="free", ids="id", replied="reply", is_="be")


def _stem(word: str) -> str:
    w = _IRREGULAR.get(word, word)
    for ends in (("ations", "ation", "ingly", "ings", "ing", "edly", "ied", "ies", "ed", "es", "s", "ly", "er", "or"), ("er", "or")):  # "ordered", "orders" and "order" meet
        for end in ends:
            if w.endswith(end) and len(w) - len(end) >= 3 and not (end == "s" and w.endswith("ss")):
                w = w[: -len(end)] + ("y" if end in ("ied", "ies") else "")
                if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "aeiouls":
                    w = w[:-1]
                break
        else:
            break
    return w[:-1] if len(w) > 3 and w.endswith("e") else w


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+", text.lower().replace("'", "").replace("\u2019", ""))


def _first(text: str) -> str:
    return (_words(text) or [""])[0]


def _spoken_numbers(words: list[str]) -> set[str]:
    """Every number the words can stand for: "forty two" gives 42, 40 and 2, "one point two" gives 1.2."""
    out: set[str] = {w for w in words if w.isdigit()}
    i = 0
    while i < len(words):
        w = words[i]
        one = _DIGIT.get(w, _TEEN.get(w))
        if one is not None:
            out.add(str(one))
        if w in _TENS:
            n = _TENS[w]
            out.add(str(n))
            if i + 1 < len(words) and 0 < _DIGIT.get(words[i + 1], 0) < 10:
                n += _DIGIT[words[i + 1]]
                out.add(str(n))
                i += 1
            one = n
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if one is not None and 0 < one < 10 and nxt in _TENS:  # "one twenty five"
            after = _DIGIT.get(words[i + 2], 0) if i + 2 < len(words) else 0
            out.add(str(one * 100 + _TENS[nxt] + (after if after < 10 else 0)))
        value = one if one is not None else int(w) if w.isdigit() and len(w) < 7 else None
        if value is not None and nxt in ("hundred", "thousand"):
            total = value * (100 if nxt == "hundred" else 1000)
            out.add(str(total))
            rest = [r for r in words[i + 2: i + 5] if r != "and"]
            tail = 0
            for r in rest[:2]:
                if r in _TENS or r in _TEEN or r in _DIGIT:
                    tail += _TENS.get(r, _TEEN.get(r, _DIGIT.get(r, 0)))
                else:
                    break
            out.add(str(total + tail))
        i += 1
    return out


class _Glued:
    """Words that speech recognition or spelling has torn apart: "display port", "AP dash LT dash zero four four".
    `x in glued` is true when x begins at the beginning of a word and, unless it has a digit, goes on into the next."""

    def __init__(self, texts: list[str]):
        self._parts: list[list[str]] = []
        for text in texts:
            words = [w for w in _words(text) if w not in ("dash", "minus", "hyphen", "underscore", "dot", "point", "slash", "backslash", "um", "uh")]
            self._parts.append([w if w in ("first", "second", "third") else str(_DIGIT.get(w, _TEEN.get(w, _TENS.get(w, w)))) for w in words])

    def __contains__(self, wanted: str) -> bool:
        digits = any(c.isdigit() for c in wanted)
        for words in self._parts:
            for i, first in enumerate(words):
                if not (first.startswith(wanted) if len(first) >= len(wanted) else wanted.startswith(first)):
                    continue
                if len(first) >= len(wanted):
                    if digits:
                        return True
                    continue
                if "".join(words[i: i + 12]).startswith(wanted):
                    return True
        return False


class _Evidence:
    """What some transcript lines can prove."""

    def __init__(self, texts: list[str]):
        words = [w for t in texts for w in _words(t)]
        self.stems = {_stem(w) for w in words}
        self.numbers = _spoken_numbers(words)
        self.condensed = _Glued(texts)

    def has_number(self, token: str) -> bool:
        flat = re.sub(r"[^a-z0-9]", "", token.lower())
        parts = re.findall(r"\d+", token)
        if flat.isdigit() and len(flat) < 3 or re.fullmatch(r"\d+[.:,]\d+", token):
            return all(p in self.numbers or p.lstrip("0") in self.numbers for p in parts)
        return flat in self.condensed or all(p in self.numbers for p in parts) and (flat.isdigit() or len(re.sub(r"\d", "", flat)) < 3)

    def has_word(self, word: str) -> bool:
        s = _stem(word)
        if s in self.stems or any(o in self.stems for o in _same(s)):
            return True
        return len(s) >= 4 and (s in self.condensed or any(x[:5] == s[:5] and len(s) >= 5 for x in self.stems))


# Words that mean the same step. A note may use one when the call has another of its group.
_GROUPS = [set(map(_stem, g.split())) for g in (
    "restart reboot", "uninstall remove delete clear clean disconnect", "connect remote hop jump accept", "check look verify confirm test try see show",
    "launch open start", "change switch set update", "assign give add", "plug connect reconnect push", "enable activate turn", "disable turn stop",
    "revoke sign", "repair fix", "create make open", "order request", "submit send", "escalate send assign forward transfer", "transfer connect",
    "identify find see", "microphone mic", "laptop computer machine pc", "monitor screen display", "application app program", "recreate add create",
    "reinstall install", "unresponsive nothing", "disconnection disconnect drop lose", "wireless wifi", "remap map", "reconfigure set change",
    "attempt try", "swap change replace take put", "mail email", "log sign", "provide give send", "locate find", "install download",
    "link add", "press click push", "run start", "persist still again", "persist continue keep", "staff people team", "arrive bring come", "content folder file", "notify tell inform let know note", "claim say", "state status",
    "appear show open", "visible see show", "return back", "disable off", "enable on", "freeze stick", "reappear back", "contact call", "incorrect wrong", "duplicate twice double copy", "document file", "require want ask need", "expire run", "swap bring", "retrieve get take")]


# The same for steps, where "stopped" must not pass for "turned off".
_STEPS = [set(map(_stem, g.split())) for g in (
    "restart reboot", "uninstall remove delete", "clear clean empty delete", "remove disconnect delete", "connect remote", "change switch set", "swap replace change", "assign give add",
    "plug connect reconnect push", "revoke sign", "submit send", "escalate send assign forward transfer", "order request", "create make open", "reinstall install", "restore recover", "map remap",
    "run start", "open launch start", "press click push", "log sign", "link add", "enter type put", "test try check", "adjust set change", "notify tell", "install download")]


# Different names for one thing, safe enough to count as the same word.
_NOUNS = [set(map(_stem, g.split())) for g in ("laptop computer machine pc workstation", "monitor screen display", "microphone mic", "application app program", "home house", "mail email", "wireless wifi", "ticket request case", "document file", "incorrect wrong", "duplicate twice double")]


# "I've reset it" can only mean one of these when it was just spoken of.
_PAIRS = {_stem(v): {_stem(n) for n in names.split()} for v, names in dict(reset="password", unlock="account", close="ticket request", restart="computer laptop outlook service spooler", assign="license ticket",
          install="program app software", uninstall="program app", plug="cable cord", unplug="cable cord", reopen="ticket", press="button", replace="cable battery").items()}


def _same_step(stem: str) -> set[str]:
    return {stem}.union(*(g for g in _STEPS if stem in g))


def _same(stem: str) -> set[str]:
    return set().union(*(g for g in _GROUPS if stem in g))


# Words a note may use without proof: they carry no fact of their own.
_FREE = {_stem(w) for w in """a an the and or but so then than that this these those there here it its he she they them their his her him who which what when while where
    after before again also still now once as at by for from in into of on onto off out over to up down with within without via per if is are was were be been being has have
    had do does did not no can could would will should may might must caller user technician customer support team service report state say said mention note describe ask tell
    inform advise suggest recommend instruct request confirm issue problem error message call back up later next today session computer all any some each both other another own new
    old same successful successfully correct correctly properly normal normally work able unable cannot because due during about until since only just via using use used needed need
    try tried show showing appear display receive get got become remain see seen found find check test verify step process several multiple one two himself herself themselves own
    more less further additional still remote remotely device system unit item option setting location located existing current currently previous previously initial initially available present
    create created provide provided indicate confirming including include related regarding concerning cause caused result resulting resolve resolved purpose access accessible function functional case matter ticket
    s t re ve ll d m im ive didnt doesnt isnt wasnt cant couldnt wont dont""".split()}


# ---------------------------------------------------------------- who did what
_LATER = re.compile(r"\b(tomorrow|tonight|later|next (week|time)|next month|monday|tuesday|wednesday|thursday|friday|when(ever)? you|when he|when she|once (it|he|she|you|they)|"
                    r"as soon as|if|unless|in the meantime|this (afternoon|evening)|around \w+ then|by then|would|could|might|maybe|should|instead|allowed to)\b", re.I)
_SURE = re.compile(r"\b(done|finished|stopped|started|all set|there (you|we) go|that's (it|in|on|off|sent|gone)|sent|added|okay,? all off)\b", re.I)
_OPTION = re.compile(_LATER.pattern + r"|\b(don't|you can|need to|have to|want to|next time|watch|make sure|keep|will|today|after|recommend|suggest|advise)\b", re.I)
_TEST_IT = re.compile(r"\b(try (it )?(again|now)|try the|go ahead|say something|better\?|how about now|does it work|you're (on|in|all set))", re.I)
_LOOK = {_stem(w) for w in "check look see test try verify confirm review inspect examine ping scan search view open connect remote run".split()}
_HARMLESS = {_stem(w) for w in "check look see verify confirm review inspect examine view note find identify determine discover".split()}
_WHO = {**dict.fromkeys(("colleague", "guy", "team", "people", "company", "son", "daughter", "cousin", "wife", "husband", "someone", "nobody", "everybody", "everyone", "electricians", "technician", "manager", "boss"), "it"), **dict.fromkeys(("i", "i'm", "im", "i've", "ive", "we", "we're", "we've", "let", "lemme", "i'd"), "now"), **dict.fromkeys(("i'll", "we'll"), "plan"), "you": "you", "you'll": "it", "you're": "it",
        "you've": "it", **dict.fromkeys(("he", "she", "they", "somebody", "someone", "it", "that", "that's", "it's", "there", "there's", "they're", "they've", "this", "who", "which"), "it")}
_FILLER = {"okay", "ok", "so", "now", "well", "alright", "um", "uh", "yeah", "yes", "no", "great", "good", "just", "also", "first", "right", "oh", "ha", "perfect", "sure", "me", "us", "go", "ahead"}
_NOT = {"not", "don't", "didn't", "can't", "cannot", "never", "haven't", "won't", "wouldn't", "rather", "isn't", "wasn't", "couldn't", "doesn't", "without"}


class _Act(NamedTuple):
    line: int
    side: str
    stem: str
    state: str  # done, says ("I'm going to"), plan ("I'll"), told (the other one is asked to), maybe
    sentence: int  # which one in that line
    at: int  # where the word starts in that sentence
    active: bool  # "I'm clearing the queue", not "it's cleared" or "the request"
    other: bool  # told of somebody else or of no one: "the part is ordered"


_BASE = """accept access activate add adjust approve ask assign attach back block book bring buy call cancel change check clean clear click close configure connect contact copy create
    deactivate delete deploy disable disconnect dismount download drop eject email empty enable enter erase escalate expand export extend file find fix flip flush force format forward free give
    grant import initiate inspect install invite join kill label launch leave limit link list load lock log look make map mark migrate mount move mute open order pair patch ping plug point post power
    press print provide publish pull push put quarantine quit reactivate rebuild reboot recalibrate reconnect recover recreate redirect refresh register reimage reinstall release
    remap remote remove rename repair replace reply report request resend reset resolve restart restore resume retry retype return revert revoke roll run save scan schedule search select
    send set share shorten shut sign start stop store submit swap switch sync take tap tell test transfer trigger trust try turn type uninstall unlock unmute unpair unplug update upgrade upload
    verify view wait walk wipe write convert renew reserve keep forward refund compress shrink export raise lower pick""".split()
_VERBS = {_stem(v) for v in _BASE}


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<!\bmr\.)(?<!\bms\.)(?<!\bdr\.)(?<!\bmrs\.)(?<!\bst\.)(?<=[.!?])\s+", text, flags=re.I) if s.strip()]


def _acts(lines: list[Line]) -> list[_Act]:
    """Steps the speakers mention, and how sure it is that they happened."""
    out: list[_Act] = []
    for n, (side, text) in enumerate(lines, 1):
        for number, sentence in enumerate(_sentences(text.lower().replace("\u2019", "'"))):
            later, asks = bool(_LATER.search(sentence)), sentence.rstrip().endswith("?")
            before_state = ""  # of the last verb: "I'd rather wipe it and set it up" does not say that anything was set up
            then = False
            aside = False  # inside "because ..." or "so we ..."
            mode, fresh, happened = "", True, False  # who is speaking of whom; at the start of a clause; the clause already has a finished verb
            found = list(re.finditer(r"[a-z']+|[,;]", sentence))
            words = [m[0] for m in found]
            for i, w in enumerate(words):
                if w in ",;":
                    fresh, happened, aside = True, False, False
                    continue
                if w in ("because", "'cause", "since") or w == "so" and i and words[i - 1] not in (",", ";", "and", "okay") and words[i + 1: i + 2] and words[i + 1] in ("we", "you", "it", "they", "he", "she", "that", "nobody", "everybody"):
                    aside = True
                if w in ("is", "are", "was", "were") and i and words[i - 1] not in _WHO and words[i - 1] not in (",", ";", "and", "then") and words[i - 1] not in _FILLER and next((x for x in words[i + 1:] if x not in _FILLER), "").endswith("ing"):
                    mode = "it"  # "Teams was starting twice"
                if w in _FILLER:
                    continue
                before = words[max(0, i - 4): i]
                if w in _WHO:
                    mode, fresh, happened = _WHO[w], False, False
                    continue
                stem, ing = _stem(w), w.endswith("ing")
                past = w.endswith("ed") or w in _IRREGULAR and w != "put" or w in ("put", "set", "reset", "shut") and mode in ("now", "it")
                then = then or w == "then"
                starts, fresh = fresh, w in ("and", "then")
                if not ing and not w.endswith("ed") and words[i - 1: i] and words[i - 1] in ("a", "an", "the", "this", "your", "my", "any", "no", "another", "new", "our", "that"):
                    continue
                if stem == "call" and words[i + 1: i + 2] and words[i + 1] in ("for", "about", "because", "back", "from", "you", "to", "in", "again"):  # "I'm calling for my boss"
                    continue
                if w in ("and", "then") or stem not in _VERBS or w.endswith("s") and not w.endswith("ss"):
                    continue
                led = [b for b in words[:i] if b not in _FILLER][-1:]
                if past and not mode and led and led[0] not in (",", ";", "and", "then", "already"):  # "my colleague removed it"
                    mode = "it"
                if w in ("put", "set", "reset", "shut") and led == ["and"] and before_state in ("maybe", "plan", "says", "told"):
                    state = before_state
                elif any(b in _NOT for b in before) or not ing and not past and set(before) & {"can", "could", "would", "might", "may"} or then and not ing and not past and mode in ("now", "plan"):
                    state = "maybe"
                elif mode == "you" or not past and not ing and (starts and mode in ("", "you") or before[-1:] == ["please"]):
                    state = "maybe" if later else "told"
                elif asks:
                    state = "maybe"
                elif ing and mode in ("now", "") or past and mode in ("now", "", "it"):
                    state = "maybe" if later or mode == "it" and side == "me" and not re.search(r"\b(it's|that's|is|are|was)\b", sentence) else "done"
                elif happened:  # a noun that looks like a verb: "I've put in the request"
                    state = "done"
                elif mode in ("now", "plan"):
                    state = "maybe" if later or mode == "plan" and "today" in words else "plan" if mode == "plan" else "says"
                else:
                    state = "maybe"
                if aside and state in ("done", "says", "plan"):
                    state = "maybe"
                active = mode in ("now", "plan") and (ing or past or not happened) and not (past and before[-1:] and before[-1] in ("i'm", "am", "is", "was", "are"))
                direct = [b for b in words[:i] if b not in _FILLER][-1:]
                active = active and (not past or direct[0:1] and (direct[0] in _WHO or direct[0] in (",", "and", "have", "already", "then", "got")))
                happened = happened or state == "done"
                before_state = state
                out.append(_Act(n, side, stem, state, number, found[i].start(), bool(active), mode == "it" and not (before[-1:] and before[-1] in ("it's", "that's", "it"))))
    return out


# ---------------------------------------------------------------- the checks
_YES = re.compile(r"\b(yes|yeah|yep|works?|working|worked|fine|great|perfect|awesome|beautiful|good|there (it|we) (is|go|are)|it's (all )?(in|back|there|running|fixed)|i'm (back )?in|came|"
                  r"coming|comes|back|connected|opened|loading|see it|i see|says connected|can (see|hear|open|print)|better|faster|saved|approved|installed|allowed|lifesaver|found|clean|got)\b", re.I)
_NO = re.compile(r"\b(blocked|no|nope|not|nothing|still|same|doesn't|didn't|isn't|won't|can't|cannot|error|fail(ed|s|ing)?|black|again|never|broken|unable|wrong|missing|crash\w*|slow|aw)\b", re.I)
_GOOD_NOTE = re.compile(r"\b(success\w*|resolved|fixed|works?|worked|working|fine|connected|restored|back|able to|can|could|passed|solved|normal\w*|correct\w*|opened|online|printed|finding|visible|faster|can now|now (has|shows|prints|opens|points|finds)|came out|unlocked|logged in|moves)\b", re.I)
_BAD_NOTE = re.compile(r"\b(not|still|no|nothing|fail\w*|same|error|unable|cannot|can't|couldn't|didn't|doesn't|unsuccessful\w*|persist\w*|black|slow)\b", re.I)
_WORKS = re.compile(r"\b(works?|worked|working|functional|operational|available|restored|online|back (up|online|on)|up again|running again)\b", re.I)
_CONFIRM = re.compile(r"\b(works|working(?! (from|on|in|at|with))|(that|it) worked(?! (yesterday|on|before|last|friday|until))|came out|coming out|(it's|they're|are) (all )?back|i'm (back )?in\b|connected|opened|it's open|loading|loaded|there it is|all there|i (can )?see (it|them|my|you|the)|i can (see|hear|open|print|change|edit)|"
                      r"hear (you|me|myself)|finding|i found|that did it|no problem|faster|saved(?! (my|me|us|the day))|fixed|sees|moving|better|much better|showing up|it's (fine|good|calm|quiet|gone|in) now|(it|that|they)('s| is|'re)? (stopped|rings?|ringing|opens|prints|printing|loads)|new (e?mails?|messages)|(e?mails?|messages) (are|is) coming in|it's in\b(?! (a|an|the|my|use))|(he|she|they)('s|'re| is| are) in\b(?! (a|an|the|his|her|their|my|our|on|at|until|till|for)\b)|(it|that) runs|i see \w+(?=!)|there (i am|you are|they are|he is|she is))\b", re.I)
_ASSENT = re.compile(r"\b(okay|ok|done|yes|yep|yeah|alright|got it|reported|clicked|in)\b", re.I)
_REFUSE = re.compile(r"\b(can i do (it|that)|later|not now|can't|cannot|hold on|wait|no)\b", re.I)
_MARK = re.compile(r"\b(it came back|came back|done|finished|stopped|started|added|there (we|you) go|try (it )?(again|now)|try the|say something|better\?|go ahead|one second|that's (it|done|in|off)|okay,? (it|that|all|i see|so i see)|now)\b", re.I)
_CALL_BACK = re.compile(r"\b(call|contact|phone|ring)\b.*\b(if|when|in case|unless)\b|\b(if|when|in case)\b.*\b(call|contact)\b", re.I)
_CHAT = re.compile(r"(the )?(caller |technician )?(also |then )?(ask|said|say|told|stat|not(ed|ic)|thank|agree|acknowledg|express|compliment|greet|introduc|explain|mention|answer|respond|repl(y|ied)|joke|apolog|offer|wish|"
                   r"see you|good luck|have a |.*bgood timeb|identif|provided (the|his|her|their|a) (name|number|asset|computer|ticket|employee))", re.I)
_HEDGE = re.compile(r"\b(maybe|probably|might|could be|i think|i guess|perhaps|or something)\b", re.I)
_CODE = re.compile(r"[a-z]*\d[\w.:-]*|[A-Z]{2,}(?:-[A-Z0-9]+)+", re.I)


def _confirms(text: str) -> bool:
    """Good news with no bad news after it."""
    text = " ".join(x for x in _sentences(text.replace("\u2019", "'")) if not x.endswith("?") and not re.search(r"\b(when|if|until|once|would|should|before|yesterday)\b", x, re.I))
    text = re.sub(r"\b(stopped|stops|quit|not|isn't|wasn't|never|without|isn't really|\w+n't)\s+(even |really |quite )?(work\w*|connect\w*|open\w*|load\w*|print\w*)", "not", text, flags=re.I)
    last = max((m.end() for m in _CONFIRM.finditer(text)), default=0)
    return bool(last) and not re.search(r"\b(but|not|no|nope|error|black|still|wait|same)\b", text[last:], re.I)


def _short(text: str, most: int = 14) -> str:
    words = text.split()
    return " ".join(words[:most]) + (" ..." if len(words) > most else "")


def _near(lines: list[Line], cited: tuple[int, ...], reach: int) -> list[int]:
    return sorted({n for c in cited for n in range(c - reach, c + reach + 1) if 1 <= n <= len(lines)})


# What speech recognition makes of a few words that every ticket has.
_HEARD = ((r"\bspool(?:er)? or\b(?: or\b)?", "spooler"), (r"\bbit locker\b", "BitLocker"), (r"\bone drive\b", "OneDrive"), (r"\bout look\b", "Outlook"), (r"\bshare point\b", "SharePoint"),
          (r"\bwi ?fi\b", "Wi-Fi"), (r"\bdisplay port\b", "DisplayPort"), (r"\bv p n\b", "VPN"), (r"\bfile vault\b", "FileVault"))


def _tidy(text: str) -> str:
    """Spoken signs and digits as written ones, no leading "Technician"."""
    t = " ".join(text.split()).strip(" -*\u2022")
    for wrong, right in _HEARD:
        t = re.sub(wrong, right, t, flags=re.I)
    t = re.sub(r"\s+(?:dash|hyphen)\s+(?=\w)", "-", t)
    digits = "zero|oh|one|two|three|four|five|six|seven|eight|nine"
    t = re.sub(rf"\b(?:{digits})(?:[ -](?:{digits}))+\b", lambda m: "".join(str(_DIGIT[w]) for w in re.split("[ -]", m[0].lower())) if m[0].count(" ") + m[0].count("-") > 1 else m[0], t, flags=re.I)
    t = re.sub(r"\bexpired in (?=\w+ (days|weeks|hours|minutes|months))", "expires in ", t)
    t = re.sub(r"\bat (\d{1,2})(\d\d)(?= (?:this morning|this afternoon|am|pm|a\.m|p\.m))", r"at \1:\2", t)
    t = re.sub(r"^(?:the )?technician (?:then |also )?(?=\w+ed\b|\w+)", "", t, flags=re.I)
    return t[:1].upper() + t[1:] + ("" if t.endswith((".", "!", "?")) else ".") if t else ""


def _steps(text: str) -> list[str]:
    """Stems of the finished steps a note claims."""
    out = []
    words = re.findall(r"[a-z']+", text.lower())
    for i, w in enumerate(words):
        if _stem(w) in _VERBS and (w.endswith("ed") or w in _IRREGULAR or w in ("put", "set", "reset", "shut")) and not (i and words[i - 1] in ("is", "are", "was", "were", "be", "been", "the", "a", "an", "get", "got", "not", "no")):
            out.append(_stem(w))
    return out


def _passives(text: str) -> list[str]:
    """Steps told without a doer: "a new cable was ordered"."""
    return [_stem("leave" if m[2].lower() == "left" else m[2].lower()) for m in re.finditer(r"\b(was|were|been|got)\s+(?:also |then |now )?(\w+)", text, re.I)
            if m[2].lower() == "left" or _stem(m[2].lower()) in _VERBS and (m[2].lower().endswith("ed") or m[2].lower() in _IRREGULAR or m[2].lower() in ("put", "set", "reset"))]


def _object(text: str, step: str) -> str:
    """The thing a step was done to: the last noun before the next small word."""
    words = _words(text)
    at = next((i for i, w in enumerate(words) if _stem(w) == step), -1)
    if at < 0:
        return ""
    found = ""
    for w in words[at + 1:]:
        if w in ("on", "in", "into", "to", "from", "for", "with", "at", "of", "and", "by", "after", "so", "that", "which", "if", "when", "as", "off", "out", "up", "over", "back", "again"):
            if found:
                break
            continue
        if not w.isdigit() and len(w) > 2 and _stem(w) not in _FREE and w not in _VAGUE and w not in _DIGIT:
            found = _stem(w)
    return found


class Checker:
    def __init__(self, lines: list[Line], secret: Callable[[str], bool] | None = None):
        self.lines = lines
        self.seen: list[tuple[_Act, bool]] = []  # the acts that proved the steps of the last note
        self.acts = _acts(lines)
        self.each = [_Evidence([t]) for _, t in lines]
        self.all = _Evidence([t for _, t in lines])
        self.people = _learn_names(lines) - _NAMES

    def places(self, f: Fact) -> list[tuple[int, ...]]:
        """Where in the call a fact may come from: the lines that share the most and the rarest words with it."""
        words = {_stem(w) for w in _words(f.text)} | {n for n in _spoken_numbers(_words(f.text))}
        words = {w for w in words if w not in _FREE or w.isdigit()}
        weight = {w: 1 / (1 + sum(w in e.stems or w in e.numbers for e in self.each)) for w in words}
        own = [sum(v for w, v in weight.items() if w in e.stems or w in e.numbers or _same(w) & e.stems) for e in self.each]
        score = [own[i] + 0.5 * (own[i - 1] if i else 0) + 0.5 * (own[i + 1] if i + 1 < len(own) else 0) for i in range(len(own))]
        best = sorted((i for i in range(len(own)) if own[i] > 0), key=lambda i: -score[i])[:4]
        given = [tuple(n for n in f.lines if 1 <= n <= len(self.lines))] if f.lines else []
        return [g for g in given if g] + [(i + 1,) for i in best]

    def why_not(self, f: Fact) -> tuple[Fact, str]:
        """The fact, put right where the lines allow it, and why it cannot stay ("" when it can)."""
        lines = self.lines
        self.seen, self.loose = [], False
        if not f.lines or not all(1 <= n <= len(lines) for n in f.lines):
            return f, "no such line"
        if len(f.text.split()) < 2 or _CHAT.match(f.text) and not (f.kind in ("advice", "open") and f.text.lower().startswith("ask ")):
            return f, "nothing in it"
        wide, far = (_Evidence([lines[n - 1][1] for n in _near(lines, f.lines, reach)]) for reach in (3, 8))
        for token in _CODE.findall(f.text):
            if re.search(r"\d", token) and not wide.has_number(token.rstrip(".:-")):
                return f, f"number {token}"
        bare = _CODE.sub(" ", f.text)
        figures = _spoken_numbers(_words(bare)) - {"1", "2"} | {t.lower().rstrip(".:-") for t in _CODE.findall(f.text) if re.search(r"\d", t)}
        things = {_stem(w) for w in _words(bare) if len(w) > 2 and w not in _DIGIT and w not in _TEEN and w not in _TENS and _stem(w) not in _FREE and w not in ("hundred", "thousand", "percent", "gave", "give", "got", "took", "take", "now")} - {_stem(w) for w in _VAGUE}
        for figure in figures if len(things) > 1 else ():
            if len(figure) > 4 or re.search(r"[a-z]", figure):  # a ticket number belongs to nothing else
                continue
            spots = [n for n in _near(lines, f.lines, 3) if self.each[n - 1].has_number(figure)]
            tie = max((sum(any(t in e.stems or t in e.condensed for e in (self.each[k - 1] for k in _near(lines, (n,), 1))) for t in things) / len(things) for n in spots), default=1)
            if tie < 0.5:
                return f, f"number {figure} belongs to something else"
            self.loose = self.loose or tie < 0.7
        unknown = 0
        for number, w in enumerate(re.findall(r"[A-Za-z']+", bare)):
            low = re.sub(r"'s$|'", "", w.lower())
            stem = _stem(low)
            if low in _TEEN or low in _TENS:
                if not wide.has_number(str(_TEEN.get(low, _TENS.get(low)))):
                    return f, f"number {low}"
                continue
            if stem in _FREE or low in _DIGIT or low in ("hundred", "thousand", "percent") or len(low) < 3 and not w.isupper():
                continue
            near = wide if stem in _VERBS or f.kind == "open" else far
            if not near.has_word(low) and (stem in _VERBS or sum(stem in e.stems for e in self.each) < 3):
                unknown += 1  # one ordinary word of its own makes a note unsure, a name or a second one ends it
                self.loose = True
                if unknown > 1 or len(set(_words(bare)) - set(_VAGUE)) < 5 or w[0].isupper() and number or _BAD_NOTE.fullmatch(low) or _GOOD_NOTE.fullmatch(low):
                    return f, f"word {low}"
        f, why = self._doer(f)
        if why:
            return f, why
        near = [a for a in self.acts if a.line in _near(lines, f.lines, 3)]
        for step in _passives(f.text) if f.kind in ("found", "result", "did") else ():
            if step in ("log", "sign") and any(re.search(r"\bi'm (back )?in\b|\bit took it\b", t.replace("\u2019", "'"), re.I) for side, t in lines[max(0, f.lines[0] - 5): f.lines[0] + 8] if side == "caller"):
                continue
            if step not in _HARMLESS and not any(a.stem in _same_step(step) and (a.state == "done" or a.side == "me" and (a.state in ("says", "plan") and self._followed(a) or a.state == "told" and self._obeyed(a))) for a in near) \
                    and not re.search(rf"\b(is|are|was|were|been|it's|that's|has|got)\s+(\w+\s+)?\w*{re.escape(step[:4])}", " ".join(lines[n - 1][1] for n in _near(lines, f.lines, 1)), re.I):
                return f, f"step not proved: {step}"
        around = " ".join(lines[n - 1][1] for n in _near(lines, f.lines, 1))
        for name in set(re.findall(r"\b([A-Z][a-z]{2,})\b", f.text)) & self.people:
            rest = {_stem(w) for w in _words(f.text)} - _FREE - {_stem(p.lower()) for p in self.people}
            told = [x for n in _near(lines, f.lines, 4) for x in _sentences(lines[n - 1][1]) if re.search(rf"\b{name}\b", x)]
            others = {p for n in _near(lines, f.lines, 4) for p in re.findall(r"\b[A-Z][a-z]{2,}\b", lines[n - 1][1])} & self.people - {name}
            asked = re.search(rf"\b(call|ask|contact|email|tell|to|with)\s+{name}\b", f.text, re.I)
            if (others and f.kind in ("found", "problem", "result", "cause") or asked and f.kind in ("advice", "open")) and rest and told and not any(rest & ({_stem(w) for w in _words(x)} | set().union(*(_same(_stem(w)) for w in _words(x)))) for x in told):
                return f, f"nobody said that of {name}"
        for m in _COMPARE.finditer(f.text):
            if not re.search(rf"\b{m[1]}\b", around, re.I) and not (m[1].lower() in ("all", "every", "none", "never", "only", "always") and re.search(r"\b(all|every\w*|each|none|no|never|not|only|just|always|whole|both)\b", around, re.I)):
                return f, f"nobody said {m[1].lower()}"
        for m in re.finditer(r"\bnot (?:the|a|an|on the|in the) (\w+)", " ".join(lines[n - 1][1] for n in _near(lines, f.lines, 2)), re.I):
            if not re.search(r"\b(not|n't|no|instead)\b|n't\b", f.text, re.I) and any(w[:4] == m[1].lower()[:4] for w in _words(f.text) if len(m[1]) > 3):
                return f, "the opposite was said"
        if f.kind in ("found", "problem", "cause") and self._closest(f).endswith("?"):
            at = next((n for n in _near(lines, f.lines, 1) if self._closest(f) in lines[n - 1][1]), f.lines[0])
            answer = lines[at][1] if at < len(lines) else ""
            if re.search(r"\b(no|not|without)\b|n't", f.text) and not re.search(r"\b(no|not|without)\b|n't", self._closest(f)) or not re.match(r"\W*(oh\W+)?(yes|yeah|yep|correct|right|sure|exactly)\b", answer, re.I):
                return f, "asked, not found"
        if f.kind == "found" and not _SENTENCE.search(f.text) and not re.search(r"\b(no|not|stuck|missing|wrong|error|only)\b", f.text, re.I):
            return f, "not a finding"
        if f.kind in ("found", "result") and re.match(r"\w+ing\b", f.text) and len(f.text.split()) < 7:
            return f, "not a finding"
        said = " ".join(lines[n - 1][1] for n in f.lines)
        if f.kind == "problem":
            if any(a.side == "me" and a.state == "done" and a.stem in _same_step(p) for p in _passives(f.text) for a in near):
                return f, "a step, not a problem"
            if self._speaker(f) == "me" and (not _TICKET.search(said) or f.lines[0] > 12):
                f = f._replace(kind="found")
        if f.kind == "result":
            good, bad = bool(_GOOD_NOTE.search(f.text)), bool(_BAD_NOTE.search(f.text))
            if good and not bad and not _YES.search(around) or bad and not _NO.search(around):
                return f, "result not heard"
        if f.kind in ("found", "result", "did", "open", "cause", "problem") and re.search(r"\b(resolved|fixed|solved|caused (some |the |an |any )?(issues?|problems?|trouble))\b", f.text, re.I):
            return f, "says nothing exact"
        if m := re.search(r"\b(due to|because of|because|caused by|caused)\b", f.text, re.I):
            part = f.text[m.end():] if m[1].lower() != "caused" else f.text[: m.start()]
            why = {_stem(w) for w in _words(part)} - _FREE
            links = [n for n in _near(lines, f.lines, 4) if _CAUSAL.search(lines[n - 1][1].replace("\u2019", "'"))]
            whole = {_stem(w) for w in _words(f.text)} - _FREE
            if why and m[1].lower() != "caused" and all(any(w in self.each[n - 1].stems for n in _near(lines, f.lines, 1)) for w in whole):
                self.loose = True  # both halves stand side by side, only the "because" is the model's
            elif why and not any(sum(any(w in self.each[k - 1].stems for k in _near(lines, (n,), 2)) for w in why) >= 0.7 * len(why) for n in links):
                return f, "a reason nobody gave"
        if re.search(r"\b(due to|because|caused by|as a result of|thanks to)\b", f.text, re.I) and not self.loose and not re.search(r"\b(because|that's why|due to|caus\w+|so that|tells us|that's the (one|reason|problem)|brings?|block\w*)\b", around.replace("\u2019", "'"), re.I):
            return f, "a reason nobody gave"
        if f.kind == "result" and _WORKS.search(f.text) and not _BAD_NOTE.search(f.text):
            last = max((a.line for a in self.acts if a.state == "done" and a.side == "me" and a.active and a.stem in _STEP and a.stem not in _HARMLESS and a.line <= max(f.lines) + 6), default=0)
            if not any(side == "caller" and _confirms(t) for side, t in lines[max(0, min(f.lines) - 2): max(f.lines) + 4]) or last and not any(side == "caller" and _confirms(t) for side, t in lines[last:]):
                return f, "nobody confirmed it"
        if f.kind in ("found", "result"):
            if (m := re.search(r"\bafter (?:the |a |it )?(\w+)", f.text, re.I)) and _stem(m[1].lower()) in _STEP and not any(a.stem in _same_step(_stem(m[1].lower())) and a.state in ("done", "says", "plan") for a in near):
                return f, "after something that was not done"
            if re.search(r"\b(success\w*|allowed|passed)\b", f.text, re.I) and not _BAD_NOTE.search(f.text) and re.search(r"\b(blocked|failed|denied|rejected)\b", self._closest(f), re.I):
                return f, "the opposite was said"
        if f.kind in ("found", "problem", "result", "cause") and self._in_a_condition(f):
            return f, "only in case"
        for m in _OTHERS.finditer(around.replace("\u2019", "'")) if f.kind in ("problem", "found") else ():
            if len(m[3]) > 2 and re.search(rf"\b(not|n't|cannot|can't|couldn't|unable to)\b.{{0,12}}\b{re.escape(m[3])}", f.text, re.I) and not re.search(rf"\b(people|others|nobody|no one|they|participants|{m[1]})\b", f.text, re.I):
                return f, "it is the others who cannot"
        if f.kind == "problem" and lines[f.lines[0] - 1][0] == "caller" and _confirms(lines[f.lines[0] - 1][1]):
            return f, "over by then"
        if f.kind in ("found", "problem") and re.search(r"\b(not|n't|no|cannot|can't)\b", f.text, re.I) and re.search(r"\b(we|i) (don't|do not|can't|cannot)\b", self._closest(f).replace("\u2019", "'"), re.I) \
                and self._speaker(f) == "me" and not re.search(r"\b(we|it|technician|support)\b", f.text):
            return f, "said of somebody else"
        if re.search(r"\b(looked|looks|look) like|\bpretend", self._closest(f), re.I) and re.search(r"\bfrom\b", f.text) and not re.search(r"\b(look|appear|pretend|fake|phish|supposed|suspicious)", f.text, re.I):
            return f, "it only looked like that"
        if f.kind == "found" and _HEDGE.search(said) and not _HEDGE.search(f.text) and re.search(r"\b(caus|because|due|driver|broken|faulty)", f.text, re.I):
            return f, "only a guess"
        first = _first(f.text)
        if f.kind == "open" and _stem(first) in _LOOK and any(a.side == "me" and a.stem == _stem(first) and a.state in ("says", "done") for a in near):
            return f, "was done at once"
        if f.kind == "open" and first in _STEP_VERBS:
            done = [a for a in near if a.side == "me" and a.active and a.state == "done" and a.stem == _stem(first)]
            if any(self._about(a, {_stem(w) for w in _words(f.text) if len(w) > 2 and not w.isdigit()} - _FREE - _VERBS) for a in done):
                f = f._replace(kind="did", text=_STEP[_stem(first)].capitalize() + f.text[len(first):])
        if f.kind == "open" and re.search(r"\bif\b", self._closest(f), re.I) and not re.search(r"\b(if|when|in case|unless)\b", f.text, re.I):
            return f, "only in case"
        if f.kind == "open" and not any(_FUTURE.search(lines[n - 1][1].replace("\u2019", "'")) for n in f.lines):
            return f, "nobody said it is still to come"
        if f.kind == "open" and _passives(f.text):
            f = f._replace(kind="found")
        if f.kind == "open" and _CALL_BACK.search(f.text):
            f = f._replace(kind="advice")
        if f.kind == "advice":  # "Ask the network team": who said he would?
            own = [a for a in self.acts if a.side == "me" and a.stem == _stem(_first(f.text)) and abs(a.line - f.lines[0]) <= 4 and a.state != "done"]
            if own and all(_PROMISE.search(_sentences(lines[a.line - 1][1].replace("\u2019", "'"))[a.sentence]) for a in own):
                f = f._replace(kind="open", lines=(own[0].line,))
        if f.kind == "advice" and re.search(r"\b(i|we) (could|can|might)\b", self._sentence(f), re.I) and not re.search(r"\byou (could|can|should|might)\b", self._sentence(f), re.I):
            return f, "only offered"
        if f.kind == "advice" and _CALL_BACK.search(f.text + " if") and any(re.search(r"\b(i|we|they)('ll| will) (call|be in touch|get back|ring|phone)", lines[n - 1][1].replace("\u2019", "'"), re.I) for n in _near(lines, f.lines, 1)):
            return f, "it is the technician who calls"
        if f.kind == "advice":
            if not any(lines[n - 1][0] == "me" for n in _near(lines, f.lines, 1)):
                return f, "not from the technician"
            sentence = self._sentence(f)
            if re.search(r"\b(if|when|in case)\b", f.text, re.I) and not any(re.search(r"\b(if|when|in case|unless|once|whenever)\b", x, re.I) and not x.endswith("?") for x in _sentences(sentence)):
                return f, "no such condition"
            told = [a for a in self.acts if a.side == "me" and a.state == "told" and a.stem == _stem(_first(f.text)) and abs(a.line - f.lines[0]) <= 1]
            if told and all(self._obeyed(a) for a in told) and not _LATER.search(self._sentence(f)):
                return f, "was done at once"
            asked = any(re.search(r"\b(until then|what (do|should|can) (we|i)|should (we|i))\b", lines[n - 1][1], re.I) for n in _near(lines, f.lines, 1) if lines[n - 1][0] == "caller")
            if not asked and not _OPTION.search(sentence):
                return f, "was done at once"
            if re.search(r"\b(i'll|i will|we'll|i'm going to|i'm gonna)\b", _sentences(sentence)[-1].replace("\u2019", "'"), re.I) and not _CALL_BACK.search(f.text):
                f = f._replace(kind="open")
        return f, ""

    def _in_a_condition(self, f: Fact) -> bool:
        """Told as a fact, but said only behind an "if"."""
        if re.search(r"\b(if|when|whenever|once|in case|unless)\b", f.text, re.I):
            return False
        words = {_stem(w) for w in _words(f.text)} - _FREE
        said = self._closest(f)
        m = re.search(r"\b(if|in case|unless|whenever|once|when)\b(?! i\b)([^,.?!]*)", said, re.I)
        if not m or m[1].lower() == "when" and self._speaker(f) == "caller":
            return False
        inside, outside = (words & {_stem(w) for w in _words(t)} for t in (m[2], said[: m.start()] + said[m.end():]))
        return len(inside) >= max(1, len(outside - inside))

    def _closest(self, f: Fact) -> str:
        """The sentence that shares most with the note, whoever said it."""
        words = set(map(_stem, _words(f.text)))
        parts = [p for n in _near(self.lines, f.lines, 1) for p in _sentences(self.lines[n - 1][1])]
        return max(parts, key=lambda p: len(words & set(map(_stem, _words(p)))), default="")

    def _sentence(self, f: Fact) -> str:
        """The technician's sentence (and the one before) that is closest to the note."""
        words, best, found = set(map(_stem, _words(f.text))), -1, ""
        for n in _near(self.lines, f.lines, 1):
            if self.lines[n - 1][0] == "me":
                parts = _sentences(self.lines[n - 1][1])
                for i, part in enumerate(parts):
                    same = len(words & set(map(_stem, _words(part))))
                    if same > best:
                        best, found = same, " ".join(parts[max(0, i - 1): i + 1])
        return found

    def worth_a_look(self, f: Fact, kind: str) -> Fact | None:
        """A note that was not proved, for the list the technician has to check: its names and numbers and most of its
        words are there, and nothing says that the step was only advised, asked for or planned."""
        near = _Evidence([self.lines[n - 1][1] for n in _near(self.lines, f.lines, 3)])
        for token in _CODE.findall(f.text):
            if re.search(r"\d", token) and not near.has_number(token.rstrip(".:-")):
                return None
        words = [w for w in re.findall(r"[A-Za-z']+", _CODE.sub(" ", f.text)) if len(w) > 2 and _stem(w.lower()) not in _FREE and w.lower() not in _DIGIT]
        if any(w[0].isupper() and not self.all.has_word(w.lower()) for w in words[1:]) or len(words) < 2:
            return None
        there = sum(near.has_word(w.lower()) for w in words)
        if there < 0.6 * len(words) or _BAD_NOTE.search(f.text) and not any(_NO.search(self.lines[n - 1][1]) for n in _near(self.lines, f.lines, 1)):
            return None
        for step in _steps(f.text) + _passives(f.text) if f.kind in ("did", "caller did", "result", "found", "cause") else ():
            acts = [a for a in self.acts if a.stem in _same_step(step) and a.line in _near(self.lines, f.lines, 6)]
            side = "caller" if f.kind == "caller did" or re.match(r"(the )?caller\b", f.text, re.I) else "me"
            nouns = {_stem(w.lower()) for w in words} - _VERBS - set(_steps(f.text))
            if f.kind in ("did", "caller did") and step in _steps(f.text):
                acts = [a for a in acts if self._about(a, nouns, _object(f.text, step)) and self._same_way(a, f.text)]
            if not any(a.state == "done" and (a.side == side or f.kind not in ("did", "caller did")) or a.side == side and a.state == "says" and (side == "caller" or self._followed(a)) for a in acts):
                return None
        if self._in_a_condition(f) or f.kind == "result" and _WORKS.search(f.text) and not any(side == "caller" and _confirms(t) for side, t in self.lines):
            return None
        line = max(_near(self.lines, f.lines, 2), key=lambda n: sum(_stem(w.lower()) in self.each[n - 1].stems for w in words))
        part = max(_sentences(self.lines[line - 1][1]), key=lambda p: len({_stem(w.lower()) for w in words} & {_stem(w) for w in _words(p)}))
        return f._replace(kind=kind if kind in KINDS else f.kind, sure=False, proof=(line, _short(part)))

    def weigh(self, f: Fact) -> Fact:
        """How sure a note is, and the words of the call it rests on. Sure means: a step told as done in so many
        words, or a statement whose words stand together in one place, with its "not" where the call has it."""
        if f.kind in ("did", "caller did") and self.seen:
            a = min((a for a, _ in self.seen), key=lambda a: a.line)
            text = _sentences(self.lines[a.line - 1][1])[a.sentence]
            shown = (a.line, text)
            if a.state == "told":  # not the request but the answer to it
                reply = next((n for n in range(a.line + 1, min(len(self.lines), a.line + 3) + 1) if self.lines[n - 1][0] == "caller"), a.line)
                shown = (reply, self.lines[reply - 1][1] if reply != a.line else text)
            things = {_stem(w) for w in _words(f.text) if len(w) > 2 and not w.isdigit()} - _FREE - _VERBS
            told = _Evidence([_sentences(self.lines[a.line - 1][1])[a.sentence] for a, _ in self.seen])
            missing = {w for w in things if not (w in told.stems or w in told.condensed or any(w in g and g & told.stems for g in _NOUNS))}
            pair = {n for a, _ in self.seen for n in _PAIRS.get(a.stem, ())}
            missing = {w for w in missing if not (w in pair and any(w in self.each[n - 1].stems for n in range(max(1, a.line - 4), a.line + 1)))}
            near = len(things) - len(missing)
            if missing and not {"connect", "bring", "ask"} & {a.stem for a, _ in self.seen}:  # everything it names was named just before
                start = max(1, a.line - 2)
                just = _Evidence([t for _, t in self.lines[start - 1: a.line]])
                near = len(things) if all(w in just.stems or w in just.condensed or any(w in g and g & just.stems for g in _NOUNS) for w in missing) else near
            return f._replace(sure=all(ok for _, ok in self.seen) and near >= 0.8 * len(things), proof=(shown[0], _short(shown[1])))
        words = {_stem(w) for w in _words(f.text) if len(w) > 2 or w.isdigit()} - _FREE
        best, line, part = -1.0, f.lines[0], ""
        for n in sorted({*_near(self.lines, f.lines, 2), *(p[0] for p in self.places(f._replace(lines=()))), *(n for n, (side, t) in enumerate(self.lines, 1) if f.kind == "result" and side == "caller" and _confirms(t))}):
            parts = _sentences(self.lines[n - 1][1])
            for i, p in enumerate(parts):
                e = _Evidence([p])
                score = sum((3 if any(c.isdigit() for c in w) else 1) for w in words if w in e.stems or w in e.condensed or w in e.numbers) - 0.01 * abs(n - f.lines[0])
                score += 2 * sum(t.lower().rstrip(".:-") in e.condensed for t in _CODE.findall(f.text) if re.search(r"\d", t))
                score += 0.1 * len({_stem(w) for w in _words(f.text)} & e.stems) + (0.5 if self.lines[n - 1][0] == {"problem": "caller", "advice": "me", "open": "me"}.get(f.kind) else 0)
                if f.kind == "result" and self.lines[n - 1][0] == "caller" and _confirms(p):
                    score += 1 if words & e.stems else 0
                if score > best:
                    best, line, part, at = score, n, p, i
        parts = _sentences(self.lines[line - 1][1])
        before = " ".join(t for _, t in self.lines[max(0, line - 3): line - 1])
        lead = parts[at - 1] if at else (_sentences(self.lines[line - 2][1]) or [""])[-1] if line > 1 else ""
        close = _Evidence([lead, part])  # the sentence and the one before it
        missing = {w for w in words if not (w in close.stems or w in close.condensed or w in close.numbers or _same_step(w) & close.stems or any(w in g and g & close.stems for g in _NOUNS))}
        held = len(words) - len(missing)
        if missing and f.kind in ("problem", "found", "result"):
            just = _Evidence([t for _, t in self.lines[max(0, line - 2): line + 1]])
            held = len(words) if all(w in just.stems or w in just.condensed or w in just.numbers for w in words) else held
        no = r"\b(not|no|nobody|nothing|never|none|without|cannot|missing|only|off|black|fail\w*|unable|stopped|empty|lost)\b|n't\b"
        clause = (before + " " + " ".join(parts[max(0, at - 1): at + 2])).replace("\u2019", "'")
        negated = re.search(no, f.text.replace("\u2019", "'"), re.I)
        sure = held >= 0.75 * max(1, len(words)) and (not negated or self._negated(words, [before, " ".join(parts[: at + 2])], no)) and not (f.kind != "advice" and _HEDGE.search(part) and not _HEDGE.search(f.text))
        if f.kind == "cause" or re.search(r"\bcaused?\b|\bdue to\b|\bbecause\b", f.text, re.I):
            sure = sure and bool(_CAUSAL.search(clause))
        if f.kind == "result" and _WORKS.search(f.text) and not _BAD_NOTE.search(f.text):
            heard = [(n, x) for n in range(max(1, line - 2), min(len(self.lines), max(f.lines) + 4) + 1) if self.lines[n - 1][0] == "caller" for x in _sentences(self.lines[n - 1][1]) if _confirms(x)]
            sure = sure and bool(heard)
            step = min((a.line for a in self.acts if _counts(self, a)), default=0)  # it can only work after something was done
            later = [(n, x) for n, (side, t) in enumerate(self.lines, 1) if side == "caller" and n > step > 0 for x in _sentences(t) if _confirms(x)]
            line, part = (later or heard or [(line, part)])[0 if later else -1]
        elif f.kind == "result":
            sure = sure and not part.endswith("?")
        if f.kind == "result" and re.search(r"\b(will|should|would|could be|needs? to|going to)\b", f.text, re.I):
            sure = False
        if f.kind == "advice" and _stem(_first(f.text)) in _VERBS:
            sure = sure and any(a.side == "me" and a.stem in _same_step(_stem(_first(f.text))) and a.state != "done" and abs(a.line - line) <= 1 for a in self.acts)
            thing = _object(f.text, _stem(_first(f.text)))
            sure = sure and (not thing or thing in _Evidence([part]).stems or thing in _Glued([part]))
        if f.kind == "open":
            plans = [a for a in self.acts if a.side == "me" and a.stem == _stem(_first(f.text)) and a.state in ("plan", "says", "maybe") and abs(a.line - f.lines[0]) <= 3]
            if plans and _PROMISE.search(_sentences(self.lines[plans[0].line - 1][1].replace("\u2019", "'"))[plans[0].sentence]):
                own = _Evidence([_sentences(self.lines[plans[0].line - 1][1])[plans[0].sentence]])
                sure = sum(w in own.stems or w in own.condensed or w in own.numbers for w in words) >= 0.8 * len(words)
                line, part = plans[0].line, _sentences(self.lines[plans[0].line - 1][1])[plans[0].sentence]
            elif not any(a.side == "me" and a.state == "told" and a.stem == _stem(_first(f.text)) and abs(a.line - f.lines[0]) <= 3 for a in self.acts):
                sure = sure and bool(re.search(r"\b(will|\w+'ll|needs?|has to|have to|waiting|approval|expected|ordered|until|tomorrow|ticket)\b", part.replace("\u2019", "'"), re.I))
        return f._replace(sure=sure, proof=(line, _short(part)))

    def _negated(self, words: set[str], texts: list[str], no: str) -> bool:
        """The "not" of the note is said of the same thing: in a clause with one of its words, or right beside it."""
        clauses = [c for t in texts for c in re.split(r"[,;.?!]\s+| and | but | so ", t.replace("\u2019", "'")) if c.strip()]
        shared = [len(words & {_stem(w) for w in _words(c)}) for c in clauses]
        bad = [i for i, c in enumerate(clauses) if re.search(no, c, re.I)]
        best = max(range(len(clauses)), key=lambda i: shared[i], default=0)
        return any(shared[i] or i == best or abs(i - best) <= 1 and re.search(r"\b(it|they|that|nothing|nobody|none|them)\b", clauses[i], re.I) for i in bad)

    def _speaker(self, f: Fact) -> str:
        """Who said what the note says: the side whose line shares most with it."""
        words = {w for w in map(_stem, _words(f.text)) if w not in _FREE}
        best = {"me": 0, "caller": 0}
        for n in _near(self.lines, f.lines, 2):
            side = self.lines[n - 1][0]
            best[side] = max(best[side], sum(w in self.each[n - 1].stems for w in words))
        return "me" if best["me"] > best["caller"] + (1 if f.lines[0] <= 12 else -1) or not best["caller"] else "caller"

    def _doer(self, f: Fact) -> tuple[Fact, str]:
        text = re.sub(r"^(the )?caller |^caller ", "", f.text, flags=re.I)
        by_caller = text != f.text or f.kind == "caller did"
        steps = _steps(f.text)
        first = re.match(r"[A-Za-z']+", text)
        leads = bool(first and _stem(first[0].lower()) in _VERBS and _steps(first[0]))
        if f.kind in ("problem", "open", "advice") and not leads or not steps or f.kind in ("found", "result") and not leads and not by_caller:
            return f, "" if f.kind not in ("did", "caller did") else "no known step"
        near = _near(self.lines, f.lines, 4)
        acts = [a for a in self.acts if a.line in near]
        nouns = {_stem(w) for w in _words(f.text) if not w.isdigit() and len(w) > 2} - _FREE - _VERBS - set(steps)
        verdicts = []
        for step in steps:
            if step in _HARMLESS and not by_caller:
                same = [a for a in acts if a.stem in _same_step(step) & _HARMLESS and a.state != "maybe"]
                verdicts.append("" if same and not any(a.side == "me" and a.state != "told" for a in same) else "me" if any(self.lines[n - 1][0] == "me" for n in f.lines) else "")
                continue
            at = [m.start() for m in re.finditer(r"[A-Za-z']+", f.text) if _stem(m[0].lower()) in steps]
            part = f.text[at[len(verdicts)]: at[len(verdicts) + 1] if len(verdicts) + 1 < len(at) else None] if len(at) == len(steps) else f.text
            verdicts.append(self._who(step, acts, by_caller, nouns, _object(part, step), part))
        if "" in verdicts:
            return f, f"step not proved: {steps[verdicts.index('')]}"
        who = set(verdicts)
        if len(who) > 1:
            return f, "two people in one note"
        kind = {"me": "did", "caller": "caller did"}[who.pop()]
        if f.kind == "problem" and kind == "caller did":
            return f, ""
        if f.kind in ("open", "advice"):  # already done during the call
            return f._replace(kind=kind, text=text[:1].upper() + text[1:]), ""
        return f._replace(kind=kind if f.kind != "result" or kind == "did" else "caller did", text=text[:1].upper() + text[1:]), ""

    def _about(self, a: _Act, nouns: set[str], head: str = "") -> bool:
        """The things a note names are named around the step itself, and its object not only afterwards."""
        if head and not any(head in e.stems or head in e.condensed or _same(head) & e.stems for e in self.each[max(0, a.line - 7): a.line]):
            return False
        if not nouns:
            return True
        enough = 0.5 if head and head in self.each[a.line - 1].stems else 0.6
        for reach in (0, 1, 2):
            here = [self.each[n - 1] for n in _near(self.lines, (a.line,), reach)]
            if sum(any(w in e.stems or w in e.condensed or _same(w) & e.stems for e in here) for w in nouns) >= enough * len(nouns):
                return True
        return False

    def _same_way(self, a: _Act, text: str) -> bool:
        """Off is not on and the first one is not all: "turned all add-ins on" needs a step that turned them all on."""
        own = _sentences(self.lines[a.line - 1][1].lower().replace("\u2019", "'"))[a.sentence]
        if re.search(r"\b(all|every|both)\b", text, re.I) and not re.search(r"\b(all|every\w*|both|each)\b", re.split(r"[,;]| and then | but | so ", own[a.at:])[0]) and not re.search(r"\w+s\b", own[a.at:][len(a.stem) + 3:]):
            return False
        if a.stem not in ("turn", "switch"):
            return True
        said = _sentences(self.lines[a.line - 1][1].lower().replace("\u2019", "'"))[a.sentence][a.at:]
        said = re.split(r"[,;]| and then | but | so ", said)[0]
        want = {w for w in ("on", "off") if re.search(rf"\bturn\w*\b[^.]*\b{w}\b", text, re.I)}
        have = {w for w in ("on", "off") if re.search(rf"\b{w}\b", said)}
        return not want or not have or want == have

    def _who(self, step: str, acts: list[_Act], caller_first: bool, nouns: set[str], head: str = "", text: str = "") -> str:
        """"me" or "caller" when somebody near really did this step, otherwise ""."""
        found = {}
        for exact in (True, False):
            group = {step} if exact else _same_step(step)
            for a in acts:
                if a.stem not in group or a.state != "maybe" and not (self._about(a, nouns, head) and self._same_way(a, text)):
                    continue
                took = len(found)
                if a.state == "done":
                    if not a.other or a.side == "me" and any(b.side == "me" and b.active and b.state != "maybe" and b.stem in group and abs(b.line - a.line) <= 4 and self._about(b, nouns, head) for b in self.acts):
                        found.setdefault(a.side, exact)
                elif a.side == "me" and a.state in ("says", "plan") and (a.state == "says" and a.stem in _LOOK or self._followed(a)):
                    found.setdefault("me", exact)
                elif a.side == "me" and a.state == "told" and self._obeyed(a):
                    found.setdefault("caller", exact)
                elif a.side == "caller" and a.state == "says" and _MARK.search(" ".join(_sentences(self.lines[a.line - 1][1])[a.sentence + 1:])):
                    found.setdefault("caller", exact)
                if len(found) > took:
                    self.seen.append((a, exact and not self._runs_on(a) and (a.state in ("done", "told") or a.side == "caller" or self._done_later(a))))
            if found or exact and any(a.stem == step for a in acts):  # this very step was named here, but not done
                break
        if len(found) == 2:
            return "caller" if caller_first else "me" if not any(a.stem in _same_step(step) and a.state == "told" for a in acts) else ""
        return next(iter(found), "")

    def _runs_on(self, a: _Act) -> bool:
        """Begun, but not finished: "I'm converting it. That'll run for a while." """
        return bool(re.search(r"\b(that|it|this|which)('ll| will| can| might| is going to) (run|take|be a while|need)\b|\bin the background\b|\bon its own\b",
                              " ".join(_sentences(self.lines[a.line - 1][1].replace("\u2019", "'"))[a.sentence:]), re.I))

    def _done_later(self, a: _Act) -> bool:
        """An announced step is told as done in the same line or soon after."""
        rest = " ".join(_sentences(self.lines[a.line - 1][1])[a.sentence + 1:]) + " " + " ".join(t for side, t in self.lines[a.line: a.line + 3] if side == "me")
        return bool(_SURE.search(rest)) or bool(_TEST_IT.search(" ".join(_sentences(self.lines[a.line - 1][1])[a.sentence + 1:]) + " " + next((t for side, t in self.lines[a.line: a.line + 3] if side == "me"), ""))) or any(b.side == "me" and b.state == "done" and b.stem == a.stem and a.line <= b.line <= a.line + 6 and b != a for b in self.acts)

    def _followed(self, a: _Act) -> bool:
        """An announced step was carried out: something later in the line or in the next lines says so."""
        own = _sentences(self.lines[a.line - 1][1])
        rest = " ".join(own[a.sentence + 1:])
        if any(b.side == "me" and b.state == "done" and b.active and b.stem == a.stem and a.line <= b.line <= a.line + 6 and b != a for b in self.acts):
            return True
        reply = next((t for side, t in self.lines[a.line: a.line + 3] if side == "me"), "").replace("\u2019", "'")
        if a.state == "plan" and re.match(r"\W*(okay|ok|alright|so)?\W*(done|(that's|it's|that is|it is) (in|done|set|on|sent))\b", reply, re.I):
            return True
        if a.state == "plan":
            return bool(re.search(r"\b(now|done|you're (on|in|all set))\b", " ".join(own[a.sentence:]).replace("\u2019", "'"), re.I))
        following = [t for side, t in self.lines[a.line: a.line + 4] if side == "me"][:1]
        answer = self.lines[a.line][1] if a.line < len(self.lines) else ""
        if re.search(r"\bcan i do (it|that)\b|\blater\b|\bnot now\b", answer, re.I):
            return False
        return bool(_MARK.search(rest) or following and (_MARK.search(following[0]) or _SURE.search(following[0])))

    def _obeyed(self, a: _Act) -> bool:
        """The caller did what he was asked to: he says so in his next answer."""
        answer = next((t for side, t in self.lines[a.line: a.line + 2] if side == "caller"), "")
        head = " ".join(answer.split()[:14])
        return bool(_ASSENT.search(answer)) and not re.search(r"\bcan i do (it|that)\b|\blater\b|\bi'll\b|\bwill do\b", answer, re.I) and bool(head)


# ---------------------------------------------------------------- the model's answer
class Answer(NamedTuple):
    support: bool
    caller: str
    facts: list[Fact]
    solved: str  # yes, partly, no
    whole: bool = True  # the model came to its last line


_ROW = re.compile(r"^\W*(caller did|problem|found|cause|did|result|advice|open)\s*(?::|(?=\d))\s*(?:((?:\d+[\s,;-]*)+):\s*)?(.+)$", re.I)


def _halves(text: str) -> list[str]:
    """Two statements in one line are checked one by one."""
    m = re.search(r",? and (?=(the|a|an|his|her|their|there) )", text)
    if m and all(len(t.split()) > 3 and _SENTENCE.search(t) for t in (text[: m.start()], text[m.end():])):
        return [text[: m.start()], text[m.end():]]
    return [text]


def parse(answer: str) -> Answer:
    support, caller, solved, facts = True, "", "no", []
    for row in answer.splitlines():
        if m := re.match(r"\W*(call|caller|solved)\s*:\s*(.*)", row, re.I):
            key, value = m[1].lower(), m[2].strip()
            if key == "call":
                support = not re.match(r"(private|personal|sales)", value, re.I)
            elif key == "caller":
                caller = value.strip(". ")
            else:
                solved = next((v for v in ("partly", "yes", "no") if v in value.lower()), "no")
        elif m := _ROW.match(row):
            numbers = [int(n) for n in re.findall(r"\d+", m[2] or "")][:6]
            text = _tidy(m[3])
            if told := re.match(r"(?:advised|suggested|recommended|instructed|asked|told|guided|reminded)\s+(?:the caller\s+)?(?:to\s+)(?=\w{3})", text, re.I) if m[1].lower() == "did" else None:
                facts.append(Fact("advice", tuple(numbers), _tidy(text[told.end():])))  # "Advised to save the file"
                continue
            if _words(text) and not re.fullmatch(r"(none|nothing|n/?a|no|unknown|not (mentioned|said|given|stated))\b.{0,25}", text, re.I):
                facts += [Fact(m[1].lower(), tuple(numbers), _tidy(part)) for whole in _sentences(text) for part in _halves(whole)]
    return Answer(support, caller, facts, solved, bool(re.search(r"^\W*call\s*:", answer, re.I | re.M)))


_CAUSAL = re.compile(r"\b(because|that's why|that's the (one|reason|problem|thing)|that'd be it|that was it|so (it|that|he|she) (was|is|wasn't|isn't)|turns out|tells us|the problem (is|was)|caus\w+|brings?|unplugged it|no wonder|"
                     r"blocking|broken|expired|wasn't plugged|isn't plugged)\b", re.I)
_OTHERS = re.compile(r"\b(people|they|nobody|no one|everybody|everyone|others|customers|clients|somebody|he|she)\b[^.?!]{0,15}?\b(can't|cannot|can|couldn't|don't|doesn't)\s+(\w+)", re.I)
_FUTURE = re.compile(r"\b(\w+'ll|will|going to|gonna|need|needs|have to|has to|should|must|tomorrow|tonight|today|later|until|till|as soon as|wait\w*|expect\w*|order\w*|open|pending|request\w*|approv\w*|"
                     r"monday|tuesday|wednesday|thursday|friday|january|minutes|ticket|if|normally|usually|try|please|could you|can you)\b", re.I)
_COMPARE = re.compile(r"\b(less than|more than|fewer than|under|at least|at most|almost|nearly|twice|half|every|all|none|only|always|never)\b", re.I)
_FINAL = ("asked, not found", "it is the others who cannot", "only in case", "over by then", "said of somebody else", "it only looked like that", "the opposite was said", "a step, not a problem", "only a guess", "nothing in it", "two people in one note")


# Reasons that only say "not proved", not "wrong".
_SOFT = re.compile(r"word |number .* belongs|was done at once|nobody confirmed it|a reason nobody gave|not a finding|step not proved|no known step|nobody said it is still to come|not from")


def check(lines: list[Line], facts: list[Fact]) -> tuple[list[Fact], list[tuple[Fact, str]]]:
    """The facts the transcript proves, and the others with the reason."""
    checker, kept, dropped = Checker(lines), [], []
    for f in facts:
        why = "not in the call"
        g = f
        maybe: Fact | None = None
        for place in checker.places(f):
            g, reason = checker.why_not(f._replace(lines=place, kind="found" if f.kind == "cause" else f.kind))
            if f.kind == "cause" and g.kind == "found" and _CAUSAL.search(lines[place[0] - 1][1].replace("\u2019", "'")):
                g = g._replace(kind="cause")
            if not reason:
                why = ""
                g = checker.weigh(g)
                g = g._replace(sure=g.sure and not checker.loose)
                break
            why = reason
            if reason in _FINAL:
                maybe = None
                break
            if maybe is None and _SOFT.match(reason):
                maybe = checker.worth_a_look(f._replace(lines=place), g.kind)
        words = set(map(_stem, _words(g.text)))
        if not why and any(len(words & (o := set(map(_stem, _words(k.text))))) >= 0.8 * min(len(words), len(o)) for k in kept):
            why = "said twice"
        if why and why != "said twice" and maybe and not any(len(words & {_stem(w) for w in _words(k.text)}) >= 0.6 * len(words) for k in kept):
            kept.append(maybe)
        elif why:
            dropped.append((f, why))
        else:
            kept.append(g)
    return kept, dropped


# ---------------------------------------------------------------- steps found without a model
_STEP_VERBS = """activate add adjust apply approve assign attach back block cancel change check clean clear close configure copy create deactivate delete deploy disable disconnect download
    empty enable escalate expand extend flush format grant import install limit link lock map mark migrate move mute open order patch pin ping put quarantine rebuild reboot reconnect
    recover recreate refresh reload register reimage reinstall release remap remove rename repair replace report request reset restart restore resume revert revoke run scan schedule
    send set share sign start stop submit swap switch sync test convert renew reserve transfer turn uninstall unlock unmute unpair update upgrade upload verify wipe""".split()
_PAST = dict(send="sent", run="ran", put="put", set="set", reset="reset", rebuild="rebuilt", stop="stopped", swap="swapped", map="mapped", wipe="wiped", unpin="unpinned", pin="pinned", copy="copied",
             verify="verified", scan="scanned", submit="submitted", transfer="transferred", format="formatted")
_STEP = {_stem(v): _PAST.get(v, v + "d" if v.endswith("e") else v[:-1] + "ied" if v.endswith("ply") else v + "ed") for v in _STEP_VERBS}
_BREAK = re.compile(r"\s+(?:so|because|but|while|in case|just|to see|just to|if|and then|since|like|that's|is that|or something|okay)\b|[,;]\s*(?=(?:and |so |but |that's|it's|i |i'm|i'll|which|okay|because|just|is |if |you |we |there|then|one |let )|\w+ing\b)|\s+and\s+(?=(?:i|i'm|i'll|we|we'll|let|you|that|it|it's|then|now|see|there's)\b|\w+ing\b)|[.!?]", re.I)
_VAGUE = {"it", "that", "this", "them", "these", "those", "one", "ones", "thing", "things", "stuff", "something", "everything", "you", "me", "us", "some", "any", "more", "all", "now", "again", "back", "off", "on", "in", "out", "up",
          "down", "the", "a", "an", "to", "for", "of", "and", "with", "from", "too", "first", "new", "old", "there", "here", "also", "over", "real", "quick", "get", "two", "three", "both", "your", "my", "other", "same", "his", "her",
          "as", "well", "then", "by", "at", "each", "way", "bit", "little", "right", "left", "minute", "second", "go", "going", "ahead", "own", "next", "normal", "see", "try", "we", "i", "they"}


_HOW = {"clean", "twice", "once", "fresh", "properly", "manually", "quickly", "fine", "ok", "okay", "ready", "open", "closed", "again", "over", "early", "late", "already", "soon", "in", "working", "up", "successfully", "correctly", "remotely"}


def _has_object(text: str) -> bool:
    """"Started twice" says nothing about what was started."""
    return any(w not in _HOW and w not in _VAGUE | {"on", "off"} and len(w) > 1 for w in re.findall(r"[a-z0-9'-]+", text.lower())[1:]) or '"' in text


def rule_said(lines: list[Line], kept: list[Fact]) -> list[Fact]:
    """"I unlocked it": the surest steps of all. The thing is put in when only one can be meant, otherwise his words are quoted."""
    checker, out = Checker(lines), []
    for a in checker.acts:
        if a.side != "me" or not a.active or a.state != "done" or a.stem not in _STEP:
            continue
        sentence = _sentences(lines[a.line - 1][1].replace("\u2019", "'"))[a.sentence]
        m = re.search(r"\b(?:I|we|I've|we've)(?: have)?(?: just| already| also)* (\w+) (it|that|them|those)\b(?! (one|was|is|it|you|we|I)\b)", sentence, re.I)
        if not m or m.start(1) != a.at or m[1].lower().endswith("ing") or _HEDGE.search(sentence) or re.search(r"\b(said|says|saying|think|thinks|thought|told|claims?|believes?|sworn|wish|whether|hope|pretend)\b", sentence[: m.start()], re.I) or re.search(r"\b(if|when|before|yesterday|last \w+|weekend|ago|back then|(on )?(monday|tuesday|wednesday|thursday|friday)|tried)\b", sentence, re.I):
            continue
        if any(f.sure and f.kind in ("did", "result") and _stem(_first(f.text)) in _same_step(a.stem) and abs(f.lines[0] - a.line) <= 4 for f in kept + out):
            continue
        before = " ".join(t for _, t in lines[max(0, a.line - 9): a.line - 1]) + " " + " ".join(_sentences(lines[a.line - 1][1])[: a.sentence])
        things = {n for n in _PAIRS.get(a.stem, ()) if n in {_stem(w) for w in _words(before)}} if m[2].lower() in ("it", "that") else set()
        if len(things) == 1:
            thing = next(w for w in re.findall(r"[a-z]+", before.lower()) if _stem(w) in things)
            text = f"{_STEP[a.stem].capitalize()} the {thing}."
        else:
            text = f'As said on the call: "{sentence[m.start():].rstrip(".!")}."'
        out.append(Fact("did", (a.line,), text, True, (a.line, _short(sentence))))
    return out


_DAY = r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow)"
_CLOCK = r"((?:\d{1,2}(?::\d\d)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon)(?: thirty| fifteen)?(?: o'clock)?(?: ?[ap]\.?m\b)?)"


def rule_meeting(lines: list[Line]) -> list[Fact]:
    """A day both agreed on, as in: Wednesday then. I will send you an invite for ten."""
    found = None
    for n, (side, text) in enumerate(lines, 1):
        t = text.replace("\u2019", "'")
        m = re.search(rf"\b(?:see you (?:on )?{_DAY}\b|(?:(?<=[.!?,] )|^)(?:okay,? |ok,? |alright,? |so,? )?{_DAY} then(?=\s*[.,!]|$)|let's (?:say|do|make it) {_DAY}\b|{_DAY} it is\b)", t, re.I) if side == "me" else None
        if not m or t.rstrip().endswith("?") or m[1] and not re.search(rf"\b{m[1]}\b", " ".join(x for _, x in lines[max(0, n - 12): n - 1]), re.I):
            continue  # "See you tomorrow" alone may only be a goodbye
        day = next(g for g in m.groups() if g)
        near = " ".join(x for s_, x in lines[max(0, n - 3): n + 2] if s_ == "me").replace("\u2019", "'")
        clock = re.search(rf"\b(?:invite|appointment|come (?:by|over)|see you|meet|then)\b[^.?!]*?\b(?:for|at)\s+{_CLOCK}\b", near, re.I)
        if found and found[0].lower() == day.lower():
            continue
        found = (day, clock[1] if clock else "", n, next(x for x in _sentences(text) if day.lower() in x.lower()))
    if not found:
        return []
    day, clock, n, said = found
    return [Fact("open", (n,), f"Appointment with the caller {'' if day.lower() == 'tomorrow' else 'on '}{day if day.lower() == 'tomorrow' else day.capitalize()}{' at ' + clock if clock else ''}.", True, (n, _short(said)))]


_TO_DO = re.compile(r"\b(needs? to|needed to|should|must|has to|had to|have to|ought to)\b", re.I)
_YOU_DO = re.compile(r"\b(you|you'd|you'll) (would |will )?(have|need|want) to\b|\byou should\b|^\W*(okay |so |then |now |and |just |please )*(keep|leave|use|don't|try|ask|call|tell|make sure|bring)\b", re.I)


def _said_as(lines: list[Line], f: Fact) -> Fact:
    """Something to do is no finding, and "You'd have to ask Linda" is nobody's next step: both are advice, in his own words."""
    if f.kind not in ("found", "open") or f.kind == "found" and not _TO_DO.search(f.text) or f.text.startswith(("Caller to", "Appointment")) or not f.proof[0]:
        return f
    side, text = lines[f.proof[0] - 1]
    words = {_stem(w) for w in _words(f.text)} - _FREE
    for sentence in sorted(_sentences(text.replace("\u2019", "'")), key=lambda x: -len(words & {_stem(w) for w in _words(x)}))[:1]:
        if side == "me" and _YOU_DO.search(sentence) and not re.search(r"\b(i'll|we'll|i will|i'm)\b", sentence, re.I):
            return f._replace(kind="advice", text='"' + sentence.strip().rstrip(".!") + '."', proof=(f.proof[0], _short(sentence)))
    return f


def rule_steps(lines: list[Line], acts: list[_Act] | None = None) -> list[Fact]:
    """The technician's own words for steps he was doing or had done: "I'm clearing the queue" gives "Cleared the queue"."""
    checker = Checker(lines)
    out: list[Fact] = []
    for a in acts or checker.acts:
        if a.side != "me" or not a.active or a.stem not in _STEP or not (a.state == "done" or a.state == "says" and checker._followed(a)):
            continue
        sentence = _sentences(lines[a.line - 1][1].replace("\u2019", "'"))[a.sentence]
        if _HEDGE.search(sentence):
            continue
        rest = re.sub(r"^\w+", "", sentence[a.at:])
        cut = _BREAK.search(rest)
        rest = rest[: cut.start()] if cut else rest
        words = re.findall(r"[A-Za-z0-9'-]+", rest)
        if not words or not _has_object("did " + rest) or len(words) > 22 or words[0].lower() in ("it", "that", "them", "this", "those", "one", "you", "by", "is", "was") or not any(w.lower() not in _VAGUE and len(w) > 1 for w in words):
            continue
        rest = re.sub(r"\band (\w+)\b", lambda m: f"and {_STEP[_stem(m[1].lower())]}" if m[1].lower() in _STEP_VERBS else m[0], rest)
        rest = re.sub(r"\s+(me|us)\b", "", rest)
        rest = re.sub(r"\byour\b", "the caller's", rest, flags=re.I)
        rest = re.sub(r"\b(you|yours)\b", "the caller", rest, flags=re.I)
        rest = re.sub(r"\bmy\b", "the technician's", rest, flags=re.I)
        rest = re.sub(r"\s+(right now|now|right|first|too|today|real quick|for you|as well)$", "", rest.rstrip(" ,"), flags=re.I)
        out.append(Fact("did", (a.line,), _tidy(_STEP[a.stem].capitalize() + rest), (a.state == "done" or checker._done_later(a)) and not checker._runs_on(a), (a.line, _short(sentence))))
    return out


_PROMISE = re.compile(r"\b(?:i'll|i will|we'll|we will)\s+(?:also |just |then )?(?=\w)", re.I)
_WHEN = re.compile(r"\b(tomorrow|tonight|today|later|next week|monday|tuesday|wednesday|thursday|friday|at \w+|around \w+|by then|this afternoon|in the (morning|afternoon)|in \w+ (minutes|hours|days)|once|as soon as|until)\b", re.I)


def rule_promises(lines: list[Line]) -> list[Fact]:
    """What the technician said he will do later, in his own words. Without a time it is not sure that it is still open."""
    checker = Checker(lines)
    out = []
    for n, (side, text) in enumerate(lines, 1):
        for sentence in _sentences(text.replace("\u2019", "'")) if side == "me" else ():
            m = _PROMISE.search(sentence)
            if not m or sentence.endswith("?") or re.search(r"\bif\b(?! you can hear)", sentence, re.I) or re.match(r"(be|see|look|wait|let|say|tell|read|give|hold|take|try|check|help|stay|need|have|get|show|just|do|never|not|connect|walk|start|come back|log|open|run|click|remote)\b", sentence[m.end():], re.I):
                continue
            stem = _stem(_first(sentence[m.end():]))
            timed = bool(_WHEN.search(sentence[m.end():]))
            if not timed and (len(lines) - n < 1 or any(a.side == "me" and a.state == "done" and a.stem in _same_step(stem) and a.line >= n for a in checker.acts) or re.search(r"\b(done|sent|it's in|that's in)\b", " ".join(t for side_, t in lines[n: n + 4] if side_ == "me"), re.I)):
                continue
            rest = re.split(r",? (?:so|because|but|is that|okay)\b", sentence[m.end():])[0].strip(" ,.!")
            rest = re.sub(r"\byour\b", "the caller's", re.sub(r"\byou\b", "the caller", rest, flags=re.I), flags=re.I)
            if 3 <= len(rest.split()) <= 25:
                out.append(Fact("open", (n,), _tidy(rest), timed and not re.match(r"\w+ (one|it|them|that|those|some|this)\b", rest), (n, _short(sentence))))
    return out


def rule_measured(lines: list[Line], kept: list[Fact]) -> list[Fact]:
    """A share the technician read off: "the battery is at thirty one percent of its original capacity"."""
    for n, (side, text) in enumerate(lines, 1):
        for sentence in _sentences(text.replace("\u2019", "'")) if side == "me" else ():
            m = re.search(r"\b(the|your) ([\w ]{2,30}?) (is|was) (only |still |just |down )?(at|to) ([\w ]{2,30}) percent( [^,.;?!]*)?", sentence, re.I)
            if m and not re.search(r"\b(update|download|copy|scan|install\w*|if|when)\b", sentence, re.I) and not any("percent" in f.text or "%" in f.text for f in kept):
                said = re.sub(r"\byour\b", "the caller's", m[0], flags=re.I)
                return [Fact("found", (n,), said[:1].upper() + said[1:].rstrip() + ".", True, (n, _short(sentence)))]
    return []


def rule_problem(lines: list[Line]) -> Fact | None:
    """The caller's own words about the trouble, when the model has not told it."""
    best, found = 1.0, None
    for n, (side, text) in enumerate(lines[:10], 1):
        parts = _sentences(text)
        for at, sentence in enumerate(parts) if side == "caller" and REMOVED not in text else ():
            sentence = re.sub(r"^((hi|hey|hello|yes|yeah)\b[ ,]*)*(my name is|this is|it's|i'm) [A-Z]\w+( [A-Z]\w+)?,\s+(?=(i|my|we|our|the)\b)", "", sentence.strip(), flags=re.I)
            words = sentence.split()
            if not 5 <= len(words) <= 34 or sentence.endswith("?") or not (_NO.search(sentence) or _TROUBLE.search(sentence)):
                continue
            score = len({_stem(w) for w in _words(sentence)} - _FREE) - 0.3 * n + (3 if re.search(r"\b(i|we) (can't|cannot|couldn't)\b|\b(won't|locked out|stopped working|not working)\b", sentence.replace("\u2019", "'"), re.I) else 0)
            if score > best:
                said = re.sub(r"\b(uh|um|er|you know|i mean),?\s+|(?<=,) like,(?= )", "", re.sub(r"^(yes|yeah|no|okay|so|and|well|hi|hey|hello|um|uh)\b[ ,]*", "", sentence.strip(), flags=re.I), flags=re.I)
                if at + 1 < len(parts) and re.match(r"(it|he|she) (just |only )?says\b|it's (locked|blocked|frozen|gone)\b", parts[at + 1].replace("\u2019", "'"), re.I) and len(parts[at + 1].split()) <= 14 and not re.search(r"\b(uh|um|hold on|wait)\b", parts[at + 1], re.I):
                    said = said.strip() + " " + parts[at + 1].strip()
                best, found = score, Fact("problem", (n,), '"' + said[:1].upper() + said[1:] + '"', True, (n, _short(sentence)))
    return found


_TROUBLE = re.compile(r"\b(need|want|lost|locked|stopped|gone|help|problem|issue|request|wrong|clicked|checking on|keeps)\b", re.I)


def _once(facts: list[Fact]) -> list[Fact]:
    """One line for one problem: later ones stay only when they bring something new."""
    out: list[Fact] = []
    seen: set[str] = set()
    for f in facts:
        words = {_stem(w) for w in _words(f.text)}
        if f.kind == "problem":
            new = words - _FREE - seen
            if out and seen and (not new or len(new) == 1 and not _CODE.search(f.text)) and not ("error" in f.text.lower() and "err" not in seen and "error" not in seen):
                continue
            seen |= words
        out.append(f)
    return out


def add_missing(kept: list[Fact], steps: list[Fact]) -> list[Fact]:
    """Steps the model left out, put where they belong."""
    out = list(kept)
    for s in steps:
        words = set(map(_stem, _words(s.text)))
        verb = _stem(_first(s.text))
        nouns = {w for w in words if w not in _VAGUE and w not in _FREE and w != verb}
        same = [i for i, k in enumerate(out) for had in [set(map(_stem, _words(k.text)))]
                if k.kind in ("did", "result", "found", "open", "caller did") and nouns & had and (_same(verb) | {verb}) & had or len(nouns & had) >= 0.7 * len(nouns)]
        if same:
            if s.sure and all(not out[i].sure and out[i].kind in ("did", "open") for i in same):  # his own words instead of a guess
                out[same[0]] = s
            continue
        place = next((i for i, k in enumerate(out) if k.kind not in ("advice", "open") and k.lines[0] > s.lines[0] or k.kind in ("advice", "open")), len(out))
        out.insert(place, s)
    return out


# ---------------------------------------------------------------- passwords and codes
_SECRET = re.compile(r"\b(pass ?words?|pass ?codes?|passphrase|pins?|pin code|recovery key|security key|network key|wifi key|the key|access pass|that pass|code|cvv|card number|social security)\b", re.I)
_SIGN = {"capital", "uppercase", "lowercase", "upper", "lower", "caps", "exclamation", "dollar", "underscore", "hash", "hashtag", "ampersand", "asterisk", "percent", "dash", "question", "mark", "sign", "letter", "case"}


def _signs(sentence: str) -> tuple[int, float]:
    """The longest run of spelled letters, digits and signs, and the share of such words."""
    words = [w for w in re.findall(r"[a-z']+|\d+", sentence.lower()) if w not in _FILLER]
    spelled = [w in _SIGN or w in _DIGIT and w not in ("first", "second", "third") or w in _TENS or w in _TEEN or w.isdigit() or len(w) == 1 and w not in "ai" for w in words]
    longest = run = 0
    for x in spelled:
        run = run + 1 if x else 0
        longest = max(longest, run)
    return longest, sum(spelled) / max(1, len(spelled))


_NOT_SECRET = re.compile(r"\b(error|ticket|asset|tag|serial|extension|employee|version|zip|area|event)\b", re.I)
_PLAIN = re.compile(r"\bpass ?(?:word|code|phrase) (?:is|was) (?!that|not|wrong|old|expired|about|going|the\b|locked|gonna|also|required|correct|reset|set|too|asking|protected|a\b|in\b|still|now|just|right|good|empty|missing|invalid|incorrect|different|working|fine|on\b)\w+", re.I)
REMOVED = "[removed]"


def hide_secrets(lines: list[Line]) -> list[Line]:
    """Sentences that say a password, PIN or code aloud, and the other person's echo of them, become [removed]."""
    out: list[Line] = []
    heat, said = 0, set()
    for side, text in lines:
        keep = []
        for sentence in _sentences(text):
            named = bool(_SECRET.search(sentence)) and not _NOT_SECRET.search(sentence)
            run, share = _signs(re.sub(r"\b(?:at|to) (?:[a-z]+ ){1,3}percent of\b", "", sentence, flags=re.I))  # "at thirty one percent of its capacity" is a reading
            words = {w for w in _words(sentence) if len(w) > 2 and w not in _DIGIT and w not in _TENS and w not in _TEEN and w not in _SIGN and _stem(w) not in _FREE}
            plain = _PLAIN.search(sentence)
            if (named and (run >= 2 or plain) or heat and (run >= 3 or run >= 2 and share >= 0.4 or len(words & said) >= 2 or run and words & said)) and not _NOT_SECRET.search(sentence):
                said |= words
                heat = 3
                if keep[-1:] != [REMOVED]:
                    keep.append(REMOVED)
                continue
            if named:
                heat = 3
            keep.append(sentence)
        heat = max(0, heat - 1)
        out.append((side, " ".join(keep)))
    return out


# ---------------------------------------------------------------- the texts
_LABEL = {"ticket": "Ticket: ", "problem": "Caller reported: ", "cause": "Cause: ", "found": "Found: ", "did": "", "caller did": "Caller ", "result": "Result: ", "advice": "Advised: ", "open": "Next: "}


def _lower(text: str, names: frozenset = frozenset()) -> str:
    """First letter small, unless the word is a name or an abbreviation."""
    first = re.match(r"[\w'-]+", text)
    if not first or re.search(r"[A-Z0-9].*[A-Z0-9]", first[0]) or first[0] in ("I", "S") or first[0] in _NAMES or first[0] in names:
        return text
    return text[:1].lower() + text[1:]


_NAMES: set[str] = set("""Outlook Excel Word Teams Windows Chrome Edge Acrobat Adobe Visio Dymo Zoom Spotify Microsoft Office OneDrive Defender Citrix Google Apple Jabra Lenovo Dell Oracle Salesforce ServiceNow Okta Zebra
    Ricoh Canon Epson Poly Finder Firefox Safari Slack Webex Bluetooth January February March April May June July August September October November December Monday Tuesday Wednesday Thursday Friday Saturday Sunday""".split())


def _learn_names(lines: list[Line]) -> set[str]:
    """Words the call writes with a capital in the middle of a sentence."""
    return {w for _, t in lines for w in re.findall(r"(?<=[a-z,] )([A-Z][a-z]+)\b", t)}


def notes_from(facts: list[Fact], names: frozenset = frozenset()) -> list[str]:
    """One line per fact; what is open comes last."""
    rows = [f for f in facts if f.kind != "open"] + [f for f in facts if f.kind == "open"]
    out = []
    for f in rows:
        about = re.match(r"(?:the )?caller (?=\w)", f.text, re.I)
        if f.kind == "caller did":
            out.append("Caller " + _lower(f.text, names))
        elif about and f.kind in ("problem", "found", "cause", "result", "did"):
            out.append(("Result: caller " if f.kind == "result" else "Caller ") + f.text[about.end():])
        else:
            whole = f.kind == "problem" and f.text[0] != '"' and re.match(r"(the|a|an|\w+ (is|was|isn't|wasn't))\b", f.text, re.I) and _SENTENCE.search(f.text)
            out.append("Caller reported that " + _lower(f.text, names) if whole else _LABEL[f.kind] + f.text)
    return out


def _to_caller(text: str) -> str:
    """The same sentence, said to the caller."""
    t = re.sub(r"\b(her|him|them)(?= (?:on|in|at|from|when|and|or|to|with|if|again)\b|[.,;])", "you", text, flags=re.I)
    t = re.sub(r"\b(the )?caller's\b|\b(his|her|their) (?=\w)", "your ", t, flags=re.I)
    t = re.sub(r"\byour\s+", "your ", t)
    t = re.sub(r"\b(the )?(caller|user) (was|is)\b", lambda m: "you " + {"was": "were", "is": "are"}[m[3].lower()], t, flags=re.I)
    t = re.sub(r"\bthe (caller|user)\b|\b(?<!the )(?<!new )(?<!other )caller\b", "you", t, flags=re.I)
    t = re.sub(r"\byou (has|is|was|wants|needs|gets|does|goes|sees|tries)\b", lambda m: "you " + dict(has="have", was="were", does="do", goes="go", tries="try", **{"is": "are"}).get(m[1].lower(), m[1][:-1]), t)
    t = re.sub(r"\b(they|he|she) (had|have|has|was|were|is|are|did|could|can)\b", lambda m: "you " + {"has": "have", "was": "were", "is": "are"}.get(m[2].lower(), m[2]), t)
    t = re.sub(r"\b(him|her|them)self\b|\bthemselves\b", "yourself", t)
    t = re.sub(r"\bon (the )?my account page", "on the \"My account\" page", t, flags=re.I)
    t = re.sub(r"^the technician\b", "I", t, flags=re.I)
    t = re.sub(r"\bthe technician's\b", "our", t, flags=re.I)
    t = re.sub(r"\bthe technician\b|\b(?<=call )(me|support|the support team|the help desk)\b", "us", t, flags=re.I)
    return t


def _joined(parts: list[str], names: frozenset = frozenset()) -> str:
    parts = [_lower(p.rstrip("."), names) for p in parts]
    if any(" and " in p for p in parts[:-1]) or len(parts) < 2:
        return ", then ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 2 else ", then ".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


_VERBLESS = re.compile(r"^(can't|cannot|couldn't|could not|got|was|were|wasn't|is|isn't|lost|had|has|received|clicked|entered|forgot|needed|wanted|tried|did not|didn't|could)\b", re.I)
_SENTENCE = re.compile(r"\b(is|are|was|were|isn't|wasn't|has|had|have|can|can't|could|couldn't|cannot|did|didn't|does|doesn't|do|don't|won't|would|will|says|said|keeps|kept|shows|showed|\w+ed|crashes|works|lost|ran|fell|broke|died|froze|moved|began|went|goes|got|came|comes|expires|needs|stops|jumps|runs)\b", re.I)


_UNSAYABLE = re.compile(r"\band (i|my|also|the other|then)\b[^.]*\b(need|want|like|also|can't|doesn't)\b|\b(hold on|wait|i mean|no, no|or something|first one|second one|other one|number (one|two|three|four)|so the|anyway)\b|^\W*(and|also|but|or)\b", re.I)


def email_from(lines: list[Line], facts: list[Fact], names: frozenset = frozenset(), several: int = 1) -> str:
    """A few friendly sentences around the kept facts: the first problem, its cause, what helped, what is left.
    Steps are named only when the ones that mattered are all known; a wrong reason is worse than none."""
    checker = Checker(lines)
    facts = [f for f in facts if f.kind not in ("did", "advice") or '"' not in f.text]
    told = [f for f in facts if f.kind == "problem"]
    if told and told[0].text[0] == '"' and _UNSAYABLE.search(told[0].text):
        return ""  # not a sentence to send to anybody
    good = [f for f in facts if f.kind == "result" and '"' not in f.text and _GOOD_NOTE.search(f.text) and not _BAD_NOTE.search(f.text)]
    if good and told:  # what works now must be what was reported
        about = [(p, r) for p in told for r in good if _shared(p.text, r.text)]
        if about:
            told, good = [about[0][0]], [r for p, r in about if p is about[0][0]]
        elif several > 1 or not _good_end(lines) > told[0].proof[0]:
            return ""
        else:
            good = []
    out = ["Thank you for calling today."]
    if told:
        out.append(_problem_line(told[0], names))
    for f in [f for f in facts if f.kind == "cause"][:1]:
        if plain := _untechnical(f.text):
            out.append("It turned out that " + _lower(_to_caller(plain), names))
    end = _good_end(lines)
    real = [a for a in checker.acts if a.line <= end and _counts(checker, a)]
    known = [any(f.kind in ("did", "caller did", "cause") and min(abs(n - a.line) for n in f.lines) <= (1 if a.state == "told" else 3) and _same_step(a.stem) & {_stem(w) for w in _words(f.text)} for f in facts) for a in real]
    if real and known[-1] and sum(known) >= 0.7 * len(known):
        for kind, who in (("did", "I"), ("caller did", "You")):
            parts = [plain for f in facts if f.kind == kind and _stem(_first(f.text)) not in _SMALL and not (who == "You" and not any(a.line in range(f.lines[0] - 3, f.lines[0] + 4) and a.side == "me" and a.state == "told" for a in real))
                     and (plain := _to_caller(_untechnical(f.text)))]
            if parts:
                out.append(f"{who} {_joined(parts[:4], names)}.")
    good = [plain for f in good[-1 if len(told) < 2 else -2:] if (plain := _untechnical(f.text)) and not re.match(r"(she|he|they|it)\b", plain, re.I)]
    for text in good:
        t = _to_caller(text)
        out.append(f"You {_lower(t, names)}" if _VERBLESS.match(t) else t)
    if not good and end:
        out.append("At the end of our call it was working.")
    elif not good:
        return ""
    for f in [f for f in facts if f.kind == "open"][:2]:
        near = [a for a in checker.acts if a.side == "me" and a.stem == _stem(_first(f.text)) and abs(a.line - f.lines[0]) <= 3]
        text = _untechnical(f.text)
        if not text:
            continue
        if text.startswith("Caller to "):
            out.append("Please " + _to_caller(text[10:]))
        elif re.match(r"\w+ (from|of|for|about|is|was|needs|has|will)\b", text):
            if re.search(r"\bteam will\b|\byou will\b", _to_caller(text)):
                out.append(_to_caller(text))
        elif near:
            out.append("I will also " + _lower(_to_caller(text), names))
    again = False
    for f in [f for f in facts if f.kind == "advice"][-1:]:
        text = _to_caller(_untechnical(f.text)).rstrip(".")
        if not text:
            continue
        m = re.match(r"(?:try )?(.+?),? (if|in case|when) (.+)$", text, re.I) or None
        first = re.match(r"(if|in case|when) (.+?), (.+)$", text, re.I)
        when, what = (f"{m[2]} {m[3]}", m[1]) if m and not first else (f"{first[1]} {first[2]}", first[3]) if first else ("", text)
        if when and _stem(when.split()[1].lower()) in _VERBS:  # "if drops again"
            when = when.split()[0] + " it " + " ".join(when.split()[1:])
        again = bool(re.search(r"\b(again|back|still|it does|happens)\b", when, re.I))
        verb = _stem(_first(what)) in _VERBS or re.match(r"(don't|do not|never|use|make|keep|be|watch|write)\b", what, re.I)
        if re.search(r"\b(call|contact)\b", what, re.I) and when:
            out.append(f"{when[0].upper()}{when[1:]}, just call us.")
        elif verb:
            what = re.sub(r"^(\w+)ing\b", lambda k: _base(k[0]), what)
            out.append(f"{when[0].upper()}{when[1:]}, please {_lower(what, names)}." if when else f"Please {_lower(what, names)}.")
        else:
            again = False
    if not any("just call us" in o for o in out):  # one offer is enough
        out.append("If you need anything else, just call us." if again else "If it happens again or you need anything else, just call us.")
    return " ".join(o[:1].upper() + o[1:] for o in out)


def _base(word: str) -> str:
    """ "turning" gives "turn", "using" gives "use"."""
    return next((v for v in (*_BASE, "use", "make", "keep") if _stem(v) == _stem(word.lower())), word)


def _untechnical(text: str) -> str:
    """Without server names, addresses and numbers; "" when nothing sensible is left. They stand in the notes."""
    code = r"(?:[A-Za-z]*\d[\w.:-]*|[A-Z]{2,}(?:-[A-Z0-9]+)+)"
    t = re.sub(rf",?\s*\(?(?:order|ticket|request|number|version|error)?\s*(?:PO )?\b(?:INC|REQ|RITM|SEC|PO)[- ]?\d+\)?", "", text)
    t = re.sub(rf",?\s+(?:to|on|from|at|in|for|with)\s+(?:the |a )?(?:new |old )?(?:file |mail |print )?(?:server,?\s+)?{code}(?=[\s.,]|$)", "", t)
    t = re.sub(r"\s+([.,])", r"\1", t).strip()
    return "" if re.search(rf"(?<![\w-]){code}(?![\w-])", t) and not re.search(r"\berror\b", t, re.I) or len(t.split()) < 3 else t


def _topics(lines: list[Line], problems: list[Fact]) -> int:
    """How many different things the caller called about: problems told before the first step that have no word in common."""
    checker = Checker(lines)
    first = min((a.line for a in checker.acts if _counts(checker, a)), default=len(lines))
    seen: list[str] = []
    for f in problems:
        place = next(iter(checker.places(f)), (len(lines),))
        if place[0] < first and place[0] <= 8 and not any(_shared(f.text, o) for o in seen):
            seen.append(f.text)
    return len(seen)


def _shared(one: str, two: str) -> bool:
    a, b = ({_stem(w) for w in _words(t) if len(w) > 2} - _FREE for t in (one, two))
    return bool(a & b)


def _problem_line(f: Fact, names: frozenset) -> str:
    if f.text[0] == '"':
        return f"You told us: {f.text}"
    t = re.sub(r"\bI'm\b", "you are", re.sub(r"\bI was\b", "you were", re.sub(r"\bI am\b", "you are", f.text)))
    t = _to_caller(re.sub(r"\bmy\b", "your", re.sub(r"\b(I|me)\b", "you", t), flags=re.I))
    t = re.sub(r"\b(of|on|from|in|into|to) (?=(computer|laptop|phone|account|machine|pc|desk|mailbox|email)\b)", r"\1 your ", t, flags=re.I)
    if re.match(r"(locked|logged|signed|kicked|stuck|unable)\b", t, re.I):
        return f"You called because you were {_lower(t, names)}"
    if re.match(r"you\b", t, re.I) or _VERBLESS.match(t):
        t = ("" if re.match(r"you\b", t, re.I) else "you ") + _lower(t, names)
        return f"You called because {then}" if (then := _in_the_past(t)) else f"You called about this: {_to_caller(f.text)}"
    if _SENTENCE.search(t) and not re.match(r"(\w+ed|no|not)\b", t, re.I):
        t = _in_the_past(t)
        return f"You called because {_lower(t, names)}" if t else f"You called about this: {_to_caller(f.text)}"
    return f"You called about this: {t}"


_THEN = {"isn't": "wasn't", "aren't": "weren't", "doesn't": "didn't", "don't": "didn't", "can't": "couldn't", "cannot": "could not", "won't": "would not", "is": "was", "are": "were", "keeps": "kept", "has": "had", "says": "said",
         "shows": "showed", "takes": "took", "needs": "needed", "makes": "made", "gets": "got", "goes": "went", "jumps": "jumped", "drops": "dropped", "crashes": "crashed", "stops": "stopped", "can": "could"}


def _in_the_past(text: str) -> str:
    """The sentence in the past tense; "" when it has a verb this small list does not know."""
    out = []
    for w in text.split(" "):
        low = w.lower().strip(".,").replace("\u2019", "'")
        if low in _THEN:
            w = w.lower().replace("\u2019", "'").replace(low, _THEN[low])
        elif low.endswith("s") and not low.endswith("ss") and (_stem(low) in _VERBS | {"expir", "los", "show", "say", "com", "want", "work", "look", "mak", "crash"} and low not in ("windows", "files", "scans", "prints", "documents", "settings", "clicks", "codes")) or low in ("expires", "comes", "wants", "works", "looks", "loses", "will"):
            return ""
        out.append(w)
    return " ".join(out)


# Steps that did not solve anything by themselves.
_SMALL = _HARMLESS | {"connect", "open", "ping", "run", "pull", "log", "sign", "click", "accept", "call", "ask", "walk", "tak"}


def _counts(checker: Checker, a: _Act) -> bool:
    """A step that may have been the one that helped."""
    if a.stem in _SMALL or a.stem not in _STEP and a.stem not in {_stem(w) for w in ("plug", "unplug", "press", "push", "restart", "reset", "swap", "enter", "type")}:
        return False
    if a.side == "me":
        return a.active and (a.state == "done" or a.state == "says" and checker._followed(a)) or a.state == "told" and (checker._obeyed(a) or any(_confirms(t) for side, t in checker.lines[a.line: a.line + 4] if side == "caller"))
    return False


_FAILS = re.compile(r"\b(failed|fails|(happened|did it|crashed|gone|back) again|still (not|doesn't|isn't|can't|the same|says)|same (error|thing|message)|error|doesn't work|not working|nope)\b", re.I)
_UNDONE = re.compile(r"\b(let's see|see (first )?if it works|when it's (done|finished|ready)|once it's (done|finished|ready)|pick it up|(till|until) i hear|(keep|leave) (the|your) ticket open)\b", re.I)


# Words of the caller that say by themselves what works now.
_TELLING = re.compile(r"\b(works|working|came (out|back|up)|(is|are|'s|'re) back|open(ed|s)|print(ed|s|ing)|ring(s|ing)|faster|better|sharp|looks (right|good|great)|calm|stopped|finding|runs|sees?\b(?! it)|saved|connected|there's a|"
                      r"i can \w+|i'm (back )?in\b|(he|she|they)('s|'re) in\b|it's in\b|loading|loads|gone|(are|is|'re|'s) coming in)\b", re.I)
_PRAISE = re.compile(r"\b(perfect|beautiful|wonderful|that's sharp|there's a page|looks (good|right|great))\b", re.I)


def _praises(lines: list[Line], n: int) -> bool:
    """"Perfect!" to something the technician just did, not to something he promised."""
    before = lines[n - 2][1].replace("\u2019", "'") if n > 1 else ""
    return bool(re.search(r"\b(perfect|beautiful|wonderful|that's sharp|there's a page|looks (good|right|great))\b", lines[n - 1][1].replace("\u2019", "'"), re.I)) and not re.search(r"\b(\w+'ll|will|going to|can)\b", before, re.I)


# "Colin's works": another computer, not the one that was to be repaired.
_ELSEWHERE = re.compile(r"\b[A-Z][a-z]+'s (?:works|opens|prints|does|loads|runs)\b|\b(?:his|hers|theirs|the others?|the other one|(?:my|her|his) (?:colleague|coworker|neighbor|boss)'s) (?:one )?(?:works|opens|prints|does|loads|runs)\b")
_STILL = re.compile(r"\b(still|again|same|nope|no (change|difference|luck)|didn't (help|work|change|do))\b", re.I)


def _failed(lines: list[Line], n: int, how: re.Pattern = _FAILS) -> bool:
    """The caller says that it does not work. "Nope" to "Anything else?" is good news."""
    side, text = lines[n - 1]
    return side == "caller" and bool(how.search(text.replace("\u2019", "'"))) and not (n > 1 and re.search(r"\b(anything|something|what) else\b", lines[n - 2][1], re.I))


def _bad_end(lines: list[Line]) -> int:
    """The last line in which the caller says that a step did not help, if nothing worked after that. 0 when there is none."""
    first = min((a.line for a in _acts(lines) if a.side == "me" and a.active and a.state in ("done", "says") and a.stem in _STEP), default=len(lines))
    bad = max((n for n in range(first + 1, len(lines) + 1) if _failed(lines, n, _STILL)), default=0)
    return 0 if any(side == "caller" and _confirms(t) and not _ELSEWHERE.search(t.replace("\u2019", "'")) for side, t in lines[bad:]) else bad


def _good_end(lines: list[Line]) -> int:
    """The last line in which the caller says that it works, after a step that can have helped. 0 when there is none."""
    checker = Checker(lines)
    first = min((a.line for a in checker.acts if _counts(checker, a)), default=len(lines))
    good = max((n for n, (side, t) in enumerate(lines, 1) if side == "caller" and n > first and (_confirms(t) or _praises(lines, n))
                and not _ELSEWHERE.search(t.replace("\u2019", "'"))), default=0)
    later = lines[good:]
    if any(_failed(lines, n) for n in range(good + 1, len(lines) + 1)) or any(side == "me" and _UNDONE.search(t.replace("\u2019", "'")) for side, t in later):
        return 0
    return good


# ---------------------------------------------------------------- everything together
_IT = re.compile(r"\b(computer|laptop|desktop|password|log(ged)? ?(in|on)|account|printers?|print(?:s|ed|ing)?|copier|toner|scann?er|scan|monitors?|screens?|dock(ing)?|keyboard|mouse|headset|microphone|camera|teams|outlook|excel|word|chrome|edge|browser|"
                 r"windows|driver|update|install\w*|uninstall\w*|restart\w*|reboot\w*|software|program|app|vpn|wi-?fi|network|server|drive|folder|files?|onedrive|sharepoint|mailbox|email|ticket|error|license|remote|connect\w*|cable|"
                 r"phone|authenticator|virus|phishing|pop ?ups?|internet|router|usb|portal|system|mac|pdf|adobe|acrobat|sap|oracle|badge|it|help ?desk|service desk|inc|req)\b", re.I)
_TICKET = re.compile(r"\b(?:INC|REQ|RITM|SEC|CHG|TASK|PRB|CS|SR|T|SCTASK)[- ]?\d{4,}\b")
_DESK = re.compile(r"\b([Hh]elp ?desk|[Ss]ervice desk|[Ss]upport desk|(?:[Tt]ech(?:nical)?|[Dd]esktop|IT|[Cc]omputer|[Uu]ser) support|[Tt]echnical support|IT (?:department|service|team)|(?:from|here is|this is|hello,?|hi,?) IT)\b|^IT\b|\bIT, ")


def _asked_for_the_desk(lines: list[Line]) -> bool:
    """ "Is this the service desk?" "Yes, speaking." """
    ask = re.compile(r"\bis (this|that) (the )?(it )?(help ?desk|service desk|support|it|it (support|department))\?", re.I)
    return any(side == "caller" and ask.search(t) and n + 1 < len(lines) and lines[n + 1][0] == "me" and re.match(r"\W*(yes|yeah|yep|it is|speaking|that's (us|me|right))\b", lines[n + 1][1], re.I) for n, (side, t) in enumerate(lines[:4]))


def _at_the_desk(lines: list[Line]) -> bool:
    """The technician answers as support, or a ticket number is named."""
    return _asked_for_the_desk(lines) or bool(_TICKET.search(" ".join(t for _, t in lines))) or any(side == "me" and _DESK.search(t) for side, t in lines[:3])


def is_technical(lines: list[Line]) -> bool:
    """Whether the model is asked at all. It tells support from private and sales calls itself; a call without
    one word about computers or phones does not need it."""
    return any(m[0].lower() != "it" for _, t in lines for m in _IT.finditer(t)) or _at_the_desk(lines)


def first_name(lines: list[Line], proposed: str) -> str:
    """The caller's first name, only when he gave it himself or was asked for by it."""
    name = (re.findall(r"[A-Z][a-z]+(?:-[A-Z][a-z]+)?", proposed) or [""])[0]
    if not name or name.lower() in _FILLER | {"hi", "hey", "hello", "caller", "user", "unknown", "none", "not", "the", "me", "customer", "thanks", "nobody", "somebody"}:
        return ""
    if any(side == "caller" and re.search(rf"\b(hi|hey|hello|thanks|thank you|okay|bye|sorry),? {name}\b", t, re.I) for side, t in lines) and not any(side == "me" and re.search(rf"\b{name}\b", t) for side, t in lines):
        return ""
    own = rf"\b(this is|it's|it is|i'm|i am|my name is|name's|here is)\s+(?:um,? |uh,? )?{name}\b|^(?:hi|hey|hello|good \w+)?[\w ,.]*?\b{name}(?: [A-Z][a-z]+)?(?: (?:here|speaking|in|from)\b|,)"
    asked = rf"\b(is this|is that|am i speaking (?:with|to)|hi|hello|thanks|thank you|okay|alright|bye|sorry|sure)[ ,]+{name}\b|, {name}\b"
    if any(side == "me" and re.search(rf"\b(this is|my name is) {name}\b|\b{name} (speaking|here)\b", t) for side, t in lines[:4]):
        return ""
    return name if any(re.search(own if side == "caller" else asked, t, re.I) for side, t in lines) else ""


SYSTEM = """You write ticket notes from the transcript of an IT support call. "Me" is the technician. The transcript has small speech recognition mistakes.

Answer with one fact per line, each line starting with one of these words:
caller: the caller's name
problem: what does not work or what the caller wants, with the exact error text; one line for each problem
cause: what turned out to be the reason
did: one thing the technician did during the call
caller did: one thing the caller did
result: what works or does not work now
advice: something only suggested, for later or in case
open: something promised, ordered or still to be done
solved: yes, partly or no
call: support, private or sales

- Only what was said. Never guess, never add usual steps.
- Suggested, planned or refused steps are never did.
- Leave out questions, greetings, small talk, passwords and codes.
- Copy names, numbers, error codes, device names and ticket numbers exactly.
- At most 12 short lines, past tense, without I, you or my. Do not repeat a line."""

EXAMPLE_CALL = """Me: IT, this is Ana.
Caller: Hi, Lou Dorsey here. The projector in room five shows a pink picture.
Me: Okay. Since when?
Caller: Since this morning. How was the trip?
Me: Great, thanks. I'm on the projector page now. I'm switching the color mode to standard. Better?
Caller: No, still pink.
Me: Let me update the firmware then. Okay, that's done. Now pull the cable out and put it back in, please.
Caller: Done. Oh, now it's fine.
Me: Then the cable was loose. If it comes back, use the spare one in the drawer. I'll order a new one tomorrow, the ticket is T-3120.
Caller: Thanks, bye."""

EXAMPLE_NOTES = """caller: Lou Dorsey
problem: The projector in room five showed a pink picture.
did: Switched the color mode to standard.
did: Updated the firmware.
caller did: Pulled the cable out and put it back in.
cause: The cable was loose.
result: The picture was fine.
advice: Use the spare cable in the drawer if it comes back.
open: Order a new cable tomorrow, ticket T-3120.
solved: yes
call: support"""

PIECE = 420  # words asked about at once: small models lose the thread in longer calls
MAX_TOKENS = 450
AGAIN_PENALTY = 1.1  # repeat_penalty over the last 96 tokens; in the first try it costs names and numbers


def _about_caller(text: str) -> str:
    """ "when you have a minute" becomes "when the caller has a minute"."""
    verbs = {"have": "has", "are": "is", "were": "was", "do": "does", "want": "wants", "need": "needs", "get": "gets", "see": "sees", "come": "comes", "log": "logs"}
    text = re.sub(r"\byour\b", "the caller's", text, flags=re.I)
    text = re.sub(r"\byou (have|are|were|do|want|need|get|see|come|log)\b", lambda m: "the caller " + verbs[m[1].lower()], text, flags=re.I)
    return re.sub(r"\byou\b", "the caller", text, flags=re.I)


def _whose(lines: list[Line], f: Fact) -> Fact:
    """Open work the caller was asked to do is marked as his: "Caller to restart the computer"."""
    first = _first(f.text)
    if re.match(r"\w+ (from|of|for|about|is|was|needs|has|will)\b", f.text):
        return f
    if f.kind != "open" or _stem(first) not in _VERBS or re.match(r"\w+(ed|s)\b", f.text) and not first.endswith("ss"):
        return f
    acts = [a for a in _acts(lines) if a.side == "me" and a.stem == _stem(first) and abs(a.line - f.lines[0]) <= 3]
    if any(a.state in ("plan", "says", "done") or _PROMISE.search(_sentences(lines[a.line - 1][1].replace("\u2019", "'"))[a.sentence]) for a in acts):
        return f
    return f._replace(text="Caller to " + f.text[:1].lower() + f.text[1:]) if acts else f


def _no_technician(lines: list[Line], text: str) -> str:
    """Notes are written by the technician: his own name goes."""
    for side, said in lines[:4]:
        if side == "me" and (m := re.search(r"\b(?:this is|my name is|it's) ([A-Z][a-z]+)|\b([A-Z][a-z]+) (?:speaking|here)\b", said)):
            name = m[1] or m[2]
            text = re.sub(rf"^{name}\s+(\w)", lambda k: k[1].upper(), text)
            text = re.sub(rf"\b{name}\b", "the technician", text)
    return text


def messages(lines: list[Line]) -> list[dict]:
    call = "\n".join(f"{'Me' if side == 'me' else 'Caller'}: {text}" for side, text in lines)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": EXAMPLE_CALL},
            {"role": "assistant", "content": EXAMPLE_NOTES}, {"role": "user", "content": call}]


def pieces(lines: list[Line]) -> list[list[Line]]:
    """The call in parts of about PIECE words. Each begins with the last two lines of the one before."""
    total = sum(len(t.split()) for _, t in lines)
    size = total / max(1, round(total / PIECE)) + 1
    out: list[list[Line]] = [[]]
    count = 0
    for line in lines:
        if count >= size:
            out.append(out[-1][-2:])
            count = 0
        out[-1].append(line)
        count += len(line[1].split())
    return out


def enough(answer: str) -> bool:
    """The model has begun to repeat itself, or is through: stop it."""
    rows = [set(_words(r)) for r in answer.split("\n")[:-1] if len(r.split()) > 3]
    if re.search(r"^call: *\w+.*\n", answer, re.I | re.M):
        return True
    again = sum(any(len(r & o) >= 0.85 * len(r | o) for o in rows[:i]) for i, r in enumerate(rows))
    return again > 1


class Note(NamedTuple):
    text: str
    line: int  # the transcript line it rests on, counted from 1 in the lines given to `draft`
    words: str  # the words of that line that prove it


class Draft(NamedTuple):
    notes: list[Note]  # to be copied into the ticket
    greet: str  # first name of the caller, "" when not sure
    email: str  # "" when none is due
    unsure: list[Note]  # for "NOT SURE, PLEASE CHECK": may be right, was not proved


NOTHING = Draft([], "", "", [])


def finish(lines: list[Line], answers: list[Answer], asked: bool = False) -> Draft:
    """Notes, first name and email from what the model answered for each piece of the call. `asked`: somebody
    wants notes of this call, whatever kind of call it was."""
    if not (asked or any(a.support for a in answers) or _at_the_desk(lines)):
        return NOTHING
    kept, _ = check(lines, [f for a in answers for f in a.facts])
    kept = _once(kept)
    if own := rule_problem(lines):
        first = min((f.lines[0] for f in kept if f.kind == "problem" and f.sure), default=99)
        if first > max(6, own.lines[0] + 3):
            kept.insert(0, own)
    kept = add_missing(kept, rule_steps(lines))
    kept = [f for f in kept if f.kind != "did" or _has_object(f.text)]
    kept = [_said_as(lines, f) for f in kept]
    kept += rule_said(lines, kept) + rule_meeting(lines)
    kept += rule_measured(lines, kept)
    kept = [f for f in kept if not (f.kind == "result" and re.search(r"\bwill be (fine|ok|okay|good)\b", f.text, re.I))]
    open_now = [f for f in kept if f.kind == "open"]
    for f in rule_promises(lines):
        words = {_stem(w) for w in _words(f.text)} - _FREE
        if not any(any(abs(n - f.lines[0]) <= 1 for n in o.lines) and words & {_stem(w) for w in _words(o.text)} for o in open_now):
            kept.append(f)
    said = " ".join(f.text for f in kept)
    for n, (_, text) in enumerate(lines, 1):
        for number in _TICKET.findall(text):
            if number not in said:
                said += " " + number
                kept.append(Fact("ticket", (n,), number, True, (n, _short(next(x for x in _sentences(text) if number in x)))))
    end = _good_end(lines)
    if end and not any(f.kind == "result" and f.sure and _GOOD_NOTE.search(f.text) for f in kept):
        start = min((a.line for a in Checker(lines).acts if a.side == "me" and a.state in ("done", "says")), default=0)
        words = [x for n, (side, t) in enumerate(lines[:end], 1) if side == "caller" and n > start and (n == end or re.search(r"\b(mails?|messages|pictures?|files?|pages?)\b", t, re.I)) for x in _sentences(t) if (_confirms(x) or _PRAISE.search(x)) and _TELLING.search(x.replace("\u2019", "'"))]
        if words and REMOVED not in words[-1] and len(words[-1].split()) > 2:
            at = max(n for n, (side, t) in enumerate(lines[:end], 1) if side == "caller" and words[-1] in t)
            kept.append(Fact("result", (at,), f'caller said "{words[-1].rstrip(".")}"', True, (at, _short(words[-1]))))
    bad = 0 if end else _bad_end(lines)
    if bad and REMOVED not in lines[bad - 1][1]:
        kept = [f for f in kept if not (f.kind == "result" and f.sure and _GOOD_NOTE.search(f.text) and not _BAD_NOTE.search(f.text) and f.lines[0] <= bad)]
        if not any(f.kind == "result" and f.sure and f.lines[0] >= bad for f in kept):
            words = lines[bad - 1][1] if len(lines[bad - 1][1].split()) <= 14 else next(x for x in _sentences(lines[bad - 1][1]) if _STILL.search(x.replace("\u2019", "'")))
            kept.append(Fact("result", (bad,), f'caller said "{words.rstrip(".")}"', True, (bad, _short(words))))
    if (away := _handed_over(lines)) and REMOVED not in away[1] and not any(f.sure and away[0] in f.lines and _AWAY.search(f.text) for f in kept):
        kept = [f for f in kept if f.sure or f.proof[1] != _short(away[1])]
        kept.append(Fact("did", (away[0],), f'As said on the call: "{away[1].rstrip(".")}."', True, (away[0], _short(away[1]))))
    kept = [f._replace(text=re.sub(r"\b(the|a) user\b(?! (name|account|id|list|profile|group|folder))", "the caller", f.text)[:1].upper() + re.sub(r"\b(the|a) user\b(?! (name|account|id|list|profile|group|folder))", "the caller", f.text)[1:]) for f in kept]
    kept = [f if f.kind == "result" and '"' in f.text else f._replace(text=_no_technician(lines, f.text)) for f in kept if REMOVED not in f.text]
    kept = [f if f.kind in ("problem", "found", "ticket") or '"' in f.text else f._replace(text=_about_caller(f.text)) for f in kept]
    name = first_name(lines, next((a.caller for a in answers if a.caller), ""))
    kept = [_whose(lines, f) for f in kept]
    names = frozenset(_learn_names(lines))
    sure = [f for f in kept if f.sure]
    rest = [f for f in kept if not f.sure and not (f.kind in ("did", "caller did") and _stem(_first(f.text)) in _HARMLESS)][:6]
    group = {"problem": 0, "ticket": 2, "advice": 3, "open": 4}  # the order of the call within each
    place = lambda f: (group.get(f.kind, 1), f.proof[0], max(0, lines[f.proof[0] - 1][1].find(f.proof[1].removesuffix(" ...")) if f.proof[0] else 0))
    sure, rest = (sorted(part, key=place) for part in (sure, rest))
    several = _topics(lines, [f for a in answers for f in a.facts if f.kind == "problem"])
    email = email_from(lines, sure, names, several) if email_due(lines, sure, answers[-1].solved, several) else ""
    notes, unsure = ([Note(t, *f.proof) for t, f in zip(notes_from(part, names), part)] for part in (sure, rest))
    if not email and any(f.kind in ("did", "caller did") for f in kept) and not _handed_over(lines):  # never silently
        unsure = [*unsure, Note("No e-mail was drafted: " + ("the call had more than one problem, and it is not certain which are solved." if several > 1 else "it is not certain from the call that the problem is solved."), 0, "")]
    return Draft(notes, name, email, unsure)


_AWAY = re.compile(r"\b(assign\w*|escalat\w*|transfer\w*|sen(?:d|t|ding) (?:this|it|you|that)(?: over| on)?)\b[^.?!]*\b(to|over to) (?:the |our |a |your )?[\w ]*?(team|department|group|extension|them|colleague|vendor|facilities|payroll|hr)\b", re.I)


def _handed_over(lines: list[Line]) -> tuple[int, str] | None:
    """The line and the words with which the matter went to somebody else, if nothing was confirmed after that."""
    at, said = max(((n, x) for n, (side, t) in enumerate(lines) if side == "me" for x in _sentences(t)
                    if _AWAY.search(x) and not x.endswith("?") and not re.search(r"\b(also|copy|note)\b", x, re.I)), default=(None, ""), key=lambda found: found[0])
    confirmed = at is not None and any(side == "caller" and re.search(r"\b(it works|works now|working|came out|it's back|i'm in|that did it|fixed)\b", t, re.I) for side, t in lines[at + 1:])
    return None if at is None or confirmed else (at + 1, said)


def email_due(lines: list[Line], facts: list[Fact], solved: str, several: int = 1) -> bool:
    """Something was finished during the call and somebody heard that it works. With `several` problems, sure
    or not, "it works" says too much and something exact must have been said."""
    if _handed_over(lines) or any(side == "me" and re.search(r"\b(call|ring|phone) you (right )?back\b", t, re.I) for side, t in lines[-4:]):
        return False
    done = [f for f in facts if f.kind in ("did", "caller did") and _stem(_first(f.text)) not in _SMALL]
    cause = any(f.kind == "cause" for f in facts)
    good = [f for f in facts if f.kind == "result" and _GOOD_NOTE.search(f.text) and not _BAD_NOTE.search(f.text)]
    problems = sum(f.kind == "problem" for f in facts)
    first = next((f for f in facts if f.kind == "problem"), None)
    return bool(problems and ((done or cause) and good or several <= 1 and first and _good_end(lines) > first.proof[0]))


def draft(lines: list[tuple[str, str]], me: str, caller: str, ask: Callable[[list[dict], int, float], str], asked: bool = False) -> Draft:
    """`lines` are (label, text), `me` is the technician's label. `ask(messages, most tokens, repeat penalty)`
    asks the model. Nothing comes back when it was not a support call, unless somebody `asked` for the notes."""
    clean = hide_secrets([("me" if side == me else "caller", " ".join(text.split())) for side, text in lines])
    if not (asked or is_technical(clean)):
        return NOTHING
    answers = []
    for part in pieces(clean):
        answer = parse(ask(messages(part), MAX_TOKENS, 1.0))
        if not answer.whole:  # it went round in circles: once more with a penalty on repeating, and the better of the two
            other = parse(ask(messages(part), MAX_TOKENS, AGAIN_PENALTY))
            answer = max(answer, other, key=lambda a: len(check(part, a.facts)[0]))
        answers.append(answer)
    if not any(a.facts for a in answers) and any(a.support for a in answers):
        raise ValueError("the model gave no facts")
    return finish(clean, answers, asked)
