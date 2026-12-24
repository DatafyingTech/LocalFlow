"""The caption window and the dot with its call buttons, built for real but far outside the screen."""
import ctypes
import sys
import threading
import time
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("Windows user interface", allow_module_level=True)
tk = pytest.importorskip("tkinter")
pytest.importorskip("PIL")

from localflow import captions, config, dotart, ui  # noqa: E402
from localflow.winfocus import window_class  # noqa: E402

AWAY = -9000
MADE = []


@pytest.fixture(autouse=True)
def only_this_thread_frees_tk(monkeypatch):
    """Tcl ends the process when the garbage collector frees an interpreter on another thread."""
    class Kept(tk.Tk):
        def __init__(self, *args, **kwargs):
            MADE.append(self)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(tk, "Tk", Kept)


def foreground():
    return ctypes.windll.user32.GetForegroundWindow()


def built(make):
    """Under pytest's output capturing Tcl now and then fails to read one of its own files."""
    for attempt in range(4):
        try:
            return make()
        except tk.TclError as e:
            error = e
    pytest.skip(f"no display: {error}")


def pump(root, seconds=0.0):
    end = time.monotonic() + seconds
    while True:
        root.update()
        if time.monotonic() >= end:
            return
        time.sleep(0.01)


# ---------------------------------------------------------------- captions
@pytest.fixture
def window(request, monkeypatch):
    """`request.param`: whether to hide it from screen sharing."""
    monkeypatch.setattr(captions, "_on_a_screen", lambda x, y: True)
    cfg = dict(config.DEFAULTS["call"], caption_x=AWAY, caption_y=AWAY, caption_w=640, caption_h=200)
    cfg["hide_from_screen_share"] = getattr(request, "param", True)
    calls = []
    w = captions.CaptionWindow(cfg, on_stop=lambda: calls.append("stop"), on_open=lambda: calls.append("open"), on_copy=lambda: calls.append("copy"),
                               on_moved=lambda *a: calls.append(a))
    built(w._build)
    w.calls = calls
    w._begin()
    pump(w._root)
    yield w
    w._root.destroy()


def shown(w):
    return w._text.get("1.0", "end").strip().splitlines()


def test_live_text_is_replaced_in_place_and_lines_stay_in_order(window):
    window._show("c-1", "caller", 1.0, "hello th", True)
    window._show("m-1", "me", 4.0, "hi", True)
    window._show("c-1", "caller", 1.0, "Hello there.", False)
    window._show("c-0", "caller", 0.5, "Earlier.", False)
    assert shown(window) == ["Caller: Earlier.", "Caller: Hello there.", "Me: hi"]
    assert "live" in window._text.tag_names("3.5") and "live" not in window._text.tag_names("2.9")
    window._remove("c-1")
    window._remove("unknown")
    assert shown(window) == ["Caller: Earlier.", "Me: hi"]


def last_line_visible(w):
    pump(w._root)
    return w._text.bbox(f"{len(w._order)}.end-1c") is not None


def test_the_newest_line_is_in_view_after_many_updates_at_once(window, monkeypatch):
    monkeypatch.setattr(captions, "KEEP_ROWS", 30)
    for i in range(50):
        window._show(f"c-{i}", "caller", float(i), "long enough to need two lines in the window " * 2, True)
    assert len(shown(window)) == 30 == len(window._rows)
    assert last_line_visible(window)
    window._root.geometry("440x110")
    assert last_line_visible(window)


def test_somebody_who_scrolled_up_is_left_there_until_they_return(window):
    for i in range(30):
        window._show(f"c-{i}", "caller", float(i), f"line {i}", False)
    pump(window._root)
    for _ in range(5):
        window._scroll(SimpleNamespace(delta=120))
    window._show("c-90", "caller", 90.0, "new", False)
    assert not last_line_visible(window)
    for _ in range(30):
        window._scroll(SimpleNamespace(delta=-120))
    window._show("c-91", "caller", 91.0, "newer", False)
    assert last_line_visible(window)


def test_stop_stays_reachable_in_the_smallest_window(window):
    window._root.geometry("440x110")
    window._status("Not saving: folder unavailable", 36000, {})
    pump(window._root)
    assert window._stop.winfo_ismapped()
    assert window._stop.winfo_x() + window._stop.winfo_width() <= 440


def test_showing_and_updating_never_takes_the_focus(window):
    ours = {window._hwnd, window._root.winfo_id()}
    for i in range(5):
        window._show(f"c-{i}", "caller", float(i), "text", True)
        window._hide()
        pump(window._root)
        window._reveal()
        pump(window._root, 0.02)
        assert foreground() not in ours
    style = ctypes.windll.user32.GetWindowLongW(window._hwnd, ui.GWL_EXSTYLE)
    assert style & ui.WS_EX_NOACTIVATE and style & ui.WS_EX_TOPMOST


