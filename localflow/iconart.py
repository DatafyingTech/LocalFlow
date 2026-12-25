"""The icon of the app and the icons for the tray, in the colours and the light of the dot.

The app is a tile of the dot's material with glowing voice bars. The tray shows the dot itself, with the mark of its
state. Every size is laid out on whole pixels of its own: a big picture that is shrunk to 16 pixels is only a smudge.
After a change to `app_icon`, run `python -m tools.make_icon`.
"""
from __future__ import annotations

from math import cos, radians, sin

import numpy as np
from PIL import Image

from .dotart import COLOURS, FACE_BOTTOM, FACE_TOP, HOT, INK, WHITE, _box, _distance, _dots, _line, _path, _rgb, _shine, _smooth

VOICE, EMBER = COLOURS["listening"], _rgb("#ff3b30")  # the bars, and the light they throw
TILE_TOP, TILE_BOTTOM = _rgb("#3c4a62"), _rgb("#1c2534")  # lighter than the dot, or it sinks into a dark Start menu
RIM_TOP, RIM_BOTTOM = _rgb("#b4c0d2"), _rgb("#8592a8")  # of the tray icons, for a dark taskbar

# size: (width of a bar, gap, heights)
APP = {
    16: (2, 2, (6, 12, 8)),  # five would be a smear
    20: (2, 1, (6, 12, 16, 10, 6)),
    24: (2, 2, (8, 14, 18, 12, 6)),
    32: (3, 2, (10, 18, 24, 16, 8)),
    40: (4, 2, (12, 22, 30, 20, 10)),
    48: (5, 3, (14, 26, 36, 24, 12)),
    64: (6, 4, (20, 36, 48, 32, 16)),
}
# size: (disc, width of a bar, gap, heights), all even or all odd, which centres them
TRAY = {
    16: (16, 2, 1, (4, 8, 12, 8, 4)),
    20: (20, 2, 1, (6, 10, 14, 10, 6)),
    24: (24, 2, 2, (8, 14, 18, 12, 6)),
    32: (31, 3, 2, (9, 15, 21, 15, 9)),
    40: (40, 4, 2, (12, 20, 26, 18, 10)),
}


def _pixels(size: int) -> tuple[np.ndarray, np.ndarray]:
    y, x = np.mgrid[:size, :size].astype(np.float32) + 0.5
    return x, y


def _cover(d):
    return np.clip(0.5 - d, 0, 1)


def _mix(rgb, colour, part):
    return rgb + (colour - rgb) * part[..., None]


def _lit(rgb, colour, light):
    return 1 - (1 - rgb) * (1 - light[..., None] * colour ** 1.7)


