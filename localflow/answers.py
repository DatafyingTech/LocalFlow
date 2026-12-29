"""What may be believed of a speech model's answer, and what to do when it cannot be right.

Needs only numpy: the phone app runs this file too (android/app/src/main/python).
"""
from __future__ import annotations

import re

import numpy as np

from .ahead import FRAME_S, Timed, levels, longest_quiet, pause_level

SILENT_PEAK = 1e-3  # what is quieter even after it was made louder is digital silence
MIN_S = 0.1
MIN_HALF_S = 1.0  # shorter pieces are not divided


class Unsure(Exception):
    """The model's answer cannot be right. It must not be typed."""


def too_much(text: str, seconds: float) -> bool:
    """More words than anybody says in that time (fast speech is 5 a second)."""
    return len(text.split()) > 6.5 * seconds + 6


def tidy(text: str) -> str:
    """It writes times as "4.30 p.m."."""
    return re.sub(r"\b(1[0-2]|0?[1-9])\.([0-5]\d)(?=\s*[ap]\.?m\b)", r"\1:\2", text.strip(), flags=re.IGNORECASE)


def together(halves: list[str], at: float) -> Timed:
    """The text of two halves, the second of which began `at` seconds later."""
    text = Timed(" ".join(h for h in halves if h))
    times = [getattr(h, "times", None) if h else [] for h in halves]
    text.times = None if None in times else [*times[0], *(t + at for t in times[1])]
    return text


def in_two(audio: np.ndarray, sr: int = 16000) -> int:
    """Where to divide a piece: in the longest pause of its middle half, or at its quietest place there."""
    lv = levels(audio, sr)
    first, last = lv.size // 4, lv.size - lv.size // 4
    a, b = longest_quiet(lv[first:last], pause_level(lv))
    middle = (a + b) / 2 if b > a else float(np.argmin(lv[first:last]))
    return int((first + middle) * FRAME_S * sr)
