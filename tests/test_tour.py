"""The tour: what it says for which settings, where its bubbles go, when it starts, and what happens while it is open."""
import ctypes
import itertools
import sys
import time
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("Windows user interface", allow_module_level=True)
np = pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("pynput")
pytest.importorskip("sounddevice")
tk = pytest.importorskip("tkinter")

from localflow import config, dotart, tour, tourart, ui  # noqa: E402

from .test_call_ui import AWAY, at, built, button, foreground, only_this_thread_frees_tk, pump  # noqa: E402, F401
from .test_load_failure import app  # noqa: E402, F401 - a real App without hardware

SCALES = (1.0, 1.25, 1.5, 2.0)


@pytest.fixture(autouse=True)
def _with_notes(app):  # noqa: F811
    app.cfg["call"]["notes"] = "click"


def everything(page):
    return " ".join([page.title, page.text, page.say, page.status, page.warning, page.note, page.link, *(w for row in page.rows for w in row)])


def told(app):  # noqa: F811
    return " ".join(everything(tour.full_page(app, name)) for name in tour.steps(app))


# ---------------------------------------------------------------- the words
def test_every_step_is_short_and_numbered(app):  # noqa: F811
    names = tour.steps(app)
    pages = [tour.full_page(app, name) for name in names]
    assert [p.count for p in pages] == [f"{n} of {len(names)}" for n in range(1, len(names) + 1)]
    for p in pages:
        assert p.text.count(". ") <= 1 and len(p.text) < 140, p.text  # two short sentences
    assert [name for name, _ in pages[0].buttons] == ["skip", "next"] and [name for name, _ in pages[-1].buttons] == ["back", "next"]


def test_the_shortcuts_come_from_the_settings(app):  # noqa: F811
    assert all(k in told(app) for k in ("[Ctrl+Win]", "[Esc]", "[Shift+Alt+Z]"))
    app.cfg["hotkeys"].update(ptt=["f9"], cancel=["f10"], repaste=[], double_tap_toggle=False, handsfree=["control", "Space"])
    words = told(app)
    assert all(k in words for k in ("[F9]", "[F10]", "[Ctrl+Space]"))
    assert not any(k in words for k in ("Win]", "[Esc]", "Z]", "twice", "[]"))


def test_the_words_of_the_menu_are_the_ones_in_the_menu(app):  # noqa: F811
    labels = [it[1] for it in app.menu_spec() if it[0] != "sep"]
    pause = everything(tour.page(app, "pause"))
    assert "Pause LocalFlow (frees memory)" in labels and "**Pause LocalFlow (frees memory)**" in pause
    bonus = everything(tour.page(app, "bonus"))
    assert {"Sounds", "Auto-pause in fullscreen apps", "Phone setup"} <= set(labels)
    assert all(f"**{w}**" in bonus for w in ("Sounds", "Auto-pause in fullscreen apps", "Phone setup", "Transcribe with LocalFlow"))
    assert "**Show the tour**" in told(app) and "Show the tour" in labels
    app.paused = True
    assert "**Resume LocalFlow**" in everything(tour.page(app, "pause"))


def test_the_notes_are_part_of_it_only_when_they_are_switched_on(app):  # noqa: F811
    assert "notes" in tour.steps(app) and "of 8" in tour.full_page(app, "welcome").count
    app.cfg["call"]["notes"] = False
    assert "notes" not in tour.steps(app) and "of 7" in tour.full_page(app, "welcome").count
    assert "of 8" in tour.full_page(app, "notes").count  # switched off while the tour is there


def test_whoever_took_the_entry_for_files_out_is_told_how_to_get_it_back(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tour.explorer_menu, "status", lambda: "off")
    assert "Right-click a file to transcribe" in [it[1] for it in app.menu_spec() if it[0] == "check"]
    assert "**Right-click a file to transcribe**" in everything(tour.page(app, "bonus"))


