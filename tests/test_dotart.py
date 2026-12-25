"""The pictures of the dot: the same size and place always, no two states alike, nothing cut off."""
import itertools

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")

from localflow import dotart  # noqa: E402

STATES = list(dotart.COLOURS)
BUTTONS = ("headphones", "transcript", "notes")


def pixels(*args, **kwargs):
    return np.asarray(dotart.draw(*args, **kwargs)).astype(int)


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0])
@pytest.mark.parametrize("side", ["right", "left"])
def test_opening_leaves_the_dot_where_it_is_and_nothing_touches_the_edge(scale, side):
    half_w, half_h = dotart.reach(scale)
    closed, opened = (pixels("idle", 9.0, expand=e, items=BUTTONS, side=side, scale=scale) for e in (0.0, 1.0))
    assert closed.shape == opened.shape == (2 * half_h, 2 * half_w, 4)
    middle = np.s_[half_h - 4:half_h + 4, half_w - 4:half_w + 4]
    assert (closed[middle] == opened[middle]).all()
    away = half_w - int(30 * scale) if side == "right" else half_w + int(30 * scale)
    assert opened[half_h, away, 3] == 0  # it opens to one side only
    for picture in (closed, opened):
        for edge in (picture[0], picture[-1], picture[:, 0], picture[:, -1]):
            assert edge[:, 3].max() <= 8


def test_no_two_states_look_alike_without_colour():
    grey = {(s, c): pixels(s, 2.03, level=0.6, call=c)[..., :3].mean(axis=2) for s in STATES for c in (0.0, 1.0)}
    for a, b in itertools.combinations(grey, 2):
        assert (abs(grey[a] - grey[b]) > 25).sum() > 25, (a, b)


@pytest.mark.parametrize("state", STATES)
def test_a_state_that_does_not_move_stays_the_same_picture(state):
    before, after = (pixels(state, t, before="processing") for t in (3.0, 3.37))
    assert dotart.moves(state, 3.0) == (before != after).any()


@pytest.mark.parametrize("before, state", list(itertools.permutations(STATES, 2)))
def test_every_mark_can_become_every_other(before, state):
    assert (pixels(state, 0.05, before=before) != pixels(state, 9.0)).any()


@pytest.mark.parametrize("scale", [1.0, 1.5])
@pytest.mark.parametrize("name", list(dotart.ICONS))
def test_every_button_has_a_name_that_fits(name, scale):
    alpha = np.asarray(dotart.hint(name, scale))[..., 3]
    assert alpha.max() > 200 and not alpha[:, 0].any() and not alpha[:, -1].any()


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0])
def test_the_notepad_cannot_be_taken_for_the_transcript(scale):
    page, pad = (pixels("idle", 9.0, expand=1.0, items=(name,), scale=scale)[..., :3].mean(axis=2) for name in ("transcript", "notes"))
    differs = (abs(page - pad) > 40).sum() / scale ** 2
    assert differs > 40  # square pixels at 100% scaling; the whole page has about 60 lit ones


@pytest.mark.parametrize("name", list(dotart.ICONS))
def test_only_a_button_that_waits_moves(name):
    first, later = (pixels("idle", t, expand=1.0, items=(name,)) for t in (9.0, 9.2))
    assert (first != later).any() == (name in dotart.WAITING)


def test_the_opening_starts_and_ends_softly():
    steps = np.diff([dotart.ease(p) for p in np.linspace(0, 1, 11)])
    assert dotart.ease(0) == 0 and dotart.ease(1) == 1 and (steps > 0).all()
    assert steps[0] < steps[2] > steps[-1]


@pytest.mark.parametrize("name", list(dotart.ICONS))
def test_the_pointer_and_a_press_show_on_a_button(name):
    plain, lit, pressed = (pixels("idle", 9.0, expand=1.0, items=(name,), **k)
                           for k in ({}, {"glow": (1.0,)}, {"glow": (1.0,), "pressed": 0}))
    assert (plain != lit).any() and (lit != pressed).any()


@pytest.mark.parametrize("side, way", [("right", 1), ("left", -1)])
@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_the_buttons_are_where_they_are_drawn(side, way, scale):
    def item(dx, dy=0.0):
        return dotart.item_at(way * dx * scale, dy * scale, 2, side, scale)

    assert [item(dx) for dx in (0, 8, 25, 50, 61)] == [None, None, 0, 1, 1]
    assert dotart.item_at(way * 75 * scale, 0, dotart.MAX_ITEMS, side, scale) == 2
    assert item(25, 14) is None and item(70) is None and item(-25) is None
    assert dotart.covers(way * 50 * scale, 0, 2, side, scale) and not dotart.covers(-way * 25 * scale, 0, 2, side, scale)
