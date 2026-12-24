"""Was there a voice at all?

A speech model given a breath or a bump sometimes answers "Okay." or "Thank you.". So an answer of a few
words is typed only if the voice detector that calls use heard somebody speak. It takes a few milliseconds,
and longer answers are never asked about.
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


def likely(audio: np.ndarray) -> float:
    """How sure the detector is, at its surest moment, that somebody speaks. 1.0 when it cannot tell."""
    from .callaudio import FRAME

    detector = _load()
    if not detector:
        return 1.0
    size = -(-(audio.size + FRAME) // FRAME) * FRAME  # it needs a moment of quiet to start and to end with
    padded = np.zeros(size + 2 * FRAME, np.float32)
    padded[2 * FRAME: 2 * FRAME + audio.size] = audio
    return float(detector(padded).max())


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