def _picture(rgb, alpha) -> Image.Image:
    return Image.fromarray((np.clip(np.dstack((rgb, alpha)), 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")


# ---------------------------------------------------------------- the app
def _tile(x, y, half: float):
    """A box whose corners bend in gradually, like the other icons of Windows 11."""
    corner, power = half * 0.5, 2.5
    qx, qy = np.abs(x) - half + corner, np.abs(y) - half + corner
    return (np.maximum(qx, 0) ** power + np.maximum(qy, 0) ** power) ** (1 / power) + np.minimum(np.maximum(qx, qy), 0) - corner


def app_icon(size: int) -> Image.Image:
    x, y = _pixels(size)
    large, middle, margin = size >= 48, size / 2, size // 64 if size > 64 else 0
    half = middle - margin
    d = _tile(x - middle, y - middle, half)
    up = np.clip(1 - (y - margin) / (2 * half), 0, 1)
    rgb = TILE_BOTTOM + (TILE_TOP - TILE_BOTTOM) * (up ** 1.1)[..., None]
    rgb = rgb * (1 - 0.3 * _smooth(0.95, 0.25, np.hypot(x - middle, y - middle) / half))[..., None]  # a shallow dish

    wide, gap, heights = APP.get(size) or (2 * round(size * 0.047), round(size * 0.06),
                                           [2 * round(size * h / 2) for h in (0.3, 0.54, 0.72, 0.49, 0.25)])
    left = (size - len(heights) * wide - (len(heights) - 1) * gap) // 2
    bars = np.min([_box(x - left - i * (wide + gap) - wide / 2, y - middle, wide / 2, h / 2, wide / 2)
                   for i, h in enumerate(heights)], axis=0)
    far = np.maximum(bars, 0) / size
    rgb = _lit(rgb, EMBER, 0.22 * np.exp(-far / 0.1) + 0.34 * large * np.exp(-far / 0.026))

    line = max(1.0, size / 110)  # the edge catches the light
    rgb = _mix(rgb, WHITE, np.clip(0.5 + d + line, 0, 1) * (0.3 + 0.16 * up ** 2))
    if large:
        rgb = _mix(rgb, WHITE, 0.1 * up ** 3 * np.exp(np.minimum(d + line, 0) / (size * 0.03)))
        rgb = _lit(rgb, EMBER, 0.15 * (1 - up) ** 6 * np.exp(np.minimum(d + line, 0) / (size * 0.025)))
    light = VOICE + (HOT - VOICE) * 0.2 * (1 - np.clip((y - middle) / max(heights) + 0.5, 0, 1)[..., None]) ** 1.3
    if large:
        light = _mix(light, HOT, 0.16 * np.clip(-bars / (wide / 2), 0, 1))
    return _picture(_mix(rgb, light, _cover(bars)), _cover(d))


# ---------------------------------------------------------------- the tray
def _even(value: float, like: int) -> int:
    """The nearest whole number that is even or odd like `like`, at least 2."""
    return max(2, like % 2 + 2 * round((value - like % 2) / 2))


def _voice(wide: int, gap: int, heights) -> np.ndarray:
    middle = (len(heights) - 1) / 2
    return np.vstack([_line(((i - middle) * (wide + gap), (wide - h) / 2), ((i - middle) * (wide + gap), (h - wide) / 2), 1, wide)
                      for i, h in enumerate(heights)])


def _tray_layout(size: int):
    if size in TRAY:
        return TRAY[size]
    wide = max(2, round(0.092 * size))
    gap = max(1, round((0.7 * size - 5 * wide) / 4))
    disc = min(size, _even(0.99 * size, 5 * wide + 4 * gap))
    return disc, wide, gap, [_even(h * disc, disc) for h in (0.31, 0.51, 0.67, 0.47, 0.27)]


def tray_icon(state: str, size: int) -> Image.Image:
    disc, *bars = _tray_layout(size)
    k = disc / 16
    x, y = (v - (size - disc) // 2 - disc / 2 for v in _pixels(size))
    away = np.hypot(x, y)
    d, up = away - disc / 2, np.clip(0.5 - y / disc, 0, 1)[..., None]
    rgb = FACE_BOTTOM + (FACE_TOP - FACE_BOTTOM) * up
    rgb = rgb * (1 - 0.22 * _smooth(0.5 * disc, 0.15 * disc, away))[..., None]
    rim = (RIM_BOTTOM + (RIM_TOP - RIM_BOTTOM) * up) * (0.8 if state == "paused" else 1)
    rgb = _mix(rgb, rim, np.clip(0.5 + d + max(1.0, disc / 44), 0, 1)).astype(np.float32)
    inside = np.clip(-d - 0.5, 0, 1)
    colour, bloom, spread = COLOURS.get(state, COLOURS["idle"]), 0.26, 0.08 * disc

    if state == "listening":
        mark = _distance(_voice(*bars), x, y)
        bloom = 0.1 if bars[1] == 1 else bloom  # light would fill the narrow gaps
    elif state == "handsfree":  # dark bars on a lit plate
        plate, dark = _even(0.76 * disc, disc), (_even(0.1 * disc, disc), max(1, round(0.08 * disc)),
                                                 [_even(h * disc, disc) for h in (0.3, 0.5, 0.26)])
        if size == 24:
            plate, dark = 20, (4, 2, (8, 14, 8))
        _shine(rgb, inside, away - plate / 2, colour, 1.0, bloom=bloom, spread=spread)
        mark, colour, bloom = _distance(_voice(*dark), x, y), FACE_BOTTOM, 0.0
    elif state == "processing":
        wide, step, rise = (3, 5, 2) if size == 16 else (round(3 * k), round(4 * k), round(1.4 * k))
        aside = (wide - disc) % 2 / 2  # odd dots in an even disc: half a pixel off the middle, but sharp
        mark = _distance(_dots([(i * step - aside, aside - i * rise) for i in (-1, 0, 1)], wide + 0.4 * (wide == 3), 3), x, y)
    elif state == "loading":
        r, wide = 0.3 * disc, max(2.0, 0.14 * disc)
        _shine(rgb, inside, np.abs(away - r) - wide / 2, colour, 1.0, bloom=0.0, power=0.28)
        mark = _distance(_path([(r * cos(radians(a)), r * sin(radians(a))) for a in np.linspace(-90, 40, 13)], wide), x, y)
    elif state == "done":
        mark = _distance(_path([(-4 * k, 0.3 * k), (-1.3 * k, 3 * k), (4 * k, -2.9 * k)], max(2.2, 2 * k)), x, y)
    elif state == "error":
        wide, gap = _even(0.19 * disc, disc), max(1, round(0.07 * disc))
        tall = _even(0.7 * disc, disc)
        top, point = -tall / 2 + wide / 2, tall / 2 - wide / 2
        mark = _distance(np.vstack([_path([(0, top), (0, point - wide - gap)], wide), _dots([(0, point)], wide + 0.4 * (wide == 3), 1)]), x, y)
    elif state == "paused":
        mark = np.maximum(np.hypot(x + 0.3 * k, y - 0.3 * k) - 4.4 * k, 3.7 * k - np.hypot(x - 1.9 * k, y + 1.7 * k))
        colour, bloom = colour + (INK - colour) * 0.25, 0.0
    else:
        mark = away - _even(0.4 * disc, disc) / 2
    _shine(rgb, inside, mark, colour, 1.0, bloom=bloom, spread=spread)
    return _picture(rgb, _cover(d))
