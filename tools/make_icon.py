"""Draw the icon again after a change to localflow/iconart.py: python -m tools.make_icon

It makes localflow/localflow.ico for the shortcuts and Explorer's menu, and the picture in the README.
"""
from __future__ import annotations

import io
import struct
from pathlib import Path

from localflow.iconart import app_icon

ROOT = Path(__file__).resolve().parent.parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def ico() -> bytes:
    """Every size as it was drawn. Pillow would take only one and shrink it."""
    pictures = []
    for size in SIZES:
        png = io.BytesIO()
        app_icon(size).save(png, "PNG", optimize=True)
        pictures.append(png.getvalue())
    head, at = struct.pack("<HHH", 0, 1, len(SIZES)), 6 + 16 * len(SIZES)
    for size, png in zip(SIZES, pictures):
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), at)
        at += len(png)
    return head + b"".join(pictures)


if __name__ == "__main__":
    (ROOT / "localflow" / "localflow.ico").write_bytes(ico())
    app_icon(256).save(ROOT / "docs" / "images" / "icon.png", optimize=True)
