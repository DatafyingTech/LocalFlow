"""What the bubbles of the tour look like, and where they go: the surface of the dot, with a tail that points.

No window is needed for anything in here. Measures are in pixels at 100% scaling until `scale` is applied.
In texts, [Ctrl+Win] becomes keys and **words** become bold.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from math import ceil

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .dotart import WHITE, _box, _rgb, _smooth

WIDTH, PAD = 356, 20  # of the text, and around it
MARGIN = 26  # room for the shadow and the tail
CORNER = 13
TAIL, TAIL_HALF, LEAN = 13, 11, 14  # its length, half its base, and how far its tip may lean
GAP = 8  # between the tip and what it points at, with room for the ring around that
RING, RING_ROOM = 3.5, 14  # how far the ring is from what it surrounds, and the room for its light
EDGE = 8  # least distance from the edge of the screen
LINE = 21
FIELD_LINES, FIELD_PAD = 4, 8
FIELD_LINE = 20

TOP, BOTTOM = _rgb("#2b3544"), _rgb("#1a2230")
INK, SOFT = "#eef2f7", "#a9b4c4"
FIELD, FIELD_RIM, FIELD_LIT = "#121823", "#465266", "#5aa7ff"
BLUE, BLUE_LIT, GREY, GREY_LIT = "#2563eb", "#3b7bf6", "#3a4658", "#4b596e"
LINK, GOOD, BAD = "#8cc2ff", "#4ade80", "#fbb35c"
LIGHT = _rgb("#6cb4ff")
KEY, KEY_EDGE, KEY_RIM = "#414e62", "#0f1520", "#66758c"

Rect = tuple[int, int, int, int]  # left, top, right, bottom


@dataclass(frozen=True)
class Page:
    """What a bubble says, from top to bottom. The buttons are (name, label); the last one is the main one."""
    title: str
    text: str
    say: str = ""
    practice: bool = False  # a field to dictate into
    status: str = ""
    mood: str = ""  # of the status: "", "good" or "bad"
    link: str = ""  # something to click, below the text or the status
    rows: tuple[tuple[str, str], ...] = ()
    warning: str = ""
    note: str = ""
    count: str = ""
    buttons: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Spot:
    """Where a bubble goes on the screen: the body without its shadow, and the tail."""
    x: int
    y: int
    side: str = "above"  # of what it points at
    base: float = 60.0  # the middle of the tail on its edge of the body ...
    lean: float = 0.0  # ... and how far the tip is from there, both in pixels at 100%


@dataclass
class Layout:
    page: Page
    scale: float
    width: int
    height: int
    pieces: list = field(default_factory=list)
    hits: dict[str, Rect] = field(default_factory=dict)  # what can be clicked, measured from the body's corner
    practice: Rect | None = None


# ---------------------------------------------------------------- text
@lru_cache(maxsize=32)
def _font(size: float, bold: bool = False):
    for name in ("seguisb.ttf", "segoeuib.ttf") if bold else ("segoeui.ttf",):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def _words(text: str) -> list[list[tuple[str, str]]]:
    """Words of (kind, text) pieces that must stay together, such as keys and the comma after them."""
    words: list[list[tuple[str, str]]] = [[]]
    for part in re.split(r"(\*\*.+?\*\*|\[.+?\])", text):
        if part.startswith("[") and part.endswith("]"):
            for i, name in enumerate(part[1:-1].split("+")):
                words[-1] += [("gap", "")] * (i > 0) + [("key", name)]
            continue
        kind = "bold" if part.startswith("**") else "text"
        for i, word in enumerate(part.strip("*").split(" ") if kind == "bold" else part.split(" ")):
            if i:
                words.append([])
            if word:
                words[-1].append((kind, word))
    return [w for w in words if w]


class _Pen:
    def __init__(self, scale: float):
        self.scale = scale

    def px(self, n: float) -> int:
        return round(n * self.scale)

    def width(self, kind: str, text: str, size: float) -> float:
        if kind == "gap":
            return self.px(3)
        if kind == "key":
            glyph = 16 if text == "Win" else 0
            return max(self.px(22), _font(12 * self.scale, True).getlength(text) + self.px(12 + glyph))
        return _font(size * self.scale, kind == "bold").getlength(text)

    def wrap(self, text: str, size: float, width: float) -> list[tuple[list, float]]:
        """Lines of (kind, text, x), with the width of each."""
        space = _font(size * self.scale).getlength(" ")
        lines, x = [([], 0.0)], 0.0
        for word in _words(text):
            wide = sum(self.width(kind, t, size) for kind, t in word)
            if x and x + space + wide > width:
                lines.append(([], 0.0))
                x = 0.0
            elif x:
                x += space
            for kind, t in word:
                lines[-1][0].append((kind, t, x))
                x += self.width(kind, t, size)
            lines[-1] = (lines[-1][0], x)
        return lines


def lay_out(page: Page, scale: float) -> Layout:
    """How big the bubble is and where everything in it goes."""
    pen = _Pen(scale)
    px = pen.px
    left, right = px(PAD), px(PAD + WIDTH)
    out = Layout(page, scale, px(WIDTH + 2 * PAD), 0)
    y = px(PAD - 3)

    def text(words: str, colour: str, size: float = 14, line: float = LINE, x: int = left, gap: float = 0, bold: bool = False) -> None:
        nonlocal y
        for pieces, _ in pen.wrap(f"**{words}**" if bold else words, size, right - x):
            out.pieces += [(kind, t, x + dx, y + px(line) // 2, size, colour) for kind, t, dx in pieces]
            y += px(line)
        y += px(gap)

    text(page.title, INK, 18, 26, gap=5, bold=True)
    text(page.text, INK, gap=2)
    if page.say:
        text(page.say, INK, bold=True, gap=2)
    if page.practice:
        y += px(6)
        out.practice = (left, y, right, y + px(FIELD_LINES * FIELD_LINE + 2 * FIELD_PAD))
        out.hits["field"] = out.practice
        y = out.practice[3] + px(7)
        room = y + px(20)  # always there, so that nothing jumps when an answer comes
        said = pen.wrap(page.status, 13, right - left)
        if page.link:
            _link(out, pen, page.link, left + ceil(said[-1][1]) + px(6), y)
        text(page.status, {"good": GOOD, "bad": BAD}.get(page.mood, SOFT), 13, 20)
        y = max(y, room)
    if page.rows:
        y += px(6)
        wide = max(sum(pen.width(kind, t, 14) for word in _words(keys) for kind, t in word) + _font(14 * scale).getlength(" ") * (
            len(_words(keys)) - 1) for keys, _ in page.rows)
        for keys, says in page.rows:
            top = y
            text(keys, INK, line=25)
            y = top
            text(says, SOFT, 13.5, 25, x=left + ceil(wide) + px(12))
        y += px(2)
    if page.warning:
        y += px(6)
        top = y
        text(page.warning, INK, 13.5, 20, x=left + px(13))
        out.pieces.append(("bar", "", left, top + px(2), y - px(2), BAD))
        y += px(2)
    if page.note:
        y += px(5)
        text(page.note, SOFT, 13, 19)
    if page.link and not page.practice:
        y += px(5)
        _link(out, pen, page.link, left, y)
        y += px(19)

    y += px(13)
    high = px(30)
    at = right
    for i, (name, label) in enumerate(reversed(page.buttons)):
        plain = name == "skip"
        wide = ceil(_font(13.5 * scale, True).getlength(label)) + px(16 if plain else 28)
        out.hits[name] = (at - wide, y, at, y + high)
        out.pieces.append(("button", label, name, i == 0, 0, ""))
        at -= wide + px(6)
    if page.count:
        out.pieces.append(("text", page.count, left, y + high // 2, 13, SOFT))
    out.height = y + high + px(PAD - 3)
    return out


def _link(out: Layout, pen: _Pen, label: str, x: int, y: int) -> None:
    out.hits["link"] = (x, y, x + ceil(_font(13 * pen.scale, True).getlength(label)), y + pen.px(20))
    out.pieces.append(("link", label, x, y + pen.px(20) // 2, 13, LINK))


# ---------------------------------------------------------------- the place
def _overlap(a: Rect, b: Rect) -> int:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def place(width: int, height: int, target: Rect, keep: Rect, screen: Rect, scale: float,
          sides: tuple[str, ...] = ("above", "below", "right", "left")) -> Spot:
    """The first of `sides` where the bubble is on the `screen` and leaves `keep` free, pointing at `target`."""
    away, edge = round((GAP + TAIL) * scale), round(EDGE * scale)
    cx, cy = (target[0] + target[2]) / 2, (target[1] + target[3]) / 2
    # the screen without its edge; a dot in a corner or on the taskbar is outside of that
    left, top, right, bottom = screen[0] + edge, screen[1] + edge, screen[2] - edge - width, screen[3] - edge - height

    def at(side: str) -> tuple[float, int, int]:
        x, y = round(cx - width / 2), round(cy - height / 2)
        if side == "above":
            y = keep[1] - away - height
        elif side == "below":
            y = keep[3] + away
        elif side == "right":
            x = keep[2] + away
        else:
            x = keep[0] - away - width
        x, y = max(left, min(x, right)), max(top, min(y, bottom))
        return _overlap((x, y, x + width, y + height), keep), x, y

    side = min(sides, key=lambda s: at(s)[0])  # the first one with nothing in the way, or else the least
    _, x, y = at(side)
    length, along = (width, cx - x) if side in ("above", "below") else (height, cy - y)
    room = CORNER + TAIL_HALF + 1
    base = min(max(along / scale, room), length / scale - room)
    return Spot(x, y, side, base, min(max(along / scale - base, -LEAN), LEAN))


def tip(layout: Layout, spot: Spot) -> tuple[int, int]:
    """The point of the tail on the screen."""
    s, along = layout.scale, spot.base + spot.lean
    if spot.side in ("above", "below"):
        return round(spot.x + along * s), round(spot.y + layout.height + TAIL * s if spot.side == "above" else spot.y - TAIL * s)
    return round(spot.x + layout.width + TAIL * s if spot.side == "left" else spot.x - TAIL * s), round(spot.y + along * s)


# ---------------------------------------------------------------- the picture
def _triangle(x, y, a, b, c):
    """Distance to a triangle, negative inside."""
    d2, inside = np.inf, np.inf
    turn = np.sign((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
    for p, q in ((a, b), (b, c), (c, a)):
        ex, ey = q[0] - p[0], q[1] - p[1]
        px, py = x - p[0], y - p[1]
        k = np.clip((px * ex + py * ey) / (ex * ex + ey * ey), 0, 1)
        d2 = np.minimum(d2, (px - k * ex) ** 2 + (py - k * ey) ** 2)
        inside = np.minimum(inside, turn * (ex * py - ey * px))
    return -np.sign(inside) * np.sqrt(d2)


@lru_cache(maxsize=6)
def _surface(width: int, height: int, scale: float, side: str, base: float, lean: float) -> Image.Image:
    margin = round(MARGIN * scale)
    y, x = np.mgrid[-margin:height + margin, -margin:width + margin].astype(np.float32)
    w, h = width / scale, height / scale
    x, y = (x + 0.5) / scale, (y + 0.5) / scale
    body = _box(x - w / 2, y - h / 2, w / 2, h / 2, CORNER)
    at, over = (h if side == "above" else w), (-1 if side in ("below", "right") else 1)
    edge = 0.0 if over < 0 else at
    near, far = edge - 4 * over, edge + (TAIL - 1.5) * over  # the tip is round, so it starts further in
    points = (base - TAIL_HALF, near), (base + TAIL_HALF, near), (base + lean, far)
    if side in ("left", "right"):
        points = tuple((b, a) for a, b in points)
    tail = _triangle(x, y, *points) - 1.5
    k = np.clip(0.5 + 0.5 * (tail - body) / 5, 0, 1)  # the tail grows out of the body
    d = tail + (body - tail) * k - 5 * k * (1 - k)

    cover = np.clip(0.5 - d * scale, 0, 1)
    up = np.clip(1 - y / h, 0, 1)[..., None]
    rgb = BOTTOM + (TOP - BOTTOM) * up
    rgb = rgb + (WHITE - rgb) * np.clip(0.5 + (d + 1) * scale, 0, 1)[..., None] * (0.27 + 0.03 * up)
    soft = _box(x - w / 2, y - h / 2 - 6, w / 2, h / 2, CORNER)
    shadow = np.maximum(0.38 * _smooth(19, -9, soft) ** 1.6, 0.16 * _smooth(5, -2, d))
    shadow = np.maximum(shadow, 0.45 * np.clip(0.5 - (d - 0.8) * scale, 0, 1))  # a dark hairline, for white pages
    alpha = cover + shadow * (1 - cover)
    rgb = rgb * (cover / np.maximum(alpha, 1e-6))[..., None]
    return Image.fromarray((np.clip(np.dstack((rgb, alpha)), 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")


@lru_cache(maxsize=64)
def _rounded(width: int, height: int, corner: float) -> Image.Image:
    big = 4  # drawn larger and reduced, for smooth corners
    mask = Image.new("L", (width * big, height * big))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width * big - 1, height * big - 1), corner * big, 255)
    return mask.resize((width, height), Image.LANCZOS)


def _fill(picture: Image.Image, box: Rect, corner: float, colour: str) -> None:
    mask = _rounded(box[2] - box[0], box[3] - box[1], corner)
    picture.paste(Image.new("RGBA", mask.size, colour), box[:2], mask)


def _grown(box: Rect, by: int) -> Rect:
    return box[0] - by, box[1] - by, box[2] + by, box[3] + by


def _key(picture: Image.Image, draw: ImageDraw.ImageDraw, pen: _Pen, name: str, x: float, y: int) -> None:
    px, thin = pen.px, max(1, pen.px(1))
    x0, x1 = round(x), round(x + pen.width("key", name, 0))
    y0, y1 = y - px(10), y + px(10)
    _fill(picture, (x0, y0 + thin, x1, y1 + thin), px(5), KEY_EDGE)
    _fill(picture, (x0, y0, x1, y1), px(5), KEY_RIM)
    _fill(picture, (x0 + thin, y0 + thin, x1 - thin, y1), px(4), KEY)
    middle = (x0 + x1) / 2
    if name == "Win":  # the sign on the key itself says more than its name
        side, gap = max(3, px(4.5)), thin
        left, top = x0 + px(6), y - side - gap // 2
        for col in (0, 1):
            for row in (0, 1):
                a, b = left + col * (side + gap), top + row * (side + gap)
                draw.rectangle((a, b, a + side - 1, b + side - 1), fill=INK)
        middle += px(8)
    draw.text((middle, y - 0.5 * pen.scale), name, font=_font(12 * pen.scale, True), fill=INK, anchor="mm")


def draw(layout: Layout, spot: Spot, *, lit: str = "", focus: str = "", in_field: bool = False) -> Image.Image:
    """The bubble with its shadow, MARGIN bigger than its body on every side. `lit`: what the pointer is on,
    `focus`: what the keyboard is on."""
    pen, page = _Pen(layout.scale), layout.page
    px, thin = pen.px, max(1, pen.px(1))
    margin = px(MARGIN)
    picture = _surface(layout.width, layout.height, layout.scale, spot.side, round(spot.base, 1), round(spot.lean, 1)).copy()
    pencil = ImageDraw.Draw(picture)

    def box(name: str) -> Rect:
        return tuple(v + margin for v in layout.hits[name])

    if layout.practice:
        _fill(picture, box("field"), px(7), FIELD_LIT if in_field else FIELD_RIM)
        _fill(picture, _grown(box("field"), -thin), px(6), FIELD)
    for piece in layout.pieces:
        kind, text = piece[0], piece[1]
        if kind == "bar":
            _, _, x, top, bottom, colour = piece
            _fill(picture, (x + margin, top + margin, x + margin + px(3), bottom + margin), 1.5 * layout.scale, colour)
        elif kind == "key":
            _key(picture, pencil, pen, text, piece[2] + margin, piece[3] + margin)
        elif kind == "gap":
            continue
        elif kind == "button":
            name, main = piece[2], piece[3]
            here = box(name)
            if focus == name:
                _fill(picture, _grown(here, px(3)), px(9), LINK)
                _fill(picture, _grown(here, px(1.5)), px(8), "#1f2836")
            if main or name != "skip" or focus == name:
                _fill(picture, here, px(7), (BLUE_LIT if lit == name else BLUE) if main else GREY_LIT if lit == name else GREY)
            pencil.text(((here[0] + here[2]) / 2, (here[1] + here[3]) / 2 - 0.5 * layout.scale), text, font=_font(13.5 * layout.scale, True),
                        fill="white" if main else SOFT if name == "skip" and lit != name else INK, anchor="mm")
        else:
            _, _, x, y, size, colour = piece
            if kind == "link":
                here = box("link")
                if focus == "link":
                    _fill(picture, _grown(here, px(3)), px(5), LINK)
                    _fill(picture, _grown(here, px(1.5)), px(4), "#1f2836")
                pencil.line((here[0], here[3] - px(2), here[2], here[3] - px(2)), fill=INK if lit == "link" else LINK, width=thin)
                colour = INK if lit == "link" else colour
            pencil.text((x + margin, y + margin), text, font=_font(size * layout.scale, kind in ("bold", "link")), fill=colour, anchor="lm")
    return picture


def ring(width: int, height: int, corner: float, scale: float, pulse: float = 0.0) -> Image.Image:
    """A line of light around something of that size, RING_ROOM bigger on every side. `pulse`, 0 to 1: how far
    it has swollen."""
    room = round(RING_ROOM * scale)
    y, x = np.mgrid[-room:height + room, -room:width + room].astype(np.float32)
    w, h = width / scale, height / scale
    d = np.abs(_box((x + 0.5) / scale - w / 2, (y + 0.5) / scale - h / 2, w / 2, h / 2, corner) - RING - 2.5 * pulse)
    line = np.clip(0.5 - (d - 0.8) * scale, 0, 1)
    glow = (0.3 + 0.35 * pulse) * np.exp(-d / (1.8 + 0.8 * pulse)) * _smooth(8, 4, d)
    colour = LIGHT + (WHITE - LIGHT) * 0.35 * pulse
    alpha = np.maximum(0.85 * line, glow)[..., None]
    return Image.fromarray((np.dstack((np.broadcast_to(colour, (*d.shape, 3)), alpha)) * 255 + 0.5).astype(np.uint8), "RGBA")


def corner(layout: Layout, spot: Spot) -> tuple[int, int]:
    """Where the picture goes on the screen."""
    margin = round(MARGIN * layout.scale)
    return spot.x - margin, spot.y - margin
