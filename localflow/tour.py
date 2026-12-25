"""The tour for somebody who has just installed LocalFlow: a speech bubble that points at the real things.

It starts by itself once, on a new install (`ui.show_tour`, which only config.example.yaml switches on), and
from the menu at any time. It explains and points. It never records, calls or downloads by itself, and changes
no setting but its own. It takes the keyboard for the practice field only, because a dictation goes to the
window that has it, and when somebody opened it from the menu.

Everything here runs on the thread of the dot, except what is marked "any thread".
"""
from __future__ import annotations

import ctypes
import logging
import math
import threading
import time
from ctypes import wintypes
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

from PIL import Image

from . import audio, dotart, explorer_menu, hotkeys, oldconfig, tourart, ui, winfocus
from .layered import animations_wanted
from .tourart import Page

log = logging.getLogger("localflow.tour")

TITLE = "LocalFlow tour"
SAMPLE = "“Shopping list: milk, eggs and bread.”"
STEPS = ("welcome", "dictate", "longer", "calls", "notes", "pause", "bonus", "ready")
POINTS_AT = {"calls": "headphones", "notes": "notes"}  # and all others at the dot
MOVE_S, FRAME_S = 0.28, 1 / 60
PULSES, PULSE_S = 2, 1.5  # of the ring around what the bubble points at
CALM_S, PATIENCE_S = 1.5, 600  # how long the start waits at least, and for a quiet moment at most
SHORT_CALL_S = 600  # after a longer call the tour does not come back by itself
AFTER_CALL_MS = 2500
ESC_S = 0.6  # Esc within this time of a recording belongs to the recording
MENU_CLASS, MN_GETHMENU = "#32768", 0x01E1
WS_EX_TRANSPARENT = 0x20  # lets the mouse through
VK_LBUTTON = 1
KEY_NAMES = {"win": "Win", "ctrl": "Ctrl", "esc": "Esc", "caps_lock": "Caps Lock"}
ACTIVE = ("listening", "handsfree", "processing")

if hasattr(ctypes, "WinDLL"):
    _u32 = ctypes.WinDLL("user32")  # an own instance: these types must not leak into pynput or pystray
    for _f, _args, _result in (
        (_u32.GetForegroundWindow, [], wintypes.HWND),
        (_u32.SetForegroundWindow, [wintypes.HWND], wintypes.BOOL),
        (_u32.GetAsyncKeyState, [ctypes.c_int], wintypes.SHORT),
        (_u32.GetParent, [wintypes.HWND], wintypes.HWND),
        (_u32.GetWindowLongW, [wintypes.HWND, ctypes.c_int], wintypes.LONG),
        (_u32.SetWindowLongW, [wintypes.HWND, ctypes.c_int, wintypes.LONG], wintypes.LONG),
        (_u32.SetWindowPos, [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT], wintypes.BOOL),
        (_u32.IsWindowVisible, [wintypes.HWND], wintypes.BOOL),
        (_u32.FindWindowW, [wintypes.LPCWSTR, wintypes.LPCWSTR], wintypes.HWND),
        (_u32.SendMessageW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], ctypes.c_ssize_t),
        (_u32.GetMenuItemRect, [wintypes.HWND, wintypes.HMENU, wintypes.UINT, ctypes.POINTER(wintypes.RECT)], wintypes.BOOL),
        (_u32.GetWindowRect, [wintypes.HWND, ctypes.POINTER(wintypes.RECT)], wintypes.BOOL),
    ):
        _f.argtypes, _f.restype = _args, _result


# ---------------------------------------------------------------- what it says
def keys(cfg: dict[str, Any], name: str) -> str:
    """The keys of a shortcut as the settings have them, for a text of tourart; "" when there are none."""
    chord = cfg["hotkeys"].get(name) or {"ptt": ["ctrl", "win"], "cancel": ["esc"]}.get(name) or []
    names = dict.fromkeys(next(iter(hotkeys.normalize_chord([k]))) for k in chord)
    return "[" + "+".join(KEY_NAMES.get(n, n.capitalize()) for n in names) + "]" if names else ""


def steps(app: Any, now: str = "") -> list[str]:
    """The steps that make sense for these settings, and the one it is at `now`: settings can change meanwhile."""
    return [name for name in STEPS if name != "notes" or name == now or app.notes_on()]


