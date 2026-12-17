"""Cutting long audio into pieces the speech engine can take. Needs only numpy."""
from __future__ import annotations

import numpy as np


def split_on_pauses(audio: np.ndarray, sr: int = 16000, max_s: float = 30.0, min_s: float = 20.0) -> list[np.ndarray]:
    """Cut a long clip into pieces of at most `max_s`, each cut at the quietest 20 ms frame
    between `min_s` and `max_s` into the piece (a pause between words or sentences).

    Parakeet attends over the whole clip at once, so its GPU memory grows with the square of the
    length: a two-minute hands-free speech ran out of its 3 GB arena, failed again after an
    engine reload, and the whole speech was lost. Pieces of about half a minute stay well inside.
    """
    n_max, n_min = int(max_s * sr), int(min_s * sr)
    if max_s <= 0 or audio.size <= n_max:
        return [audio]
    frame = max(1, int(0.02 * sr))
    out: list[np.ndarray] = []
    start = 0
    while audio.size - start > n_max:
        win = audio[start + n_min : start + n_max]
        k = win.size // frame
        if k == 0:
            cut = start + n_max
        else:
            e = np.square(win[: k * frame].reshape(k, frame), dtype=np.float64).mean(axis=1)
            cut = start + n_min + int(np.argmin(e)) * frame + frame // 2
        out.append(audio[start:cut])
        start = cut
    out.append(audio[start:])
    return out