def test_the_captions_button_hides_the_window_and_shows_it_again(window):
    window._thread = threading.current_thread()
    window._begin()
    for shown_now in (False, True, False):
        window.toggle()
        window._poll()
        pump(window._root)
        assert window.visible == bool(window._root.winfo_viewable()) == shown_now
    window.toggle()
    window.hide()
    window._poll()
    pump(window._root)
    assert not window.visible and not window._root.winfo_viewable()
    window._show("a", "caller", 1.0, "Said while it was hidden.", False)
    window.toggle()
    window._poll()
    assert "Said while it was hidden." in window._text.get("1.0", "end")


def test_header_follows_the_call(window):
    window._status("Catching up (14 s)", 754, {"me": True})
    assert window._title.cget("text") == "Recording 12:34" and window._note.cget("text") == "Catching up (14 s)"
    assert window._sides["me"].cget("fg") != window._sides["caller"].cget("fg")
    window._finishing()
    window._saved(True, "Saved")
    pump(window._root)
    assert window._title.cget("text") == "Saved" and window._open.winfo_ismapped() and not window._stop.winfo_ismapped()
    window._begin()
    pump(window._root)
    assert shown(window) == [] and window._stop.winfo_ismapped() and not window._open.winfo_ismapped()


def test_an_unsaved_transcript_stays_on_screen_with_a_copy_button(window):
    window._show("m-1", "me", 1.0, "Hello.", False)
    window._finishing()
    window._unsaved()
    pump(window._root)
    assert window._title.cget("text") == "Not saved" and window._copy.winfo_ismapped() and window._hide_job is None
    window._copy.event_generate("<Button-1>")
    window._copy.event_generate("<ButtonRelease-1>")
    pump(window._root)
    assert window.calls == ["copy"] and shown(window) == ["Me: Hello."]
    window._saved(True, "Saved")
    pump(window._root)
    assert not window._copy.winfo_ismapped() and window._open.winfo_ismapped()


def test_a_drag_moves_the_window_and_is_remembered(window):
    ev = lambda x, y: SimpleNamespace(x_root=x, y_root=y)  # noqa: E731
    window._draggable(window._title, resize=False)
    handlers = {}
    fake = SimpleNamespace(bind=lambda name, fn: handlers.__setitem__(name, fn))
    window._draggable(fake, resize=False)
    handlers["<ButtonPress-1>"](ev(0, 0))
    handlers["<ButtonRelease-1>"](ev(0, 0))
    assert window.calls == []  # a click is not a move
    handlers["<ButtonPress-1>"](ev(0, 0))
    handlers["<B1-Motion>"](ev(-30, -40))
    pump(window._root)
    handlers["<ButtonRelease-1>"](ev(-30, -40))
    assert window.calls == [(AWAY - 30, AWAY - 40, 640, 200)]
    window._draggable(fake, resize=True)
    handlers["<ButtonPress-1>"](ev(0, 0))
    handlers["<B1-Motion>"](ev(60, 50))
    pump(window._root)
    handlers["<ButtonRelease-1>"](ev(60, 50))
    assert window.calls[-1][2:] == (700, 250)


@pytest.mark.parametrize("window", [True, False], indirect=True)
def test_captions_are_hidden_from_screen_sharing_unless_switched_off(window):
    shown_as = ctypes.c_uint32()
    assert ctypes.windll.user32.GetWindowDisplayAffinity(window._hwnd, ctypes.byref(shown_as))
    assert shown_as.value == (captions.EXCLUDE_FROM_CAPTURE if window.cfg["hide_from_screen_share"] else 0)


def test_a_position_outside_every_screen_is_not_used(monkeypatch):
    assert captions._on_a_screen(10, 10) and not captions._on_a_screen(AWAY * 5, AWAY * 5)


def test_a_window_that_cannot_be_built_is_tried_again_at_the_next_call(monkeypatch):
    w = captions.CaptionWindow(dict(config.DEFAULTS["call"]), on_stop=list, on_open=list, on_copy=list, on_moved=list)
    monkeypatch.setattr(w, "_build", lambda: 1 / 0)
    w._thread = object()
    w._run()
    w.show("c-1", "caller", 0, "text", True)
    assert not w.visible and w._thread is None and w._q.empty()


def test_a_half_built_window_is_never_replaced(monkeypatch):
    w = captions.CaptionWindow(dict(config.DEFAULTS["call"]), on_stop=list, on_open=list, on_copy=list, on_moved=list)
    w._root = object()
    monkeypatch.setattr(w, "_run", lambda: pytest.fail("built again"))
    w.begin()
    assert not w.visible and w._thread is None


