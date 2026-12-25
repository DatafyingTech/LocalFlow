"""Was there a voice at all?

A speech model given a breath or a bump sometimes answers "Okay." or "Thank you.". So an answer of a few
words is typed only if the voice detector that calls use heard somebody speak. It takes a few milliseconds,
and longer answers are never asked about.

The other way round it tells where somebody spoke and the model wrote nothing (`unheard`).
"""
from __future__ import annotations

import logging
import re
import threading
from typing import Any

import numpy as np

log = logging.getLogger("localflow.voice")

FEW_WORDS = 3
LONGEST_S = 10.0
# How sure the detector must be. Of 2,273 real snippets of one or two words none was below 0.3, but of whispered
# ones 0.7 %; noises are mostly below 0.3. So only what the models are known to make up needs that much.
SURE, SURE_ENOUGH = 0.3, 0.15
MADE_UP = {*"yeah yes yep okay ok um uh mm hmm mhm huh ha ah oh wow so bye you thank thanks the".split()}
CLEAR = 0.5
FIRST_GAP_S, GAP_S = 0.6, 1.0  # so much speech may pass before the first piece of a word, and between two
RATE = 16000

_lock = threading.Lock()
_detector: Any = None


def _load() -> Any:
    """The detector, or False without one."""
    global _detector
    with _lock:
        if _detector is None:
            from . import callaudio

            found = callaudio.load_detector()
            _detector = False if found is callaudio.energy_detector else found  # loudness does not know a voice
        return _detector


def prepare() -> None:
    """Load it in the background, so that the first short dictation does not wait for it."""
    threading.Thread(target=_load, name="voice", daemon=True).start()


def _chances(audio: np.ndarray) -> np.ndarray | None:
    """How sure the detector is of a voice in each FRAME of the audio, and in one after it. None without a detector."""
    from .callaudio import FRAME

    detector = _load()
    if not detector:
        return None
    size = -(-(audio.size + FRAME) // FRAME) * FRAME  # it needs a moment of quiet to start and to end with
    padded = np.zeros(size + 2 * FRAME, np.float32)
    padded[2 * FRAME: 2 * FRAME + audio.size] = audio
    return np.asarray(detector(padded))


def likely(audio: np.ndarray) -> float:
    """How sure the detector is, at its surest moment, that somebody speaks. 1.0 when it cannot tell."""
    chances = _chances(audio)
    return 1.0 if chances is None else float(chances.max())


def unheard(audio: np.ndarray, times: list[float]) -> float:
    """The most seconds of speech in which none of the pieces of words at `times` begins, beyond what is usual.
    0.0 if there are none, or when nobody can tell. A clip without a long gap costs nothing."""
    from .callaudio import FRAME

    edges = [0.0, *times, audio.size / RATE]
    gaps = [(a, b, GAP_S if i else FIRST_GAP_S) for i, (a, b) in enumerate(zip(edges, edges[1:]))]
    if all(b - a <= usual for a, b, usual in gaps):
        return 0.0
    try:
        chances = _chances(audio)
    except Exception as e:  # noqa: BLE001
        log.warning("the voice detector failed (%s)", type(e).__name__)
        chances = None
    if chances is None:
        return 0.0
    spoken = chances[2:] > CLEAR
    return max(0.0, *(float(spoken[int(a * RATE / FRAME): int(b * RATE / FRAME)].sum()) * FRAME / RATE - usual
                      for a, b, usual in gaps))


def made_up(text: str, audio: np.ndarray) -> bool:
    """A few words from a recording in which nobody spoke. `audio` is float32, 16 kHz, made louder."""
    if len(text.split()) > FEW_WORDS or not 0 < audio.size <= LONGEST_S * RATE:
        return False
    typical = MADE_UP.issuperset(re.findall(r"[a-z]+", text.lower()))
    try:
        return likely(audio) < (SURE if typical else SURE_ENOUGH)
    except Exception as e:  # noqa: BLE001 - then the words are typed, as they were without this
        log.warning("the voice detector failed (%s)", type(e).__name__)
        return False