def _entry(app: Any, *callbacks: Any) -> tuple[int, str]:
    """(position, words) of an entry in the menu of the dot, so that the tour says what is really there."""
    return next((i, it[1]) for i, it in enumerate(app.menu_spec()) if it[0] in ("cmd", "check", "menu") and it[-1] in callbacks)


def _menu_entry(app: Any, name: str) -> int | None:
    """Where the entry is that a step shows in the menu of the dot."""
    if name == "pause" and not app.paused:
        return _entry(app, app.pause)[0]
    return _entry(app, app._sound_items)[0] if name == "bonus" else None


def page(app: Any, name: str, *, in_menu: bool = False) -> Page:
    """What the bubble says at this step, without what changes while somebody tries things out."""
    cfg = app.cfg
    ptt, cancel, repaste = (keys(cfg, k) for k in ("ptt", "cancel", "repaste"))
    twice = bool(cfg["hotkeys"].get("double_tap_toggle", True))
    if name == "welcome":
        return Page("This dot is LocalFlow", "It types what you say, in any program. Everything stays on this computer.",
                    note="This is a short tour of about two minutes.")
    if name == "dictate":
        return Page("Talk instead of typing", f"Hold {ptt}, talk, and let go. Try it and say:", say=SAMPLE, practice=True)
    if name == "longer":
        return Page("For longer texts", "Click the dot, talk, and click it again." + (f" Tapping {ptt} twice does the same." if twice else ""),
                    practice=True, rows=tuple(row for row in ((cancel, "cancels a recording"), (repaste, "pastes your last text again")) if row[0]))
    if name == "calls":
        opens = "opens" if cfg["call"].get("open_when_done", True) else "is saved"
        return Page("Captions for your calls", "Move the mouse over the dot and click the headphones. You see what both sides say, and the "
                    f"transcript {opens} when you stop.",
                    warning="Tell everyone on the call first, and get their consent.")
    if name == "notes":
        first = "" if app.notes_model.ready else f" The first click asks before it downloads the AI model ({app.notes_setup.total / 1e9:.1f} GB)."
        return Page("Notes after a call", "After a call, a notepad is beside the headphones. It drafts your work notes, and an e-mail to the caller.",
                    note=f"Check the drafts before you use them.{first}")
    if name == "pause":
        label = _entry(app, app.pause, app.resume)[1]
        if app.paused:
            return Page("LocalFlow is paused", f"Its memory is free now. To go on, right-click the dot and choose **{label}**.")
        if in_menu:
            return Page("Here it is", "This frees the memory that LocalFlow uses. In the same place, **Resume** brings it back in a few seconds.")
        return Page("Is the computer slow right now?", f"Right-click the dot and choose **{label}**. Resume brings it back in a few seconds.",
                    link="Open the menu")
    if name == "bonus":
        if in_menu:
            return Page("The sounds are here", "Quiet, medium, loud or off. LocalFlow plays the one that you choose.")
        files = (f"Turn audio or video into text: right-click the file, then **{explorer_menu.LABEL}**. Windows 11 has it under **Show more options**."
                 if explorer_menu.is_enabled() else
                 f"Turn audio or video into text: tick **{_entry(app, app.toggle_explorer_menu)[1]}** in the menu of the dot, and right-click the file.")
        return Page("Bonus features", files, rows=(
            ("**Sounds**", "make them quieter, louder, or switch them off"),
            ("**Pause**", "frees memory when the computer is slow"),
            ("**Games**", f"tick **{_entry(app, app.toggle_auto_pause)[1]}**"),
            ("**Phone**", f"dictate on an Android phone, with **{_entry(app, app.phone_setup)[1]}**")),
            note="Right-click the dot for these four.", link="Open the menu")
    longer = f"{ptt} twice" if twice else keys(cfg, "handsfree")
    rows = [(ptt, "hold it and talk"), (longer, "start and stop a longer text"), (cancel, "cancel a recording"), (repaste, "paste the last text again")]
    if app.llm_mon.ok:
        rows.insert(2, (keys(cfg, "polish"), "hold it and talk: AI improves the wording"))
    return Page("You are ready", "Right-click the dot for everything else: microphone, sound volume, start with Windows, pause.",
                rows=tuple(row for row in rows if row[0]), note=f"**{_entry(app, app.tour.show)[1]}** is in that menu too.")


def buttons(first: bool, last: bool) -> tuple[tuple[str, str], ...]:
    if last:
        return ("back", "Back"), ("next", "Done")
    return (("skip", "Skip the tour"),) + (() if first else (("back", "Back"),)) + (("next", "Next"),)


