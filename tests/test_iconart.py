"""The icon of the app and those of the tray."""
from __future__ import annotations

import sys

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")

from PIL import Image  # noqa: E402

from localflow import iconart, shortcuts  # noqa: E402

STATES = ("loading", "idle", "listening", "handsfree", "processing", "done", "error", "paused")
DARK, LIGHT = 0x20 / 255, 0xF3 / 255  # taskbars


def on(picture: Image.Image, back: float) -> np.ndarray:
    """Its brightness on a background, 0 to 1."""
    a = np.asarray(picture, np.float32) / 255
    return ((a[..., :3] * a[..., 3:] + back * (1 - a[..., 3:])) * (0.21, 0.72, 0.07)).sum(-1)


@pytest.mark.parametrize("size", [16, 20, 24, 28, 32, 36, 40, 48, 64, 96, 128, 256])
def test_every_size_is_drawn(size):
    for picture in [iconart.app_icon(size), *(iconart.tray_icon(s, size) for s in STATES)]:
        a = np.asarray(picture)
        assert picture.size == (size, size) and picture.mode == "RGBA"
        assert not a[0, 0, 3] and a[size // 2, size // 2, 3] == 255  # round corners, solid in the middle


@pytest.mark.parametrize("size", [16, 20, 24, 32])
def test_states_differ_without_colour(size):
    grey = [on(iconart.tray_icon(s, size), DARK) for s in STATES]
    for i, a in enumerate(grey):
        for b in grey[:i]:
            assert np.abs(a - b).mean() > 0.02


@pytest.mark.parametrize("back", [DARK, LIGHT])
@pytest.mark.parametrize("size", [16, 24, 32])
def test_the_edge_shows_on_any_taskbar(size, back):
    for picture in [iconart.app_icon(size), *(iconart.tray_icon(s, size) for s in STATES)]:
        column = on(picture, back)[:, size // 2]
        for edge in (column[:2], column[-2:]):
            assert np.abs(edge - back).max() > 0.12


def test_only_recording_and_errors_are_red():
    for state in STATES:
        r, g, b, _ = np.asarray(iconart.tray_icon(state, 16), int).reshape(-1, 4).T
        assert ((r > 180) & (g < 120) & (b < 120)).any() == (state in ("listening", "error"))


def test_the_icon_file_is_up_to_date():
    """After a change to iconart.py: python -m tools.make_icon"""
    with Image.open(shortcuts.ICON) as ico:
        for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
            ico.size = size, size
            ico.load()
            there, drawn = (np.asarray(p.convert("RGBA"), int) for p in (ico, iconart.app_icon(size)))
            assert there.shape == drawn.shape and np.abs(there - drawn).max() <= 2


@pytest.mark.skipif(sys.platform != "win32", reason="Windows icons")
def test_the_tray_gets_an_icon_that_fits(monkeypatch):
    ui = pytest.importorskip("localflow.ui")
    pytest.importorskip("pystray")
    monkeypatch.setattr(ui, "small_icon_size", lambda: 20)
    tray = ui.Tray(lambda: [])
    made = []
    monkeypatch.setattr(ui, "icon_handle", lambda p, real=ui.icon_handle: made.append(p.size) or real(p))
    tray.icon._assert_icon_handle()
    first = tray.icon._icon_handle
    tray.icon._assert_icon_handle()
    assert first and tray.icon._icon_handle == first and made == [(20, 20)]
    tray.icon._release_icon()
    monkeypatch.setattr(ui, "icon_handle", lambda p: 0)  # pystray's own way is still there
    tray.icon._assert_icon_handle()
    assert tray.icon._icon_handle
    tray.icon._release_icon()


def test_the_size_in_the_taskbar():
    assert 16 <= pytest.importorskip("localflow.ui").small_icon_size() <= 64
