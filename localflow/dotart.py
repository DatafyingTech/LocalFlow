"""What the dot looks like: a dark, softly lit face with one luminous mark that changes shape.

Shape and movement say what is happening, colour supports them, so no two states can be confused without
colour either. Every shape is a distance field in pixels at 100% scaling (negative inside), which gives
smooth edges at any scale, and a glow that follows from the distance to whatever shines. Marks are made
of the same number of strokes, so any mark can melt into any other.
"""
from __future__ import annotations

from functools import lru_cache
from math import ceil, cos, pi, radians, sin, tau
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SIZE = 26.0  # diameter of the dot
CELL = 25.0  # from the middle of the dot to the first button, and from button to button
MARGIN = 6.0  # room for the shadow
MAX_ITEMS = 3
MORPH_S = 0.18  # one mark melting into the next
FLASH_S = 0.45  # the tick arrives bright and settles
ALERT_S = 1.4  # two slow pulses when something went wrong
STROKES = 30  # per mark; divides into 1, 3 and 5 equal parts


def _rgb(code: str) -> np.ndarray:
    return np.array([int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


FACE_TOP, FACE_BOTTOM = _rgb("#2d3746"), _rgb("#171e2a")
WHITE, INK, HOT = _rgb("#ffffff"), _rgb("#e3e9f1"), _rgb("#ffe9d6")
CALL = _rgb("#ff4c45")
COLOURS = {
    "loading": _rgb("#5aa7ff"), "idle": _rgb("#c6d1df"), "listening": _rgb("#ff5a52"), "handsfree": _rgb("#ff9838"),
    "processing": _rgb("#62adff"), "done": _rgb("#35d97f"), "error": _rgb("#ff6058"), "paused": _rgb("#8792a3"),
}


# ---------------------------------------------------------------- marks: rows of (x0, y0, x1, y1, r0, r1)
def _path(points, width) -> np.ndarray:
    p = np.asarray(points, float)
    r = np.broadcast_to(np.asarray(width, float) / 2, len(p))
    return np.column_stack([p[:-1], p[1:], r[:-1], r[1:]])


def _line(a, b, n: int, width) -> np.ndarray:
    return _path(np.linspace(a, b, n + 1), width)


def _dots(centres, width: float, strokes: int = STROKES) -> np.ndarray:
    return np.array([(x, y, x, y, width / 2, width / 2) for x, y in centres for _ in range(strokes // len(centres))])


def _bars(heights: Sequence[float], level: float, t: float, strokes: int) -> np.ndarray:
    """Voice bars: a slow ripple in silence, tall and uneven while someone speaks."""
    bars, middle = [], len(heights) // 2
    for i, full in enumerate(heights):
        calm = 2 + 0.3 * full + 1.3 * sin(4.5 * t - 1.2 * i)
        speech = full * (0.7 + 0.3 * sin((9 + 5 * i % 7) * t + 2.4 * i))
        half = max(1.0, (calm + max(0.0, speech - calm) * level) / 2) - 1
        x = 4 * (i - middle)
        bars.append(_line((x, -half), (x, half), strokes // len(heights), 2))
    return np.vstack(bars)


def _moon(big: float, small: float, dx: float, dy: float) -> np.ndarray:
    """A big circle minus a small one: strokes along the line halfway between the two edges."""
    d, total = np.hypot(dx, dy), big + small
    tip = np.arccos(np.clip((total - (total ** 2 - d ** 2) / (2 * big)) / d, -1, 1))
    a = np.linspace(tip, tau - tip, STROKES + 1)
    r = (total ** 2 - d ** 2) / (2 * (total - d * np.cos(a)))
    a += np.arctan2(dy, dx)
    return _path(np.column_stack([r * np.cos(a), r * np.sin(a)])[::-1], 2 * (big - r)[::-1])


DOT = _dots([(0, 0)], 6.4)
TICK = np.vstack([_line((-4.9, 0.5), (-1.5, 3.9), 10, 2.3), _line((-1.5, 3.9), (5.0, -3.5), 20, 2.3)])
ALERT = np.vstack([_line((0, -5.1), (0, 0.9), 20, np.linspace(3.6, 2.8, 21)), _dots([(0, 5.1)], 3.5)[:10]])
PEN = np.array([(6.4, -2.6, 2.1, 1.5, 1.25, 1.25), (2.1, 1.5, 0.4, 3.2, 1.25, 0.4)])
MOON = _moon(6.2, 5.1, 2.9, -2.5) + (0.5, -0.3, 0.5, -0.3, 0, 0)


def _mark(state: str, level: float, t: float, morphing: bool) -> np.ndarray:
    """All strokes are needed to melt one mark into another; a few draw the same picture faster."""
    if state == "listening":
        return _bars((8, 13, 17, 12, 7), level, t, STROKES if morphing else 5)
    if state == "handsfree":
        return _bars((8, 12, 7), level, t, STROKES if morphing else 3)
    if state == "processing":
        return _dots([(5.6 * i, 1 - 3 * max(0.0, sin(tau * (t / 0.8 - i * 0.16 - 0.1)))) for i in (-1, 0, 1)], 3.8,
                     STROKES if morphing else 3)
    if state == "loading":
        turn = 360 * t / 1.5 - 90
        return _path([(6.2 * cos(radians(a)), 6.2 * sin(radians(a))) for a in np.linspace(turn, turn + 110, STROKES + 1)],
                     np.linspace(1.2, 2.4, STROKES + 1))
    return {"done": TICK, "error": ALERT, "paused": MOON}.get(state, DOT)


def _distance(strokes: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Distance to the nearest of the round strokes."""
    s = strokes.astype(np.float32)[:, :, None, None]
    dx, dy = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]
    px, py = x - s[:, 0], y - s[:, 1]
    k = np.clip((px * dx + py * dy) / np.maximum(dx * dx + dy * dy, 1e-6), 0, 1)
    return (np.sqrt((px - k * dx) ** 2 + (py - k * dy) ** 2) - s[:, 4] - k * (s[:, 5] - s[:, 4])).min(0)


# ---------------------------------------------------------------- buttons
def _box(x, y, half_w: float, half_h: float, corner: float):
    qx, qy = np.abs(x) - half_w + corner, np.abs(y) - half_h + corner
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - corner


def _bar(x, y, x0: float, x1: float, at: float, width: float):
    return np.hypot(x - np.clip(x, x0, x1), y - at) - width / 2


def _headphones(x, y):
    ax, y = np.abs(x), y + 0.4
    band = np.where(y < 0, np.abs(np.hypot(x, y) - 6.0), np.hypot(ax - 6.0, np.maximum(y - 2, 0))) - 0.8
    return np.minimum(band, _box(ax - 5.0, y - 3.4, 1.8, 2.9, 1.5))


def _transcript(x, y):
    page = np.abs(np.maximum(_box(x, y, 4.5, 5.5, 1.5), (x - y - 6.6) * 0.7071)) - 0.7  # one corner cut off
    return np.minimum(page, np.minimum(_bar(x, y, -1.6, 1.6, 0.5, 1.2), _bar(x, y, -1.6, 0.4, 2.5, 1.2)))


def _notes(x, y, t: float = 0.0):
    """A notepad with a pen across its corner. The pen writes while `t` runs."""
    pad = np.abs(_box(x + 1.5, y - 1.0, 4.0, 4.5, 1.4)) - 0.7
    for ring in (-3.5, -1.5, 0.5):
        pad = np.minimum(pad, _box(x - ring, y + 4.0, 0.65, 2.0, 0.65))
    pen = _distance(PEN, x - 1.1 * sin(7 * t), y - 0.3 * sin(17 * t))
    return np.minimum(np.maximum(pad, 1.2 - pen), pen)  # with a gap around the pen


def _stop(x, y):
    return _box(x, y, 4.0, 4.0, 1.4)


def _captions(x, y):
    frame = np.abs(_box(x, y, 6.5, 5.5, 2.4)) - 0.7
    return np.minimum(frame, np.minimum(_bar(x, y, -3.0, 3.0, 0.5, 1.2), _bar(x, y, -1.5, 1.5, 2.5, 1.2)))


def _captions_off(x, y):
    slash = np.abs(x - y) * 0.7071
    slash = np.maximum(slash, np.abs(x + y) * 0.7071 - 9.0)
    return np.minimum(np.maximum(_captions(x, y), 2.0 - slash), slash - 0.75)


ICONS = {"headphones": _headphones, "transcript": _transcript, "stop": _stop, "captions": _captions,
         "captions_off": _captions_off, "notes": _notes, "notes_new": _notes, "notes_busy": _notes, "notes_setup": _notes}
WAITING = ("notes_busy", "notes_setup")  # faint and moving: something is being made


HINTS = {"headphones": "Caption this call", "transcript": "Open last transcript", "stop": "Stop captions",
         "captions": "Hide captions", "captions_off": "Show captions",
         "notes": "Open last notes", "notes_new": "Write call notes", "notes_busy": "Writing the notes",
         "notes_setup": "Setting up call notes"}
HINT_SIZE = (170, 32)  # room for the longest of them with its shadow


@lru_cache(maxsize=8)
def hint(name: str, scale: float) -> Image.Image:
    """The words for a button, for a pointer that rests on it. The same surface as the dot."""
    big = 4  # drawn larger and reduced, for smooth corners
    w, h = (round(side * scale) for side in HINT_SIZE)
    text = Image.new("L", (w, h))
    draw = ImageDraw.Draw(text)
    try:
        font = ImageFont.truetype("segoeui.ttf", round(12 * scale))
    except OSError:
        font = ImageFont.load_default(round(12 * scale))
    draw.text((w / 2, h / 2 - 0.5 * scale), HINTS[name], font=font, fill=235, anchor="mm")
    half = draw.textlength(HINTS[name], font=font) / 2 + 9 * scale
    x0, x1, y0, y1 = w / 2 - half, w / 2 + half, 4 * scale, h - 6 * scale

    def shape(grow: float) -> Image.Image:
        area = Image.new("L", (w * big, h * big))
        ImageDraw.Draw(area).rounded_rectangle(
            [round(v * big) for v in (x0 - grow, y0 - grow, x1 + grow, y1 + grow)], round((7 * scale + grow) * big), 255)
        return area.resize((w, h), Image.LANCZOS)

    picture = Image.new("RGBA", (w, h))
    for colour, alpha in (((0, 0, 0), shape(2 * scale).point(lambda v: v * 0.1)),
                          ((0, 0, 0), shape(1.0).point(lambda v: v * 0.35)), ((58, 69, 86), shape(0.0)),
                          ((31, 41, 55), shape(-1.0)), ((227, 233, 241), text)):
        layer = Image.new("RGBA", (w, h), (*colour, 0))
        layer.putalpha(alpha)
        picture.alpha_composite(layer)
    return picture


# ---------------------------------------------------------------- measures, in pixels on the screen
def ease(p: float) -> float:
    """How far it has moved after the part `p` of the time: a soft start, quick, and a long soft landing."""
    return 1 - (1 - p) ** 4 * (1 + 4 * p)


def reach(scale: float) -> tuple[int, int]:
    """Half the width and half the height of the picture. The dot is always exactly in its middle."""
    return ceil((SIZE / 2 + MAX_ITEMS * CELL + MARGIN) * scale), ceil((SIZE / 2 + MARGIN) * scale)


def width(items: int, scale: float) -> int:
    """From the middle of the dot to the far end of the open pill."""
    return ceil((SIZE / 2 + items * CELL) * scale)


def covers(dx: float, dy: float, items: int, side: str, scale: float, slack: float = 4.0) -> bool:
    """Whether a point, measured from the middle of the dot, is on the open pill or close to it."""
    along = dx if side == "right" else -dx
    along -= min(max(along, 0.0), items * CELL * scale)
    return along * along + dy * dy <= ((SIZE / 2 + slack) * scale) ** 2


def item_at(dx: float, dy: float, items: int, side: str, scale: float) -> int | None:
    """The button at a point measured from the middle of the dot."""
    if not covers(dx, dy, items, side, scale, slack=0.0):
        return None
    along = (dx if side == "right" else -dx) / (CELL * scale)
    return min(items - 1, int(along - 0.5)) if along >= 0.5 and items else None


# ---------------------------------------------------------------- light
def _smooth(low: float, high: float, v):
    v = np.clip((v - low) / (high - low), 0, 1)
    return v * v * (3 - 2 * v)


@lru_cache(maxsize=4)
def _grid(scale: float) -> tuple[np.ndarray, np.ndarray]:
    half_w, half_h = reach(scale)
    y, x = np.mgrid[-half_h:half_h, -half_w:half_w].astype(np.float32)
    return (x + 0.5) / scale, (y + 0.5) / scale


@lru_cache(maxsize=64)
def _face(run: float, call: float, side: str, scale: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Colour, alpha and coverage of the surface without anything on it, stretched by `run`. Read only."""
    x, y = _grid(scale)
    across = x - (np.clip(x, 0, run) if side == "right" else np.clip(x, -run, 0))
    d = np.hypot(across, y) - SIZE / 2
    cover = np.clip(0.5 - d * scale, 0, 1)
    up = np.clip(0.5 - y / SIZE, 0, 1)[..., None]
    rgb = FACE_BOTTOM + (FACE_TOP - FACE_BOTTOM) * up
    rgb = rgb * (1 - 0.24 * _smooth(13.0, 4.0, np.hypot(x, y)))[..., None]  # the mark sits in a shallow dish
    rgb = rgb + (WHITE - rgb) * np.clip(0.5 + (d + 1) * scale, 0, 1)[..., None] * (0.13 + 0.19 * up)  # rim
    if call:  # during a call the rim itself is lit
        glow = (0.24 * call * np.exp(np.minimum(d + 1.5, 0) / 1.3))[..., None]
        rgb = 1 - (1 - rgb) * (1 - glow * CALL)
        rgb = rgb + (CALL - rgb) * call * np.clip(0.5 + (d + 1.5) * scale, 0, 1)[..., None]
    shadow = 0.42 * _smooth(4.5, -4.5, np.hypot(across, y - 1.4) - SIZE / 2) ** 1.5
    under = np.maximum(shadow, 0.5 * np.clip(0.5 - (d - 0.8) * scale, 0, 1))  # and a dark hairline, for white pages
    alpha = cover + under * (1 - cover)
    rgb = rgb * (cover / np.maximum(alpha, 1e-6))[..., None]
    return rgb.astype(np.float32), alpha.astype(np.float32), cover.astype(np.float32)


def _shine(rgb, cover, d, colour, scale: float, bloom: float, spread: float = 2.4, hot: float = 0.0, power: float = 1.0):
    """Light up the shape with distance field `d`: its glow on the face first, then the shape itself."""
    spill = bloom * power * np.exp(-np.maximum(d, 0) / spread) * cover
    rgb[:] = 1 - (1 - rgb) * (1 - spill[..., None] * colour ** 1.7)  # spilled light is purer than its source
    if hot:
        colour = colour + (HOT - colour) * (hot * np.clip(-d / 3, 0, 1))[..., None]
    rgb[:] = rgb + (colour - rgb) * (np.clip(0.5 - d * scale, 0, 1) * power * cover)[..., None]


def _draw_mark(rgb, cover, x, y, state: str, before: str | None, ran: float, level: float, t: float, call: float,
               scale: float) -> None:
    morphing = bool(before) and before != state and t < MORPH_S
    strokes, colour = _mark(state, level, t, morphing), COLOURS.get(state, COLOURS["idle"])
    plate, track = float(state == "handsfree"), float(state == "loading")
    if morphing:
        k = 1 - (1 - t / MORPH_S) ** 3
        strokes = _mark(before, level, ran + t, morphing) * (1 - k) + strokes * k
        colour = COLOURS.get(before, COLOURS["idle"]) * (1 - k) + colour * k
        plate = (before == "handsfree") * (1 - k) ** 2 + plate * k
        track = (before == "loading") * (1 - k) + track * k
    if state in ("listening", "handsfree"):
        bloom = (0.2 + 0.22 * level) * (1 - 0.6 * call)  # in a call the bars must not melt into the red rim
    else:
        bloom = 0.0 if state == "paused" else 0.32
    if state == "done" and t < FLASH_S:
        flash = (1 - t / FLASH_S) ** 2
        colour, bloom = colour + (1 - colour) * 0.6 * flash, bloom + 0.4 * flash
    if state == "error" and t < ALERT_S:
        bloom += 0.4 * (0.5 - 0.5 * cos(2 * pi * t / (ALERT_S / 2)))
    if track:
        _shine(rgb, cover, np.abs(np.hypot(x, y) - 6.2) - 1.0, colour, scale, bloom=0.0, power=0.2 * track)
    if plate:  # hands-free is the one state that goes on by itself, so it is the most conspicuous
        orange = COLOURS["handsfree"]
        _shine(rgb, cover, np.hypot(x, y) - (9.0 - 1.2 * call) * plate, orange, scale, bloom=bloom, hot=0.22)
        colour, bloom = colour + (FACE_BOTTOM - colour) * plate, bloom * (1 - plate)
    _shine(rgb, cover, _distance(strokes, x, y), colour, scale, bloom=bloom)


def _draw_button(rgb, cover, x, y, name: str, glow: float, pressed: bool, shown: float, t: float,
                 scale: float) -> None:
    """The pointer lights the face softly from under the icon; a press turns that light up."""
    light = CALL if name == "stop" else INK
    if glow:
        pool = (0.42 if pressed else 0.2) * glow * shown * _smooth(12.5, 1, np.hypot(x, y)) * cover
        rgb[:] = 1 - (1 - rgb) * (1 - pool[..., None] * light ** 1.7)
    ink = INK + ((CALL if name == "stop" else WHITE) - INK) * glow
    size = 0.92 if pressed else 1.0 + 0.06 * glow
    waiting = name in WAITING
    d = ICONS[name](x / size, y / size, *((t,) if waiting else ()))
    strength = (0.45 if waiting else 0.78) + 0.22 * glow
    rgb[:] = rgb + (ink - rgb) * (np.clip(0.5 - d * size * scale, 0, 1) * shown * strength * cover)[..., None]


# ---------------------------------------------------------------- the picture
def moves(state: str, t: float) -> bool:
    """False once the picture of this state stays as it is, `t` seconds after the state began."""
    settled = {"done": FLASH_S, "error": ALERT_S}.get(state, MORPH_S)
    return state in ("loading", "listening", "handsfree", "processing") or t < settled + 0.05


def draw(state: str, t: float, *, before: str | None = None, ran: float = 0.0, level: float = 0.0, call: float = 0.0, expand: float = 0.0,
         items: Sequence[str] = (), glow: Sequence[float] = (), pressed: int | None = None, side: str = "right",
         scale: float = 1.0) -> Image.Image:
    """One frame, `2 * reach(scale)` pixels big with the dot in the middle.

    `t`: seconds since `state` began, `before`: the state it came from, `ran`: how long
    that one had lasted. `level`: loudness, 0 to 1. `call`: how far
    the call rim is lit. `expand`: how far the pill is open. `glow`: per button, how far the pointer has lit it.
    """
    run = round(expand, 2) * CELL * len(items)
    face, alpha, cover = _face(run, round(call, 2), side, scale)
    rgb = face.copy()
    x, y = _grid(scale)
    middle, tile = x.shape[1] // 2, ceil(SIZE / 2 * scale)
    light, edge = ceil((SIZE / 2 + 9) * scale) if run else tile, ceil(MARGIN * scale) - 1
    s = np.s_[edge:-edge, middle - light:middle + light]  # its light may reach along the pill
    _draw_mark(rgb[s], cover[s], x[s], y[s], state, before, ran, min(max(level, 0.0), 1.0), t, call, scale)
    way = 1 if side == "right" else -1
    for i, name in enumerate(items):
        shown = float(_smooth(0.55 * CELL, CELL, run - CELL * i))  # the end of the pill uncovers it
        if shown > 0:
            at = way * (round(CELL * (i + 1) * scale) / scale - 5 * (1 - shown))  # at rest on a whole pixel
            pixel = middle + int(at * scale)
            s = np.s_[edge:-edge, max(0, pixel - tile):pixel + tile]
            _draw_button(rgb[s], cover[s], x[s] - at, y[s], name, glow[i] if i < len(glow) else 0.0, pressed == i,
                         shown, t, scale)
    return Image.fromarray((np.clip(np.dstack((rgb, alpha)), 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")