# ---------------------------------------------------------------- the dot and its buttons
@pytest.fixture
def dot(monkeypatch):
    calls = []
    bar = ui.FlowBar(
        {}, on_click=lambda: calls.append("click"), on_moved=lambda x, y: calls.append((x, y)), menu_spec=list,
        call_spec=lambda: bar.items)
    bar.items = [("headphones", lambda: calls.append("call")), ("transcript", lambda: calls.append("last"))]
    bar.calls, bar.at = calls, (0, 0)
    monkeypatch.setattr(ui, "animations_wanted", lambda: True)
    bar._build(built(tk.Tk))
    bar._x = bar._y = AWAY
    bar._apply_state("idle")
    bar._show()
    painted, paint = [], bar._window.paint
    monkeypatch.setattr(bar._window, "paint", lambda *a: painted.append(paint(*a)))
    monkeypatch.setattr(bar, "_screen", lambda: (AWAY - 500, AWAY - 500, AWAY + 500, AWAY + 500))
    monkeypatch.setattr(bar, "_pointer", lambda: bar.at)
    pump(bar._root, 0.3)
    yield bar
    assert all(painted)
    bar._window.close()
    bar._root.destroy()


def at(dot, dx, dy=0):
    """The mouse event at a point measured from the middle of the dot."""
    return SimpleNamespace(x_root=dot._x + dx, y_root=dot._y + dy)


def button(dot, n):
    return at(dot, round(dotart.CELL * dot._scale * (n + 1)) * (1 if dot._side == "right" else -1))


def opened(dot):
    dot.at = (dot._x, dot._y)
    dot._hover(at(dot, 0))
    pump(dot._root, 0.5)
    assert dot._open and dot._expand == 1.0


def test_the_dot_opens_after_a_moment_and_closes_after_the_pointer_left(dot):
    dot.at = (dot._x, dot._y)
    dot._hover(at(dot, 0))
    pump(dot._root, 0.04)
    assert not dot._open
    pump(dot._root, 0.5)
    assert dot._expand == 1.0 and [name for name, _ in dot._items] == ["headphones", "transcript"]
    assert foreground() != dot._window.hwnd
    dot.at = (button(dot, 1).x_root, AWAY)  # from the dot to the last button
    pump(dot._root, 0.6)
    assert dot._open
    dot.at = (0, 0)
    pump(dot._root, 0.2)
    assert dot._open
    pump(dot._root, 0.7)
    assert not dot._open and dot._expand == 0.0


def test_the_dot_is_really_on_the_screen(dot):
    """Everything can work on a window that shows nothing, so this one looks at the screen."""
    grab = pytest.importorskip("PIL.ImageGrab").grab
    dot._x, dot._y = 60, 60
    dot._apply_state("handsfree")
    pump(dot._root, 0.4)
    try:
        picture = grab((40, 40, 81, 81), include_layered_windows=True).convert("RGB")
    except OSError as e:
        pytest.skip(f"no screen to look at: {e}")
    if window_class(foreground()).startswith("Shell_System"):
        pytest.skip("a security dialog of Windows covers the whole screen")
    orange = [colour for n, colour in picture.getcolors(2000) for _ in range(n)
              if colour[0] > 220 and 120 < colour[1] < 190 and colour[2] < 110]
    assert len(orange) > 80


def test_the_dot_stays_above_other_windows_whenever_it_is_shown(dot):
    u32 = ctypes.WinDLL("user32")
    for _ in range(2):
        assert u32.IsWindowVisible(dot._window.hwnd)
        style = u32.GetWindowLongW(dot._window.hwnd, ui.GWL_EXSTYLE)
        assert style & ui.WS_EX_TOPMOST and style & ui.WS_EX_NOACTIVATE
        dot.hide()
        dot._poll()
        assert not u32.IsWindowVisible(dot._window.hwnd)
        dot._q.put(("show", None))
        dot._poll()


def test_a_dot_that_does_not_change_is_not_drawn_again(dot, monkeypatch):
    drawn = []
    monkeypatch.setattr(dot._window, "paint", lambda *a: drawn.append(1))
    opened(dot)
    drawn.clear()
    pump(dot._root, 0.3)
    assert not drawn
    dot._apply_state("listening")
    pump(dot._root, 0.3)
    assert len(drawn) > 3


def test_passing_over_the_dot_opens_nothing(dot):
    dot._hover(at(dot, 0))
    dot._unhover(None)
    pump(dot._root, 0.25)
    assert not dot._open


@pytest.mark.parametrize("room, side", [(500, "right"), (40, "left")])
def test_the_dot_opens_to_the_side_with_room(dot, monkeypatch, room, side):
    monkeypatch.setattr(dot, "_screen", lambda: (AWAY - 500, AWAY - 500, AWAY + room, AWAY + 500))
    opened(dot)
    assert dot._side == side
    dot._press(button(dot, 0))
    dot._release(button(dot, 0))
    assert dot.calls == ["call"]


