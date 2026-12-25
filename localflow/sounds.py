"""The short sounds of the dot: soft notes made here, at a volume of their own.

Windows' own beep cannot be turned down, so these are little waves with a gentle start and end. They
also appear in the Windows volume mixer, under LocalFlow's Python.
"""
from __future__ import annotations

import io
import logging
import math
import struct
import threading
import wave
from functools import lru_cache

log = logging.getLogger("localflow.sounds")

RATE = 44100
VOLUMES = (("Quiet", 20), ("Medium", 40), ("Loud", 80))
DEFAULT = 40
# sound -> notes: (frequency in Hz, length in s)
NOTES = {
    "start": ((784, 0.09),),
    "stop": ((587, 0.09),),
    "handsfree": ((784, 0.07), (1047, 0.12)),
    "handsfree_off": ((1047, 0.07), (784, 0.12)),
    "error": ((294, 0.16), (247, 0.2)),
    "cancel": ((440, 0.1),),
}


def volume(ui_cfg: dict) -> int:
    """0 to 100. `ui.sounds: false` is silence."""
    if not ui_cfg.get("sounds", True):
        return 0
    try:
        return min(100, max(0, int(ui_cfg.get("sound_volume", DEFAULT))))
    except (TypeError, ValueError):
        return DEFAULT


@lru_cache(maxsize=32)
def tone(kind: str, level: int) -> bytes:
    """A .wav with the notes of a sound."""
    peak = 0.42 * (level / 100) ** 1.6  # equal steps for the ear
    samples: list[int] = []
    for hertz, seconds in NOTES[kind]:
        n = int(seconds * RATE)
        for i in range(n):
            rise, fall = min(1.0, i / (0.006 * RATE)), math.cos(math.pi / 2 * i / n) ** 2
            wave_ = math.sin(2 * math.pi * hertz * i / RATE) + 0.15 * math.sin(4 * math.pi * hertz * i / RATE)
            samples.append(round(32767 / 1.15 * peak * rise * fall * wave_))
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return out.getvalue()


def play(kind: str, level: int) -> None:
    """Play a sound without waiting for it. Level 0 is silence."""
    if level <= 0 or kind not in NOTES:
        return

    def _play() -> None:
        try:
            import winsound

            winsound.PlaySound(tone(kind, level), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except Exception as e:  # noqa: BLE001 - no sound device, or not on Windows
            log.debug("sound: %s", e)

    threading.Thread(target=_play, name="sound", daemon=True).start()