def test_the_menu_is_pointed_at_where_the_step_says(app):  # noqa: F811
    at = {name: app.menu_spec()[tour._menu_entry(app, name)][1] for name in ("pause", "bonus")}
    assert at == {"pause": "Pause LocalFlow (frees memory)", "bonus": "Sounds"}
    app.paused = True
    assert tour._menu_entry(app, "pause") is None and tour._menu_entry(app, "calls") is None
    assert "**" not in tour.page(app, "bonus", in_menu=True).text


def test_consent_drafts_and_the_download_are_mentioned(app, monkeypatch):  # noqa: F811
    assert "consent" in tour.page(app, "calls").warning
    notes = everything(tour.page(app, "notes"))
    assert "Check the drafts" in notes and "asks before it downloads" in notes and "GB" in notes
    monkeypatch.setattr(type(app.notes_model), "ready", property(lambda self: True))
    assert "download" not in everything(tour.page(app, "notes"))


# ---------------------------------------------------------------- the pictures
@pytest.mark.parametrize("scale", SCALES)
def test_everything_fits_into_its_bubble(app, scale):  # noqa: F811
    for name in tour.steps(app):
        lay = tourart.lay_out(tour.full_page(app, name), scale)
        boxes = list(lay.hits.values())
        assert all(0 < left < right < lay.width and 0 < top < bottom < lay.height for left, top, right, bottom in boxes)
        assert not any(tourart._overlap(a, b) for a, b in itertools.combinations(boxes, 2))
        pen, edge = tourart._Pen(scale), lay.width - round(tourart.PAD * scale)
        for piece in lay.pieces:
            if piece[0] in ("text", "bold", "key"):
                kind, text, x, y, size, _ = piece
                assert x + pen.width(kind, text, size) <= edge + 1 and 0 < y < lay.height, piece


def test_the_picture_has_room_for_its_shadow_and_its_tail(app):  # noqa: F811
    lay = tourart.lay_out(tour.full_page(app, "ready"), 1.5)
    for side in ("above", "below", "left", "right"):
        picture = np.asarray(tourart.draw(lay, tourart.Spot(0, 0, side, 60.0, 5.0)))
        assert picture.shape == (lay.height + 2 * 39, lay.width + 2 * 39, 4)
        assert max(edge[:, 3].max() for edge in (picture[0], picture[-1], picture[:, 0], picture[:, -1])) <= 12


def test_the_pointer_and_the_keyboard_show(app):  # noqa: F811
    lay, spot = tourart.lay_out(tour.full_page(app, "pause"), 1.0), tourart.Spot(0, 0)
    pictures = [np.asarray(tourart.draw(lay, spot, **kw)) for kw in (
        {}, {"lit": "next"}, {"focus": "next"}, {"lit": "link"}, {"focus": "link"}, {"focus": "skip"}, {"lit": "back"})]
    assert all((a != b).any() for a, b in itertools.combinations(pictures, 2))


@pytest.mark.parametrize("scale", SCALES)
def test_the_ring_is_around_the_dot_and_not_on_it(scale):
    side, room = round(dotart.SIZE * scale), round(tourart.RING_ROOM * scale)
    for pulse in (0.0, 1.0):
        alpha = np.asarray(tourart.ring(side, side, dotart.SIZE / 2, scale, pulse))[..., 3]
        middle = alpha.shape[0] // 2
        assert alpha[middle].max() > 150 and alpha[middle, room + round(5 * scale):-room - round(5 * scale)].max() == 0
        assert max(alpha[0].max(), alpha[:, 0].max()) == 0


# ---------------------------------------------------------------- the place
SCREENS = {"plain": (0, 0, 1920, 1040), "small": (0, 0, 1366, 728), "taskbar on top": (0, 48, 1920, 1080), "taskbar left": (62, 0, 1920, 1080),
           "second, to the left": (-1280, 100, 0, 1084)}