def test_a_button_runs_its_action_once_and_the_dot_closes(dot):
    opened(dot)
    dot._press(button(dot, 1))
    dot._release(button(dot, 1))
    pump(dot._root, 0.4)
    assert dot.calls == ["last"] and not dot._open


def test_letting_go_beside_a_button_does_nothing(dot):
    opened(dot)
    dot._press(button(dot, 0))
    dot._motion(at(dot, 0, 60))
    dot._release(at(dot, 0, 60))
    assert not dot.calls


def test_the_buttons_change_when_a_call_starts(dot):
    opened(dot)
    dot.items = [("stop", lambda: None), ("captions", lambda: None)]
    dot.set_call(True)
    dot._poll()
    assert [name for name, _ in dot._items] == ["stop", "captions"]
    pump(dot._root, 0.5)
    assert dot._call_lit == 1.0


def test_the_pen_writes_only_while_the_dot_is_open_and_the_notes_are_not_there(dot, monkeypatch):
    drawn = []
    monkeypatch.setattr(dot._window, "paint", lambda *a: drawn.append(1))
    dot.items = [*dot.items, ("notes_busy", lambda: dot.calls.append("notes"))]

    def frames(seconds):
        drawn.clear()
        pump(dot._root, seconds)
        return len(drawn)

    assert frames(0.3) == 0
    opened(dot)
    assert frames(0.4) > 4
    dot.items = [*dot.items[:2], ("notes", dot.items[2][1])]
    dot.refresh()
    dot._poll()
    pump(dot._root, 0.1)
    assert [name for name, _ in dot._items][2] == "notes" and frames(0.3) == 0
    dot._press(button(dot, 2))
    dot._release(button(dot, 2))
    assert dot.calls == ["notes"]


def test_the_dot_opens_other_windows_on_its_thread_and_survives_their_errors(dot):
    seen = []
    dot.do(lambda root, near: 1 / 0)
    dot.do(lambda root, near: seen.append((root is dot._root, near == dot._window.hwnd)))
    dot._poll()
    assert seen == [(True, True)]


def test_a_button_says_what_it_does_when_the_pointer_rests_on_it(dot):
    u32 = ctypes.WinDLL("user32")
    dot.HINT_MS = 100
    opened(dot)
    dot.at = (button(dot, 0).x_root, dot._y)
    dot._hover(button(dot, 0))
    pump(dot._root, 0.03)
    assert not u32.IsWindowVisible(dot._hint.hwnd)
    pump(dot._root, 0.3)
    assert u32.IsWindowVisible(dot._hint.hwnd) and foreground() != dot._hint.hwnd
    dot._press(button(dot, 0))
    assert not u32.IsWindowVisible(dot._hint.hwnd)


@pytest.mark.parametrize("lasting, after", [(False, "idle"), (True, "error")])
def test_the_dot_does_not_look_ready_while_nothing_can_be_transcribed(dot, monkeypatch, lasting, after):
    monkeypatch.setattr(dot._root, "after", lambda ms, job=None, real=dot._root.after: real(min(ms, 60), job))
    dot._apply_state("error", lasting)
    pump(dot._root, 0.2)
    assert dot._state == after


def test_a_click_still_clicks_and_a_drag_still_drags(dot):
    dot._press(at(dot, 0))
    dot._release(at(dot, 0))
    opened(dot)
    start, end = at(dot, 0), at(dot, -50)
    dot._press(start)
    dot._motion(end)
    dot._release(end)
    pump(dot._root, 0.4)
    saved = round((AWAY - 50) / dot._scale) - dot.SAVED_AS, round(AWAY / dot._scale) - dot.SAVED_AS
    assert dot.calls == ["click", saved] and not dot._open


def test_a_dot_without_buttons_stays_closed(dot):
    dot.items = []
    dot._unfold()
    assert not dot._open


@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_the_dot_comes_back_where_it_was_left(dot, scale):
    dot._scale = scale
    dot.cfg.update(pill_x=300, pill_y=200)
    dot._place_initial()
    assert (dot._x, dot._y) == (round(311 * scale), round(211 * scale))
    dot.cfg.update(pill_x=-20000, pill_y=200)  # that monitor is gone
    dot._place_initial()
    assert 0 < dot._x < dot._root.winfo_screenwidth()


def test_a_quiet_voice_shows_and_a_silent_room_does_not():
    assert ui.loudness(0.0) == ui.loudness(0.0005) == 0.0
    assert 0.2 < ui.loudness(0.003) < ui.loudness(0.02) < 1.0 == ui.loudness(0.5)
