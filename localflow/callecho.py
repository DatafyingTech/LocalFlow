"""Tells the caller's voice coming out of the speakers into the microphone from the user's own."""
from __future__ import annotations

import difflib
import re

import numpy as np

from .callaudio import Segment, Source

EARLY_S, LATE_S = 0.1, 0.4  # how far the microphone may be ahead of or behind the speakers
MIN_COMPARE_S = 1.0  # shorter speech has too little pattern to compare
# Two people talking at once reach 0.80 in about 4% of 1 s stretches and 1% of 2 s ones, so only long
# speech is echo on its sound alone. The rest has to repeat the caller's words too.
CERTAIN, CERTAIN_S, SUSPECT = 0.80, 2.0, 0.70
OVERLAP = 0.8  # share of a line's time that the caller must cover
MATCH, MATCH_SUSPECT = 0.8, 0.5  # share of its words that the caller must have said
MIN_WORDS = 3
OWN_RUN = 3  # this many words in a row that the caller did not say are the user's; fewer can be misheard echo
ALIKE = 0.6  # share of the letters
WORD = re.compile(r"[\w']+")


def similarity(mic: Source, other: Source, t0: float, t1: float) -> float:
    """Best correlation (-1 to 1) of the two loudness patterns over the plausible delays."""
    x = mic.loudness(t0, t1)
    y = other.loudness(t0 - LATE_S, t1 + EARLY_S)
    if x.size < 2 or y.size < x.size or x.std() < 1e-3:
        return -1.0
    windows = np.lib.stride_tricks.sliding_window_view(y, x.size)
    spread = windows.std(axis=1)
    windows, spread = windows[spread > 1e-3], spread[spread > 1e-3]
    if not spread.size:
        return -1.0
    x = x - x.mean()
    return float(((windows @ x) / (x.size * x.std() * spread)).max())


def score(mic: Source, others: list[Source], t0: float, t1: float) -> float:
    """How much the microphone sounded like one of `others`; -1 when it is too short to tell."""
    if t1 - t0 < MIN_COMPARE_S:
        return -1.0
    return max((similarity(mic, o, t0, t1) for o in others), default=-1.0)


def certain(seg: Segment) -> bool:
    """The microphone followed the loudness of the caller so closely that it heard the speakers. The
    user may still have said something on top of it."""
    return seg.echo >= CERTAIN and seg.t1 - seg.t0 >= CERTAIN_S


def own_words(seg: Segment, text: str, said: list[tuple[float, float, str]]) -> str:
    """The text of a microphone segment without its echo: all of it when it does not repeat the
    caller, otherwise the runs of OWN_RUN words or more that the caller did not say or nearly say.

    `said` holds (start, end, text) of the caller's lines, live text included.
    """
    found = list(WORD.finditer(text))
    mine = [m[0].lower() for m in found]
    echo = certain(seg)
    length = seg.t1 - seg.t0
    near = [(a, b, t) for a, b, t in said if b > seg.t0 - LATE_S and a < seg.t1 + EARLY_S]
    covered = sum(max(0.0, min(b, seg.t1) - max(a - EARLY_S, seg.t0)) for a, b, _ in near)
    if not mine or covered < OVERLAP * length:
        return "" if echo else text
    theirs = [m[0].lower() for _, _, t in sorted(near) for m in WORD.finditer(t)]
    blocks = difflib.SequenceMatcher(None, mine, theirs, autojunk=False).get_matching_blocks()
    share = sum(b.size for b in blocks) / len(mine)
    if not echo and ((len(mine) < MIN_WORDS and length >= MIN_COMPARE_S)
                     or share < (MATCH_SUSPECT if seg.echo >= SUSPECT else MATCH)):
        return text
    runs, at, their_at = [], 0, 0
    for b in blocks:
        if b.a - at >= OWN_RUN and not _alike(mine[at : b.a], theirs[their_at : b.b]):
            runs.append(text[found[at].start() : found[b.a].start() if b.a < len(found) else len(text)].strip())
        at, their_at = b.a + b.size, b.b + b.size
    return " ".join(runs)


def _alike(mine: list[str], theirs: list[str]) -> bool:
    """The words are spelled so much alike that one is a mishearing of the other."""
    return difflib.SequenceMatcher(None, "".join(mine), "".join(theirs), autojunk=False).ratio() >= ALIKE