@pytest.mark.parametrize("scale", SCALES)
@pytest.mark.parametrize("name", list(SCREENS))
def test_the_bubble_stays_on_the_screen_and_off_the_dot(app, name, scale):  # noqa: F811
    left, top, right, bottom = screen = SCREENS[name]
    if scale == 2.0 and bottom - top < 1000:
        pytest.skip("Windows does not offer that much on such a screen")
    r = round(dotart.SIZE / 2 * scale)
    for lay in [tourart.lay_out(tour.full_page(app, step), scale) for step in ("welcome", "longer", "notes")]:
        for px, py in itertools.product(np.linspace(left + r, right - r, 9).astype(int), np.linspace(top + r, bottom - r, 9).astype(int)):
            dot = (px - r, py - r, px + r, py + r)
            spot = tourart.place(lay.width, lay.height, dot, dot, screen, scale)
            body = (spot.x, spot.y, spot.x + lay.width, spot.y + lay.height)
            assert left <= body[0] and top <= body[1] and body[2] <= right and body[3] <= bottom, (px, py)
            assert not tourart._overlap(body, dot), (px, py)
            tip = tourart.tip(lay, spot)
            assert np.hypot(tip[0] - px, tip[1] - py) < r + 30 * scale, (px, py, spot)  # it points at the dot


@pytest.mark.parametrize("scale", SCALES)
def test_beside_a_menu_it_points_at_the_middle_of_the_entry(app, scale):  # noqa: F811
    lay = tourart.lay_out(tour.full_page(app, "pause", in_menu=True), scale)
    menu, entry = (900, 200, 1200, 1000), (900, 520, 1200, 542)
    for sides, side in ((("right", "left", "above", "below"), "right"), (("left", "right"), "left")):
        spot = tourart.place(lay.width, lay.height, entry, menu, (0, 0, 3000, 1040), scale, sides)
        assert spot.side == side and abs(tourart.tip(lay, spot)[1] - 531) <= 1


