"""The caption window and the dot's hover panel, built for real but far outside the screen."""
import ctypes
import sys
import time
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("Windows user interface", allow_module_level=True)
tk = pytest.importorskip("tkinter")
pytest.importorskip("PIL")

from localflow import captions, config, ui  # noqa: E402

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


# ---------------------------------------------------------------- hover panel
@pytest.fixture
def dot(monkeypatch):
    calls = []
    bar = ui.FlowBar(
        {}, on_click=lambda: calls.append("click"), on_moved=lambda x, y: calls.append((x, y)), menu_spec=list,
        call_spec=lambda: bar.items)
    bar.items = [("Call", lambda: calls.append("call")), ("Last transcript", lambda: calls.append("last"))]
    bar._tk, bar.calls, bar.at = tk, calls, (0, 0)
    root = bar._root = built(tk.Tk)
    root.withdraw()
    root.overrideredirect(True)
    bar._canvas = tk.Canvas(root, width=bar.W, height=bar.H)
    bar._canvas.pack()
    root.geometry(f"{bar.W}x{bar.H}+{AWAY}+{AWAY}")
    root.update_idletasks()
    ui.no_activate(root)
    root.deiconify()
    monkeypatch.setattr(bar, "_screen", lambda: (AWAY - 500, AWAY - 500, AWAY + 500, AWAY + 500))
    monkeypatch.setattr(bar, "_pointer", lambda: bar.at)
    pump(root)
    yield bar
    root.destroy()


def buttons(bar):
    return [c.cget("text") for c in bar._panel.winfo_children()]


def test_the_panel_shows_after_a_moment_and_hides_after_the_pointer_left(dot):
    dot.at = (AWAY + 5, AWAY + 5)
    dot._hover(None)
    pump(dot._root, 0.05)
    assert not dot._panel_shown
    pump(dot._root, 0.3)
    assert dot._panel_shown and buttons(dot) == ["Call", "Last transcript"]
    assert dot._panel.winfo_x() == AWAY + dot.W + dot.PANEL_GAP and dot._panel.winfo_height() == dot.PANEL_H
    assert foreground() not in (dot._hwnd(), dot._panel.winfo_id())
    dot.at = (dot._panel.winfo_x() + 10, AWAY + 5)  # from the dot onto the panel
    pump(dot._root, 0.7)
    assert dot._panel_shown
    dot.at = (0, 0)
    pump(dot._root, 0.3)
    assert dot._panel_shown
    pump(dot._root, 0.5)
    assert not dot._panel_shown


def test_the_panel_stays_above_other_windows_every_time_it_is_shown(dot):
    for _ in range(2):
        dot._show_panel()
        pump(dot._root)
        hwnd = ctypes.windll.user32.GetParent(dot._panel.winfo_id())
        assert ctypes.windll.user32.GetWindowLongW(hwnd, ui.GWL_EXSTYLE) & ui.WS_EX_TOPMOST
        dot._hide_panel()


def test_passing_over_the_dot_shows_nothing(dot):
    dot._hover(None)
    dot._unhover(None)
    pump(dot._root, 0.25)
    assert not dot._panel_shown


def test_the_panel_goes_to_the_left_near_the_right_edge_and_stays_on_the_screen(dot, monkeypatch):
    monkeypatch.setattr(dot, "_screen", lambda: (AWAY - 500, AWAY, AWAY + 60, AWAY + 22))
    x, y = dot._panel_place(150)
    assert x == AWAY - dot.PANEL_GAP - 150 and y == AWAY + 22 - dot.PANEL_H


def test_a_panel_button_runs_its_action_once_and_closes_the_panel(dot):
    dot._show_panel()
    pump(dot._root)
    dot._panel.winfo_children()[0].event_generate("<ButtonRelease-1>")
    pump(dot._root)
    assert dot.calls == ["call"] and not dot._panel_shown


def test_the_buttons_change_when_a_call_starts(dot):
    dot._show_panel()
    dot.items = [("Stop", lambda: None), ("Captions", lambda: None)]
    dot.set_call(True)
    dot._poll()
    assert buttons(dot) == ["Stop", "Captions"]


@pytest.mark.parametrize("state", list(ui.STATES))
def test_a_call_puts_a_red_ring_around_every_state(dot, state):
    dot._state = state
    dot._draw()
    plain = len(dot._canvas.find_all())
    dot._in_call = True
    dot._draw()
    assert len(dot._canvas.find_all()) == plain + 1


def test_a_click_still_clicks_and_a_drag_still_drags(dot):
    ev = lambda x, y: SimpleNamespace(x_root=x, y_root=y)  # noqa: E731
    dot._press(ev(0, 0))
    dot._release(ev(0, 0))
    dot._show_panel()
    dot._press(ev(0, 0))
    dot._motion(ev(-50, 0))
    assert not dot._panel_shown
    pump(dot._root)
    dot._release(ev(-50, 0))
    assert dot.calls == ["click", (AWAY - 50, AWAY)]


def test_a_dot_without_call_buttons_has_no_panel(dot):
    dot.items = []
    dot._show_panel()
    assert not dot._panel_shown
