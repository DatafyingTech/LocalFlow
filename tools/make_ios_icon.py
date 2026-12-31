"""Draws the icon of the iPhone app from the same tile and voice bars as the PC's (localflow/iconart.py).

iOS cuts the corners itself and wants one square picture without transparency for each look. Run from the repository's
folder: python -m tools.make_ios_icon
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image

from localflow.dotart import HOT, _box, _smooth
from localflow.iconart import EMBER, TILE_BOTTOM, TILE_TOP, VOICE, _cover, _lit, _mix, _pixels

SIZE = 1024
FOLDER = Path(__file__).parent.parent / "ios/App/Assets.xcassets/AppIcon.appiconset"


def icon(look: str) -> Image.Image:
    x, y = _pixels(SIZE)
    middle = SIZE / 2
    up = np.clip(1 - y / SIZE, 0, 1)
    rgb = TILE_BOTTOM + (TILE_TOP - TILE_BOTTOM) * (up ** 1.1)[..., None]
    rgb = rgb * (1 - 0.3 * _smooth(0.95, 0.25, np.hypot(x - middle, y - middle) / middle))[..., None]
    if look == "dark":
        rgb = rgb * 0.5
    wide, gap = 2 * round(SIZE * 0.044), round(SIZE * 0.056)
    heights = [2 * round(SIZE * h / 2) for h in (0.27, 0.49, 0.65, 0.44, 0.23)]
    left = (SIZE - len(heights) * wide - (len(heights) - 1) * gap) // 2
    bars = np.min([_box(x - left - i * (wide + gap) - wide / 2, y - middle, wide / 2, h / 2, wide / 2) for i, h in enumerate(heights)], axis=0)
    if look == "tinted":  # iOS colours the light parts itself
        rgb = _mix(np.zeros((SIZE, SIZE, 3)), np.ones(3), _cover(bars) * (0.75 + 0.25 * up))
    else:
        far = np.maximum(bars, 0) / SIZE
        rgb = _lit(rgb, EMBER, 0.22 * np.exp(-far / 0.1) + 0.34 * np.exp(-far / 0.026))
        light = VOICE + (HOT - VOICE) * 0.2 * (1 - np.clip((y - middle) / max(heights) + 0.5, 0, 1)[..., None]) ** 1.3
        light = _mix(light, HOT, 0.16 * np.clip(-bars / (wide / 2), 0, 1))
        rgb = _mix(rgb, light, _cover(bars))
    return Image.fromarray((np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")


def main() -> None:
    images = []
    for look in ("light", "dark", "tinted"):
        icon(look).save(FOLDER / f"{look}.png", optimize=True)
        entry = {"filename": f"{look}.png", "idiom": "universal", "platform": "ios", "size": f"{SIZE}x{SIZE}"}
        if look != "light":
            entry["appearances"] = [{"appearance": "luminosity", "value": look}]
        images.append(entry)
    (FOLDER / "Contents.json").write_text(json.dumps({"images": images, "info": {"author": "xcode", "version": 1}}, indent=2) + "\n", newline="\n")


if __name__ == "__main__":
    main()