# ---------------------------------------------------------------- when it starts
@pytest.fixture
def new(app, monkeypatch):  # noqa: F811
    """An app on a new install that has just become ready."""
    monkeypatch.setattr(tour, "CALM_S", 0.01)
    monkeypatch.setattr(tour, "PATIENCE_S", 0.05)
    monkeypatch.setattr(tour.winfocus, "foreground", lambda: SimpleNamespace(fullscreen=app.in_game))
    app.in_game = False
    app.cfg_path.write_text(config.EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    app.cfg.clear()
    app.cfg.update(config.load(app.cfg_path))
    app.ready = True
    app.set_state("idle")
    return app


def offered(app, monkeypatch):  # noqa: F811
    """Whether the tour starts by itself when the app does."""
    app.pill.asked_for = None
    monkeypatch.setattr(tour.threading, "Thread", lambda target, **kw: SimpleNamespace(start=target))
    app.tour.offer()
    return app.pill.asked_for is not None


def switch(app):  # noqa: F811
    return config.load(app.cfg_path)["ui"]["show_tour"]


def test_only_a_new_install_has_the_switch_on():
    assert config.DEFAULTS["ui"]["show_tour"] is False
    assert config.merged({"ui": {"sounds": False}})["ui"]["show_tour"] is False  # a file from before the tour
    assert "\n  show_tour: true " in config.EXAMPLE_PATH.read_text(encoding="utf-8")


def test_closed_in_the_middle_it_comes_once_more_and_no_more(new, monkeypatch):
    assert offered(new, monkeypatch) and switch(new) == "again"
    assert "# ---" in new.cfg_path.read_text(encoding="utf-8")  # the comments stay
    assert offered(new, monkeypatch) and switch(new) is False
    assert not offered(new, monkeypatch)


def test_it_waits_for_a_quiet_moment(new, monkeypatch):
    new.in_game = True
    assert not offered(new, monkeypatch) and switch(new) is True
    new.in_game = False
    for state in ("listening", "processing", "paused", "error"):
        new.set_state(state)
        assert not offered(new, monkeypatch)
    new.set_state("idle")
    monkeypatch.setattr(type(new.calls), "busy", property(lambda self: True))
    assert not offered(new, monkeypatch)
    new.tour.show()
    assert new.pill.asked_for is None and "after the call" in new.tray.notes[-1][1]


def test_there_is_no_tour_when_the_model_cannot_be_loaded(new, monkeypatch):
    offers = []
    monkeypatch.setattr(new.tour, "offer", lambda: offers.append(1))
    monkeypatch.setattr("localflow.__main__.create_engine", lambda cfg: 1 / 0)
    new.ready = False
    new.load_models()
    assert not offers and switch(new) is True


# ---------------------------------------------------------------- while it is open; real windows far outside the screen
@pytest.fixture
def show(app, monkeypatch):  # noqa: F811
    """`show(step)` opens the tour there. Nothing takes the keyboard; `app.took` is where it would have."""
    bar = ui.FlowBar({}, on_click=lambda: None, on_moved=lambda x, y: None, menu_spec=app.menu_spec, call_spec=app.call_spec)
    monkeypatch.setattr(ui, "animations_wanted", lambda: False)
    monkeypatch.setattr(tour, "animations_wanted", lambda: False)
    monkeypatch.setattr(ui, "monitor_rect", lambda *a, **k: (AWAY - 900, AWAY - 900, AWAY + 900, AWAY + 900))
    monkeypatch.setattr(tour.winfocus, "monitor_rect", ui.monitor_rect)
    monkeypatch.setattr(tour.audio, "list_input_devices", lambda: [(0, "Microphone")])
    bar._build(built(tk.Tk))
    bar._x = bar._y = AWAY
    app.pill, app.took = bar, []
    app.ready = True
    app.set_state("idle")
    t = app.tour

    def take(win):
        app.took.append(t._name)
        if win is t._field_win:
            t._field_has(True)

    monkeypatch.setattr(t, "_take_keyboard", take)

    def run(seconds=0.05):
        """What the thread of the dot does all the time."""
        end = time.monotonic() + seconds
        while True:
            bar._poll()
            pump(bar._root, 0.01)
            if time.monotonic() >= end:
                return

    monkeypatch.setattr(bar._root, "after", lambda ms, job=None, real=bar._root.after: None if job == bar._poll else real(ms, job))

    def open_at(step="welcome"):
        bar.do(t._start)
        run()
        if step != "welcome":
            t._go(step)
            run()
        return t

    open_at.run = run
    yield open_at
    if t.open:
        t.close()
    bar._window.close()
    bar._root.destroy()


def status(t):
    return t._status[0]


def click(t, name):
    left, top, right, bottom = t._hit(name)
    ev = SimpleNamespace(x_root=(left + right) // 2, y_root=(top + bottom) // 2)
    t._press(ev)
    t._release(ev)


def test_through_all_steps_with_the_mouse_and_never_again(show, app):  # noqa: F811
    app.cfg["ui"]["show_tour"] = "again"
    t, seen = show(), []
    while t.open:
        seen.append(t._name)
        assert t._window.width == t._layout.width + 2 * round(tourart.MARGIN * t._scale)
        click(t, "next")
        show.run(0)
    assert seen == list(tour.STEPS) and app.took == ["dictate", "longer"]
    assert app.cfg["ui"]["show_tour"] is False and app.pill.guide is None and not app.pill._held


def test_back_and_skip(show):
    t = show("dictate")
    click(t, "back")
    assert t._name == "welcome"
    click(t, "skip")
    assert not t.open


def test_from_the_menu_it_can_be_used_with_the_keyboard_at_once(show, app):  # noqa: F811
    app.tour.show()
    show.run()
    assert app.took == ["welcome"] and app.tour._focus == "next"


def test_the_dot_shows_its_buttons_while_they_are_explained(show, app):  # noqa: F811
    t, bar = show("calls"), app.pill
    show.run(0.4)
    assert [n for n, _ in bar._items] == ["headphones"] and bar.pointed == 0 and bar._expand == 1.0
    t._go("notes")
    show.run(0.4)
    assert [n for n, _ in bar._items] == ["headphones", "transcript", "notes"] and bar.pointed == 2 and bar._expand == 1.0
    x = tourart.tip(t._layout, t._spot)[0]
    assert abs(x - button(bar, 2).x_root) <= 2
    left, top, right, bottom = t._ringed
    assert abs((left + right) / 2 - button(bar, 2).x_root) <= 1 and abs((top + bottom) / 2 - bar._y) <= 1
    bar._pointer = lambda: (0, 0)
    t._go("pause")
    show.run(0.7)
    assert not bar._open and bar.pointed is None and app.calls.last_transcript is None


def test_a_dictation_into_the_field_is_answered(show, app):  # noqa: F811
    t = show("dictate")
    app.set_state("listening")
    show.run()
    assert "Listening" in status(t) and not t._away
    app.set_state("processing")
    show.run()
    t._field.insert("1.0", "Shopping list:\n- Milk\n- Eggs")
    app.set_state("done")
    show.run(0.3)
    assert "made a list" in status(t) and t._status[1] == "good"
    app.set_state("listening")
    show.run()
    assert t._field.get("1.0", "end").strip() == ""  # the next try


@pytest.mark.parametrize("held, says", [(0.0, "too short"), (2.0, "Nothing was heard")])
def test_when_nothing_was_heard_it_helps(show, app, held, says):  # noqa: F811
    t = show("dictate")
    app.set_state("listening")
    t._since -= held
    for state in ("processing", "idle"):
        app.set_state(state)
    show.run()
    assert says in status(t) and ("link" in t._layout.hits) == (held > 0)


def test_a_text_that_went_elsewhere(show, app):  # noqa: F811
    t = show("dictate")
    for state in ("listening", "processing", "done"):
        app.set_state(state)
    show.run(0.3)
    assert "another window" in status(t)


@pytest.mark.parametrize("trouble, says", [("mic", "no microphone"), ("loading", "still loading"), ("paused", "Paused"), ("broken", "not work right now")])
def test_it_says_why_trying_cannot_work_and_goes_on(show, app, monkeypatch, trouble, says):  # noqa: F811
    monkeypatch.setattr(tour.audio, "list_input_devices", lambda: [] if trouble == "mic" else [(0, "Microphone")])
    app.ready, app.paused, app.load_error = trouble != "loading", trouble == "paused", "why" if trouble == "broken" else ""
    t = show("dictate")
    assert says in status(t)
    click(t, "next")
    assert t._name == "longer"


def test_every_answer_fits_on_its_line(show, app, monkeypatch):  # noqa: F811
    t, said = show("dictate"), []
    monkeypatch.setattr(t, "_say", lambda text="", mood="", link="": said.append((text, link)))
    monkeypatch.setattr(t, "_say_later", lambda ms, look: look())
    for before, state, lasted in (("idle", "listening", 1), ("idle", "handsfree", 1), ("listening", "processing", 0.1), ("processing", "idle", 1),
                                  ("handsfree", "processing", 3), ("processing", "idle", 1), ("processing", "error", 1), ("idle", "error", 1),
                                  ("listening", "idle", 0.1), ("listening", "idle", 3), ("processing", "done", 1)):
        t._follow_state(before, state, lasted)
    t._field.insert("1.0", "a\n- b")
    t._look_at_field()
    for name, value in (("paused", True), ("load_error", "x"), ("ready", False)):
        with monkeypatch.context() as m:
            m.setattr(app, name, value)
            said.append((t._trouble()[0], ""))
    monkeypatch.setattr(tour.audio, "list_input_devices", list)
    said.append((t._trouble()[0], ""))
    assert len({text for text, _ in said}) >= 14
    pen = tourart._Pen(1.0)
    for text, link in said:
        wide = sum(w for _, w in pen.wrap(text, 13, 9999)) + (6 + tourart._font(13, True).getlength(link) if link else 0)
        assert wide <= tourart.WIDTH, (text, link)


def test_next_while_recording_cancels_the_recording(show, app, monkeypatch):  # noqa: F811
    t, dropped = show("longer"), []
    monkeypatch.setattr(app, "cancel", lambda: (dropped.append(1), app.set_state("idle")))
    app.set_state("handsfree")
    click(t, "next")
    assert dropped == [1] and t._name == "calls"


def test_next_waits_for_a_text_that_is_on_its_way(show, app):  # noqa: F811
    t = show("dictate")
    app.set_state("processing")
    click(t, "next")
    show.run()
    assert t._name == "dictate"
    app.set_state("done")
    show.run(0.5)
    assert t._name == "longer"


def escape(t):
    t._escape(None)
    t._esc_down = False


def test_escape_belongs_to_the_recording_first(show, app):  # noqa: F811
    t = show("longer")
    app.set_state("handsfree")
    escape(t)
    app.set_state("idle")  # the app has cancelled the recording
    show.run(0.3)
    assert t.open
    app.set_state("handsfree")
    app.set_state("idle")  # and the other way round: the app was faster than the window
    escape(t)
    show.run(0.3)
    assert t.open
    t._active_until -= 5
    escape(t)
    show.run(0.3)
    assert not t.open


def test_a_recording_that_is_not_for_the_tour_has_the_screen_to_itself(show, app):  # noqa: F811
    t = show("calls")
    app.took.clear()
    app.set_state("listening")
    show.run()
    assert t._away and not app.pill._held
    app.set_state("processing")
    app.set_state("done")
    show.run()
    assert not t._away and t._name == "calls" and app.pill._held and not app.took


def test_a_full_screen_program_sends_it_away_and_the_keyboard_is_not_taken_when_it_returns(show, app):  # noqa: F811
    t = show("dictate")
    app.took.clear()
    app._on_fullscreen_change(True, None)
    show.run()
    assert t._away == {"fullscreen"} and not t._field_win.winfo_viewable()
    app._on_fullscreen_change(False, None)
    show.run()
    assert not t._away and t._field_win.winfo_viewable() and not app.took


def test_after_a_short_call_it_goes_on_with_the_notes_and_after_a_long_one_not_at_all(show, app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tour, "AFTER_CALL_MS", 20)
    t = show("calls")
    for _ in range(2):
        app._call_active(True)
        show.run()
        assert t._away == {"call"} and not app.pill._held
        app._call_active(False)
        show.run(0.1)
        assert not t._away and t._name == "notes"
    app._call_active(True)
    show.run()
    t._call_began -= tour.SHORT_CALL_S + 1
    app._call_active(False)
    show.run()
    assert not t.open


def test_the_pause_step_follows_what_happens(show, app):  # noqa: F811
    t = show("pause")
    app.paused = True
    app.set_state("paused")
    show.run()
    assert t._layout.page.title == "LocalFlow is paused"
    app.set_state("loading")
    app.paused = False
    app.set_state("idle")
    show.run()
    assert "slow" in t._layout.page.title


def test_the_bubble_and_the_ring_follow_the_dot(show, app):  # noqa: F811
    t, bar = show("notes"), app.pill
    before, ring = tourart.tip(t._layout, t._spot), t._ringed
    start, end = at(bar, 0), at(bar, -120, 40)
    bar._press(start)
    bar._motion(end)
    bar._release(end)
    after = tourart.tip(t._layout, t._spot)
    assert (after[0] - before[0], after[1] - before[1]) == (-120, 40) and bar._open
    assert t._ringed == (ring[0] - 120, ring[1] + 40, ring[2] - 120, ring[3] + 40)


def visible(window):
    return bool(ctypes.WinDLL("user32").IsWindowVisible(window.hwnd))


def test_a_dot_that_is_switched_off_shows_only_for_the_tour(show, app):  # noqa: F811
    app.pill.enabled = False
    t = show()
    assert visible(app.pill._window) and visible(t._ring) and visible(t._window)
    t.close()
    assert not visible(app.pill._window) and not visible(t._ring) and not visible(t._window)


def test_switching_the_dot_off_ends_the_tour(show, app):  # noqa: F811
    t = show("calls")
    app.pill.hide()
    show.run()
    assert not t.open


def test_nothing_is_drawn_while_it_stands_still(show, app, monkeypatch):  # noqa: F811
    t, drawn = show("calls"), []
    show.run(0.4)
    for window in (t._window, t._ring, app.pill._window):
        monkeypatch.setattr(window, "paint", lambda *a: drawn.append(1))
    show.run(0.4)
    assert not drawn


def test_it_slides_to_the_next_step_and_the_ring_pulses_and_stops(show, monkeypatch):
    t = show()
    monkeypatch.setattr(tour, "animations_wanted", lambda: True)
    monkeypatch.setattr(tour, "PULSE_S", 0.2)
    frames, pulses, paint = [], [], t._window.paint
    monkeypatch.setattr(t._window, "paint", lambda picture, x, y: frames.append(x) or paint(picture, x, y))
    monkeypatch.setattr(t._ring, "paint", lambda *a: pulses.append(1))
    t._go("calls")
    show.run(1.2)
    assert t._job is None and t._ring_job is None
    assert 5 < len(frames) <= tour.MOVE_S * 60 + 2 and 5 < len(pulses) <= 0.4 * 30 + 2
    assert t._shown[1] == tourart.corner(t._layout, t._spot)


def test_the_bubble_never_takes_the_keyboard_by_itself(show, app):  # noqa: F811
    t = show()
    for name in ("calls", "pause", "ready"):
        t._go(name)
        show.run()
        assert foreground() not in (t._window.hwnd, t._ring.hwnd)
    for window in (t._window, t._ring):
        assert ctypes.windll.user32.GetWindowLongW(window.hwnd, ui.GWL_EXSTYLE) & ui.WS_EX_NOACTIVATE
    assert ctypes.windll.user32.GetWindowLongW(t._ring.hwnd, ui.GWL_EXSTYLE) & tour.WS_EX_TRANSPARENT and not app.took


def test_the_keyboard_goes_round_all_buttons(show, monkeypatch):
    t, went = show("dictate"), []
    monkeypatch.setattr(t._win, "focus_force", lambda: t._field_has(False))
    for _ in range(4):
        t._tab(1)
        went.append("field" if t._in_field else t._focus)
    assert went == ["next", "back", "skip", "field"]


def test_a_click_on_the_dot_or_the_bubble_does_not_keep_the_keyboard(show, app, monkeypatch):  # noqa: F811
    """Windows gives it to them when they are clicked, once the tour has had it."""
    t, back = show("longer"), []
    monkeypatch.setattr(t, "_has_keyboard", lambda: True)
    monkeypatch.setattr(t, "_give_back_focus", lambda: back.append(1))
    app.took.clear()
    app.pill.in_menu = True
    t._field_has(False)
    show.run()
    assert not app.took  # it would close the menu
    app.pill.in_menu = False
    t._settle_keyboard()
    assert app.took == ["longer"] and t._in_field and not back
    t._go("calls")
    back.clear()
    t._settle_keyboard()
    assert back == [1]
    t._set_focus("next")  # somebody works with the keys
    t._settle_keyboard()
    assert back == [1]


@pytest.mark.parametrize("down, then", [(-0x8000, "bonus"), (0, "pause")])
def test_a_click_beside_the_menu_closes_it_and_counts(show, monkeypatch, down, then):
    t = show("pause")
    t._menu = (AWAY - 300, AWAY - 200, AWAY - 100, AWAY - 180), (AWAY - 300, AWAY - 400, AWAY - 100, AWAY)
    t._render()
    left, top, right, bottom = t._hit("next")
    monkeypatch.setattr(t._root, "winfo_pointerxy", lambda: ((left + right) // 2, (top + bottom) // 2))
    monkeypatch.setattr(tour._u32, "GetAsyncKeyState", lambda key: down)
    t.menu_closed()
    assert t._name == then and t._menu is None