def full_page(app: Any, name: str, **kw: Any) -> Page:
    """With its number and its buttons."""
    names = steps(app, name)
    at = names.index(name)
    return replace(page(app, name, **kw), count=f"{at + 1} of {len(names)}", buttons=buttons(at == 0, at == len(names) - 1))


# ---------------------------------------------------------------- the tour
class Tour:
    def __init__(self, app: Any):
        self._app = app
        self.open = False
        self._state, self._since = "", 0.0
        self._took = 0.0  # seconds of the last recording
        self._active_until = 0.0  # when the last recording was over
        self._win = self._window = None
        self._name = ""
        self._layout = self._spot = self._shown = None  # _shown: (picture, its corner, the tip) on the screen
        self._away: set[str] = set()
        self._call_began = 0.0
        self._job = self._ring_job = None
        self._ringed: tuple | None = None  # what the ring is around
        self._status = ("", "", "")
        self._menu = None  # (entry, menu) on the screen while the menu is open at its step
        self._then = None  # what to do once the practice text has arrived
        self._lit = self._focus = self._pressed = ""
        self._in_field = False
        self._before = 0  # the window that had the keyboard
        self._esc_down = False
        self._begins = False  # a step begins, and its field may take the keyboard
        self._field_shown = False
        self._round = 0  # counts what is shown, so that late answers can be recognised

    # ------------------------------------------------------------------ any thread
    def offer(self) -> None:
        """At the start of the app: the tour for somebody who is new, as soon as nothing else is going on."""
        if self._app.cfg["ui"].get("show_tour") and self._app.pill.enabled:
            threading.Thread(target=self._wait_for_calm, name="tour", daemon=True).start()

    def _wait_for_calm(self) -> None:
        app = self._app
        for _ in range(int(PATIENCE_S / CALM_S)):
            time.sleep(CALM_S)
            if self.open:
                return
            if app.state in ("idle", "done") and not app.calls.busy and not winfocus.foreground().fullscreen:
                # closed in the middle, it comes once more, and not again after that
                self._remember("again" if app.cfg["ui"].get("show_tour") is True else False)
                app.pill.do(self._start)
                return

    def show(self) -> None:
        """From the menu."""
        if self._app.calls.busy:
            self._app.tray.notify("The tour can be shown after the call.")
        else:
            self._app.pill.do(lambda root, near: self._start(root, near, by_hand=True))

    def state(self, state: str) -> None:
        """What the app is doing now."""
        now = time.monotonic()
        before, lasted = self._state, now - self._since
        if state == before:
            return
        self._state, self._since = state, now
        if before in ACTIVE:
            self._active_until = now
        if self.open:
            self._app.pill.do(lambda *_: self.open and self._follow_state(before, state, lasted))

    def call(self, active: bool) -> None:
        if self.open:
            self._app.pill.do(lambda *_: self.open and self._follow_call(active))

    def fullscreen(self, on: bool) -> None:
        if self.open:
            self._app.pill.do(lambda *_: self.open and self._keep_away("fullscreen", on))

    def _remember(self, value: Any) -> None:
        cfg = self._app.cfg
        if cfg["ui"].get("show_tour") == value:
            return
        cfg["ui"]["show_tour"] = value
        try:
            oldconfig._write(self._app.cfg_path, cfg, {"show_tour": ("(?:true|false|again)", str(value).lower())})
        except OSError as e:
            log.warning("could not save that the tour was shown: %s", e)

    # ------------------------------------------------------------------ opening and closing
    @property
    def _pill(self):
        return self._app.pill

    def _start(self, root: Any, _near: int, by_hand: bool = False) -> None:
        if self.open:
            return
        if self._win is None:
            self._build(root)
        self._scale = self._pill._scale
        self._away.clear()
        self._shown = self._menu = self._then = self._ringed = None
        self._in_field, self._focus, self._lit = False, "", ""
        self.open = True
        self._pill.guide = self
        self._pill.appear()
        log.info("tour started")
        self._go(STEPS[0])
        if by_hand:
            self._take_keyboard(self._win)
            self._set_focus("next")
        if self._app.fullscreen.fullscreen:
            self._app.tray.notify("The tour starts when you leave the full-screen program.")
            self._keep_away("fullscreen", True)

    def close(self) -> None:
        """Seen or skipped: it does not come back by itself."""
        if not self.open:
            return
        self._give_back_focus()
        self.open = False
        self._round += 1
        self._field_away()
        self._ring_away()
        self._pill.hold(None)
        self._pill.guide = None
        self._pill.appear()
        self._remember(False)
        log.info("tour closed at %s", self._name)
        self._fade_out()

    def _build(self, root: Any) -> None:
        import tkinter as tk

        self._root = root
        self._win = tk.Toplevel(root)
        self._win.title(TITLE)
        self._window = ui.FlowBar._layered(self._win, 8, 8)
        self._ring_win = tk.Toplevel(root)
        self._ring = ui.FlowBar._layered(self._ring_win, 8, 8)
        _u32.SetWindowLongW(self._ring.hwnd, ui.GWL_EXSTYLE, _u32.GetWindowLongW(self._ring.hwnd, ui.GWL_EXSTYLE) | WS_EX_TRANSPARENT)
        self._field_win = tk.Toplevel(root, bg=tourart.FIELD)
        self._field_win.withdraw()
        self._field_win.title(TITLE)  # what the history calls the program a text went to
        self._field_win.overrideredirect(True)
        self._field_win.attributes("-topmost", True)
        size = -round(14 * self._pill._scale)
        self._field = tk.Text(self._field_win, bg=tourart.FIELD, fg=tourart.INK, insertbackground=tourart.INK, relief="flat", bd=0,
                              highlightthickness=0, wrap="word", font=("Segoe UI", size), padx=0, pady=0)
        self._field.pack(fill="both", expand=True)
        for w in (self._win, self._field):
            w.bind("<KeyPress-Escape>", self._escape)
            w.bind("<KeyRelease-Escape>", lambda _ev: setattr(self, "_esc_down", False))
        self._field.bind("<FocusIn>", lambda _ev: self._field_has(True))
        self._field.bind("<FocusOut>", lambda _ev: self._field_has(False))
        for key, way in (("<Tab>", 1), ("<Shift-Tab>", -1)):
            self._field.bind(key, lambda _ev, way=way: self._tab(way))
            self._win.bind(key, lambda _ev, way=way: self._tab(way))
        for key in ("<Return>", "<space>"):
            self._win.bind(key, lambda _ev: self._act(self._focus or "next", by_key=True))
        self._win.bind("<Right>", lambda _ev: self._act("next", by_key=True))
        self._win.bind("<Left>", lambda _ev: self._act("back", by_key=True))
        self._win.bind("<FocusIn>", lambda _ev: self._root.after(1, self._settle_keyboard))
        self._win.bind("<FocusOut>", lambda _ev: self._set_focus(""))
        self._win.bind("<Motion>", self._point)
        self._win.bind("<Leave>", lambda _ev: self._light(""))
        self._win.bind("<ButtonPress-1>", self._press)
        self._win.bind("<ButtonRelease-1>", self._release)

    # ------------------------------------------------------------------ from step to step
    def _go(self, name: str, by_key: bool = False) -> None:
        self._round += 1
        self._name, self._status, self._then, self._menu = name, ("", "", ""), None, None
        self._lit = ""
        practice = page(self._app, name).practice
        if practice and self._has_keyboard():  # the keyboard has to stay with the tour while the field is on its way
            self._win.focus_force()
        elif not practice and not by_key:
            self._give_back_focus()  # while the field still has it: Windows picks another window when that is hidden
        self._field_away()
        if practice:
            self._status = self._trouble()
            self._field.delete("1.0", "end")
        self._point_dot()
        self._begins = True
        self._render(moving=True)
        if by_key and not practice:
            self._set_focus("next")

    def _point_dot(self) -> None:
        """Open the dot for the step that is about one of its buttons."""
        wanted = POINTS_AT.get(self._name)
        if wanted is None:
            self._pill.hold(None)
            return
        app = self._app
        items = app.call_spec()
        at = next((i for i, (icon, _) in enumerate(items) if icon.startswith(wanted)), None)
        if at is None and wanted == "notes":  # there was no call yet
            items = [("headphones", app.start_call), ("transcript", app.open_last_call), ("notes", app.call_notes)]
            at = 2
        self._pill.hold(items, at)

    def _act(self, what: str, by_key: bool = False) -> str:
        if what == "link":
            self._link()
        elif what == "field":
            self._take_field()
        elif what in ("next", "back", "skip"):
            names = steps(self._app, self._name)
            to = names.index(self._name) + {"next": 1, "back": -1}.get(what, len(names))
            if to >= 0:
                self._leave(lambda: self._go(names[to], by_key) if to < len(names) else self.close())
        return "break"

    def _leave(self, then: Any) -> None:
        """A practice text must not end up in the window that gets the keyboard next."""
        if self._layout.practice and self._in_field:
            if self._state == "processing" and self._then is None:
                self._then = then
                return
            if self._state in ("listening", "handsfree"):
                self._app.cancel()
        self._then = None
        then()

    def _link(self) -> None:
        if self._name in ("pause", "bonus"):
            self._pill.popup(self._pill._x, self._pill._y)
        elif self._name in ("dictate", "longer"):
            items = next((it[2] for it in self._app.menu_spec() if it[:2] == ("menu", "Microphone")), None)
            if items:
                x, y = self._hit("link")[0], self._hit("link")[3]
                self._pill.popup(x, y, items() if callable(items) else items)

    # ------------------------------------------------------------------ the practice field
    def _trouble(self) -> tuple[str, str, str]:
        """Why trying it cannot work now, or nothing."""
        app = self._app
        if app.load_error:
            return "This does not work right now, so just read on.", "bad", ""
        if app.paused:
            return f"Paused. Right-click the dot: {_entry(app, app.resume)[1]}.", "bad", ""
        if not app.ready:
            return "LocalFlow is still loading. Try this in a moment.", "", ""
        if not audio.list_input_devices():
            return "There is no microphone, so just read on.", "bad", ""
        return "", "", ""

    def _say(self, text: str = "", mood: str = "", link: str = "") -> None:
        if self._status != (text, mood, link):
            self._status = (text, mood, link)
            self._render()

    def _say_later(self, ms: int, look: Any) -> None:
        now = self._round, self._state
        self._root.after(ms, lambda: self.open and (self._round, self._state) == now and look())

    def _follow_state(self, before: str, state: str, lasted: float) -> None:
        if not self._layout.practice:
            self._keep_away("recording", state in ACTIVE)
            if self._name == "pause":  # it may be paused now, or going again
                self._menu = None
                self._render(moving=True)
            return
        if state in ("listening", "handsfree") and self._status[1] and self._in_field:
            self._field.delete("1.0", "end")  # every try starts with an empty field
        if state == "listening":
            self._say("Listening. Let go of the keys when you are done.")
        elif state == "handsfree":
            self._say("Listening. Click the dot again when you are done.")
        elif state == "processing":
            self._took = lasted
            self._say("Writing ...")
        elif state == "done":
            self._say_later(200, self._look_at_field)
        elif state == "error" and before == "processing":
            self._say("That did not work. Try again, or just read on.", "bad")
        elif state == "error":
            self._say("The microphone does not work.", "bad", "Choose a microphone")
        elif before == "processing":
            if self._took * 1000 < 700:
                self._say("That was too short. Hold the keys while you talk.", "bad")
            else:
                self._say("Nothing was heard.", "bad", "Choose a microphone")
        elif before in ("listening", "handsfree"):
            tap = before == "listening" and lasted * 1000 <= self._app.tap_max_ms
            self._say_later(600, lambda: self._say("Hold the keys while you talk." if tap else "Cancelled. Nothing was typed.", "" if tap else "good"))
        else:
            self._say(*self._trouble())
        if state not in ACTIVE and self._then is not None:
            then, now = self._then, self._round
            self._root.after(300, lambda: self.open and self._round == now and self._leave(then))

    def _look_at_field(self) -> None:
        text = self._field.get("1.0", "end").strip()
        if not text:
            self._say("It went to another window. Click in here and try again.", "bad")
        elif "\n- " in text:
            self._say("That worked, and it made a list of it.", "good")
        else:
            self._say("That worked.", "good")

    def _take_field(self) -> None:
        """Put the real field on its drawing, and give it the keyboard."""
        self._show_field()
        self._take_keyboard(self._field_win)
        self._field.focus_set()

    def _take_keyboard(self, win: Any) -> None:
        self._note_front()
        win.focus_force()

    def _show_field(self) -> None:
        inner = round(tourart.FIELD_PAD * self._scale)
        left, top, right, bottom = self._hit("field")
        self._field_win.geometry(f"{right - left - 2 * inner}x{bottom - top - 2 * inner}+{left + inner}+{top + inner}")
        if not self._field_shown:
            self._field_shown = True
            self._field_win.deiconify()
            self._field_win.lift()

    def _field_away(self) -> None:
        self._in_field = self._field_shown = False
        self._field_win.withdraw()

    def _field_has(self, focus: bool) -> None:
        if self.open and self._layout is not None and self._layout.practice and focus != self._in_field:
            self._in_field = focus
            self._paint()
            if not focus:
                self._root.after(1, self._settle_keyboard)

    def _settle_keyboard(self) -> None:
        """Once the tour had the keyboard, Windows gives it to the bubble or the dot when they are clicked. It
        belongs in the field then, or back in the program it came from. `_focus`: somebody works with the keys."""
        if not self.open or self._in_field or self._focus or self._pill.in_menu or not self._has_keyboard():
            return
        if not self._layout.practice:
            self._give_back_focus()
        elif self._field_shown:
            self._take_field()

    def _note_front(self) -> None:
        now = _u32.GetForegroundWindow()
        if winfocus.window_pid(now) != ctypes.windll.kernel32.GetCurrentProcessId():
            self._before = now

    def _has_keyboard(self) -> bool:
        return _u32.GetForegroundWindow() in (self._window.hwnd, self._pill._window.hwnd, _u32.GetParent(self._field_win.winfo_id()))

    def _give_back_focus(self) -> None:
        """The program somebody was working in gets the keyboard back, if the tour still has it."""
        if self._has_keyboard() and self._before and _u32.IsWindowVisible(self._before):
            _u32.SetForegroundWindow(self._before)

    # ------------------------------------------------------------------ making way
    def _keep_away(self, why: str, on: bool) -> None:
        was = bool(self._away)
        (self._away.add if on else self._away.discard)(why)
        if bool(self._away) == was:
            return
        if self._away:
            self._round += 1
            self._begins = False
            self._give_back_focus()  # before anything is typed
            self._stop_moving()
            self._field_away()
            self._window.hide()
            self._ring_away()
            self._shown = None
            self._pill.hold(None)
        else:
            self._point_dot()
            self._render(moving=True)

    def _follow_call(self, active: bool) -> None:
        if active:
            self._call_began = time.monotonic()
            self._keep_away("call", True)
        elif time.monotonic() - self._call_began > SHORT_CALL_S:
            self.close()
        else:
            self._root.after(AFTER_CALL_MS, self._after_call)

    def _after_call(self) -> None:
        if not self.open or "call" not in self._away:
            return
        if self._app.calls.busy:
            self._root.after(AFTER_CALL_MS, self._after_call)
            return
        if self._name == "calls" and "notes" in steps(self._app):
            self._name = "notes"  # they have just seen what this step is about
        self._keep_away("call", False)

    # ------------------------------------------------------------------ called by the dot
    def follow(self) -> None:
        """The dot was moved."""
        if self.open and not self._away and self._layout is not None:
            self._stop_moving()
            self._spot = self._place()
            self._paint()
            self._put_ring(pulses=0)
            if self._layout.practice:
                self._show_field()

    def menu_opened(self) -> None:
        self._note_front()
        if self.open and _menu_entry(self._app, self._name) is not None and not self._away:
            now = self._round
            for ms in (40, 150, 400):  # until Windows has put it on the screen
                self._root.after(ms, lambda: self.open and self._round == now and self._menu is None and self._find_menu())

    def _find_menu(self) -> None:
        hwnd = _u32.FindWindowW(MENU_CLASS, None)
        if not hwnd or not _u32.IsWindowVisible(hwnd) or winfocus.window_pid(hwnd) != ctypes.windll.kernel32.GetCurrentProcessId():
            return
        entry, whole = wintypes.RECT(), wintypes.RECT()
        menu = _u32.SendMessageW(hwnd, MN_GETHMENU, 0, 0)
        if menu and _u32.GetMenuItemRect(None, menu, _menu_entry(self._app, self._name), ctypes.byref(entry)) \
                and _u32.GetWindowRect(hwnd, ctypes.byref(whole)):
            self._menu = tuple((r.left, r.top, r.right, r.bottom) for r in (entry, whole))
            self._render(moving=True)

    def menu_closed(self) -> None:
        self._root.after(50, self._settle_keyboard)
        if self.open and self._menu is not None:
            x, y = self._root.winfo_pointerxy()
            pressed = self._under(SimpleNamespace(x_root=x, y_root=y)) if _u32.GetAsyncKeyState(VK_LBUTTON) & 0x8000 else ""
            self._menu = None
            if pressed:  # the click closed the menu, and Windows does not pass it on
                self._act(pressed)
            else:
                self._render(moving=True)

    # ------------------------------------------------------------------ mouse and keyboard
    def _hit(self, name: str) -> tourart.Rect:
        x, y = self._spot.x, self._spot.y
        a, b, c, d = self._layout.hits[name]
        return a + x, b + y, c + x, d + y

    def _under(self, ev: Any) -> str:
        for name in self._layout.hits:
            left, top, right, bottom = self._hit(name)
            if left <= ev.x_root < right and top <= ev.y_root < bottom:
                return name
        return ""

    def _point(self, ev: Any) -> None:
        self._light(self._under(ev))

    def _light(self, name: str) -> None:
        if self.open and name != self._lit:
            self._lit = name
            self._win.configure(cursor={"": "", "field": "xterm"}.get(name, "hand2"))
            self._paint()

    def _press(self, ev: Any) -> None:
        self._note_front()
        self._pressed = self._under(ev)

    def _release(self, ev: Any) -> None:
        pressed, self._pressed = self._pressed, ""
        if self.open and pressed and pressed == self._under(ev):
            self._act(pressed)

    def _tab(self, way: int) -> str:
        order = [name for name in ("field", "link", "next", "back", "skip") if name in self._layout.hits]
        now = "field" if self._in_field else self._focus
        to = order[(order.index(now) + way) % len(order)] if now in order else order[0]
        if to == "field":
            self._take_field()
        else:
            self._win.focus_force()
            self._set_focus(to)
        return "break"

    def _set_focus(self, name: str) -> None:
        if name != self._focus:
            self._focus = name
            if self.open and not self._away:
                self._paint()

    def _escape(self, _ev: Any) -> str:
        """Esc closes the tour, unless there is a recording for it to throw away. The app sees the key on
        another thread, so look a moment later which of the two it was."""
        if not self._esc_down:
            self._esc_down = True
            now, pressed = self._round, time.monotonic()
            busy = self._state in ACTIVE

            def look() -> None:
                if self.open and self._round == now and not busy and self._state not in ACTIVE and pressed - self._active_until > ESC_S:
                    self.close()

            self._root.after(150, look)
        return "break"

    # ------------------------------------------------------------------ on the screen
    def _target(self) -> tuple[tourart.Rect, tourart.Rect]:
        """What to point at, and what to leave free."""
        if self._menu is not None:
            return self._menu
        pill, s = self._pill, self._scale
        r, way = dotart.SIZE / 2 * s, 1 if pill._side == "right" else -1
        far = way * dotart.CELL * dotart.MAX_ITEMS * s  # where its buttons are or will be
        x = pill._x + (way * dotart.CELL * (pill.pointed + 1) * s if pill.pointed is not None else 0)
        return tuple(tuple(round(v) for v in box) for box in (
            (x - r, pill._y - r, x + r, pill._y + r),
            (pill._x + min(0, far) - r, pill._y - r, pill._x + max(0, far) + r, pill._y + r)))

    def _place(self) -> tourart.Spot:
        pill = self._pill
        screen = winfocus.monitor_rect(pill._window.hwnd, without_taskbar=True) or pill._screen()
        free = ("left", "right") if pill._side == "right" else ("right", "left")
        sides = ("right", "left", "above", "below") if self._menu is not None else ("above", "below", *free)
        target, keep = self._target()
        return tourart.place(self._layout.width, self._layout.height, target, keep, screen, self._scale, sides)

    def _render(self, moving: bool = False) -> None:
        if self._away:
            return  # when it comes back
        self._stop_moving()
        words = full_page(self._app, self._name, in_menu=self._menu is not None)
        if words.practice:
            words = replace(words, **dict(zip(("status", "mood", "link"), self._status)))
        self._layout = tourart.lay_out(words, self._scale)
        self._spot = self._place()
        if moving and animations_wanted():
            self._move()
        else:
            self._arrive()

    def _picture(self) -> Image.Image:
        return tourart.draw(self._layout, self._spot, lit=self._lit, focus=self._focus, in_field=self._in_field)

    def _paint(self) -> None:
        """The bubble as it is, where it is."""
        if self._layout is None or self._away or self._job is not None:
            return  # or on its way, and painted when it arrives
        picture, at = self._picture(), tourart.corner(self._layout, self._spot)
        self._shown = picture, at, tourart.tip(self._layout, self._spot)
        self._window.resize(*picture.size)
        self._window.paint(picture, *at)

    def _arrive(self) -> None:
        self._job = None
        begins, self._begins = self._begins, False
        self._paint()
        self._window.show()
        self._put_ring()
        if self._layout.practice:
            if begins:
                self._take_field()
                self._root.after(80, lambda: self.open and not self._in_field and not self._status[0] and self._layout.practice
                                 and self._say("Click into the field first."))
            else:
                self._show_field()

    def _move(self) -> None:
        """Slide to the new place, while the old words melt into the new ones."""
        new, at = self._picture(), tourart.corner(self._layout, self._spot)
        tip = tourart.tip(self._layout, self._spot)
        old, old_at, old_tip = self._shown or (Image.new("RGBA", new.size), at, (tip[0], tip[1] + round(10 * self._scale)))
        dx, dy = tip[0] - old_tip[0], tip[1] - old_tip[1]
        start = at[0] - dx, at[1] - dy  # where the new one would be with its tip on the old place
        left, top = min(old_at[0], start[0]), min(old_at[1], start[1])
        size = (max(old_at[0] + old.width, start[0] + new.width) - left, max(old_at[1] + old.height, start[1] + new.height) - top)

        def spread(picture: Image.Image, corner: tuple[int, int]) -> Image.Image:
            whole = Image.new("RGBA", size)
            whole.paste(picture, (corner[0] - left, corner[1] - top))
            return whole.convert("RGBa")  # with this kind of transparency two pictures mix correctly

        before, after = spread(old, old_at), spread(new, start)
        self._window.resize(*size)
        if self._ringed != self._target()[0]:
            self._ring_away()
        began = time.monotonic()

        def frame() -> None:
            now = time.monotonic()
            done = (now - began) / MOVE_S
            if done >= 1:
                self._arrive()
                return
            k = dotart.ease(done)
            self._window.paint(Image.blend(before, after, k), round(left + dx * k), round(top + dy * k))
            self._job = self._root.after(self._rest(now), frame)

        frame()
        self._window.show()

    @staticmethod
    def _rest(began: float) -> int:
        """Milliseconds from the end of a frame to the next one. Drawing it took a part of its time."""
        return max(1, int((began + FRAME_S - time.monotonic()) * 1000))

    def _put_ring(self, pulses: int = PULSES) -> None:
        """A ring around what the bubble points at. It swells a few times to be seen, and then stands still."""
        target, s = self._target()[0], self._scale
        if self._menu is not None:  # inside the entry, clear of its neighbours
            inset = round((tourart.RING + 1) * s)
            target = target[0] + inset, target[1] + inset, target[2] - inset, target[3] - inset
        if target == self._ringed:
            return
        self._ring_away()
        self._ringed = target
        width, height, room = target[2] - target[0], target[3] - target[1], round(tourart.RING_ROOM * s)
        corner, began = 4.0 if self._menu is not None else dotart.SIZE / 2, time.monotonic()
        self._ring.resize(width + 2 * room, height + 2 * room)

        def frame() -> None:
            done = (time.monotonic() - began) / PULSE_S
            still = done >= pulses or not animations_wanted()
            swell = 0.0 if still else 0.5 - 0.5 * math.cos(2 * math.pi * done)
            self._ring.paint(tourart.ring(width, height, corner, s, swell), target[0] - room, target[1] - room)
            self._ring_job = None if still else self._root.after(ui.FlowBar.STATE_FRAME_MS, frame)

        frame()
        ui.no_activate(self._pill._root)  # the dot may be on the taskbar, which can have come in front of it
        self._ring.show()
        _u32.SetWindowPos(self._ring.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # above the menu too; NOSIZE|NOMOVE|NOACTIVATE

    def _ring_away(self) -> None:
        if self._ring_job is not None:
            self._root.after_cancel(self._ring_job)
            self._ring_job = None
        self._ringed = None
        self._ring.hide()

    def _stop_moving(self) -> None:
        if self._job is not None:
            self._root.after_cancel(self._job)
            self._job = None

    def _fade_out(self) -> None:
        self._stop_moving()
        shown, self._shown = self._shown, None
        if shown is None or not animations_wanted():
            self._window.hide()
            return
        picture, at = shown[0].convert("RGBa"), shown[1]
        nothing, began = Image.new("RGBa", picture.size), time.monotonic()
        self._window.resize(*picture.size)

        def frame() -> None:
            now = time.monotonic()
            done = (now - began) / (MOVE_S / 2)
            if done >= 1 or self.open:
                self._job = None
                if not self.open:
                    self._window.hide()
                return
            self._window.paint(Image.blend(picture, nothing, done), *at)
            self._job = self._root.after(self._rest(now), frame)

        frame()
