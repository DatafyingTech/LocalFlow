"""The windows for call notes, built for real but far outside the screen."""
import ctypes
import sys
import time
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("Windows user interface", allow_module_level=True)
tk = pytest.importorskip("tkinter")
pytest.importorskip("PIL")

from localflow import noteswindow, ui  # noqa: E402

from .test_call_ui import built, foreground, only_this_thread_frees_tk, pump  # noqa: E402, F401


@pytest.fixture
def root(monkeypatch):
    monkeypatch.setattr(noteswindow, "POLL_MS", 20)
    monkeypatch.setattr(noteswindow, "monitor_rect", lambda *a, **k: (-9500, -9500, -8500, -8500))
    root = built(tk.Tk)
    root.withdraw()
    yield root
    root.destroy()


def words(window):
    def of(w):
        yield w.cget("text") if w.winfo_class() == "Label" else ""
        for child in w.winfo_children():
            yield from of(child)

    pump(window.win, 0.1)
    return " ".join(of(window.win))


def press(window, text):
    def find(w):
        if w.winfo_class() == "Label" and w.cget("text") == text:
            return w
        return next((hit for c in w.winfo_children() if (hit := find(c))), None)

    pump(window.win, 0.05)
    find(window.win).event_generate("<Button-1>")
    find(window.win).event_generate("<ButtonRelease-1>")


@pytest.fixture
def window(root):
    log = []
    setup = SimpleNamespace(running=False, problem="", stage="Downloading", done=0, total=1_300_000_000)
    setup.cancel = lambda: (log.append("cancel"), setattr(setup, "running", False))
    made = noteswindow.SetupWindow(root, setup, lambda: (log.append("start"), setattr(setup, "running", True)), lambda: "Now they come.")
    made.log, made.setup = log, setup
    yield made
    if made.seen:
        made.close()


def test_it_says_what_it_costs_and_starts_only_after_a_click(window):
    said = words(window)
    assert all(part in said for part in ("AI model", "only on this computer", "about 1.3 GB", noteswindow.notesmodel.MEMORY_TEXT,
                                         "Dictation, captions and transcripts work without it."))
    assert not window.log and foreground() != window.hwnd
    assert ctypes.windll.user32.GetWindowLongW(window.hwnd, ui.GWL_EXSTYLE) & ui.WS_EX_NOACTIVATE
    press(window, "Not now")
    assert not window.seen and not window.log


def test_progress_then_the_good_news(window):
    press(window, "Set it up")
    window.setup.done = 650_000_000
    assert window.log == ["start"] and "Downloading: 650 MB of 1.3 GB" in words(window)
    left, _, right, _ = window._bar.coords(window._done)
    assert left == 0 and abs(right - window._px(noteswindow.WIDTH) / 2) < 2
    window.setup.stage = "Trying it out"
    assert "Trying it out ..." in words(window)
    window.setup.running = False
    assert "Now they come." in words(window)


def test_a_failure_is_explained_and_can_be_tried_again(window):
    press(window, "Set it up")
    window.setup.running, window.setup.problem = False, "There is no internet connection."
    assert "There is no internet connection." in words(window)
    window.setup.problem = ""
    press(window, "Try again")
    assert window.log == ["start", "start"] and "Setting up" in words(window)


def test_closing_the_window_goes_on_and_cancel_stops(root, window):
    press(window, "Set it up")
    window.close()
    assert window.log == ["start"] and not window.seen
    again = noteswindow.SetupWindow(root, window.setup, list, str)  # opened again while it runs
    assert "Downloading" in words(again)
    press(again, "Cancel")
    assert window.log[-1] == "cancel" and not again.seen


def test_the_name_is_saved_as_typed_and_without_spaces_around_it(root):
    saved = []
    w = noteswindow.NamesWindow(root, "Alex Example", "", lambda *names: saved.append(names))
    pump(w.win, 0.05)
    name, team = w._entries
    assert name.get() == "Alex Example"
    name.delete(0, "end")
    name.insert(0, "  Zoë  O'Example ")
    team.insert(0, 'The "Example" Team')
    w.save()
    assert saved == [("Zoë O'Example", 'The "Example" Team')] and not w.seen


def test_escape_saves_nothing_and_the_text_field_gets_the_keyboard_back(root, monkeypatch):
    given, saved = [], []
    real = ctypes.windll.user32
    monkeypatch.setattr(noteswindow, "window_pid", lambda hwnd: 1)
    fake = SimpleNamespace(
        GetForegroundWindow=lambda: fake.now, SetForegroundWindow=given.append, IsWindow=lambda h: True, GetParent=real.GetParent)
    fake.now = 4711
    monkeypatch.setattr(noteswindow.ctypes, "windll", SimpleNamespace(
        user32=fake, kernel32=ctypes.windll.kernel32, dwmapi=ctypes.windll.dwmapi))
    w = noteswindow.NamesWindow(root, "Alex Example", "", lambda *names: saved.append(names))
    fake.now = w.hwnd
    w.close()
    assert given == [4711] and not saved
    fake.now = 4711
    w = noteswindow.NamesWindow(root, "", "", lambda *names: None)
    fake.now = 9999  # somebody went on in another window: leave it alone
    w.close()
    assert given == [4711]


def test_sizes():
    assert [noteswindow.size(n) for n in (27_763_191, 1_308_599_031)] == ["28 MB", "1.3 GB"]
