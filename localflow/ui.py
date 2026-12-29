"""Tray icon (pystray, main thread) + always-visible "Flow Dot" (tkinter, own thread).

Flow Dot: a small round status light, always on top, draggable (position persisted in config.yaml).
Left-click toggles hands-free dictation, right-click opens a menu mirroring the tray menu. The mark in
it changes shape with the state, see dotart.py. While the mouse is over it, it opens into a pill with
the call buttons, and a lit red rim means a call is being transcribed.
It carries the WS_EX_NOACTIVATE extended style so clicking it never steals keyboard focus from
the text field the user is dictating into.

Both menus are built from one "menu spec" supplied by the app:
    ("label", text)                      disabled header
    ("sep",)
    ("cmd", text, callback)
    ("check", text, is_checked_fn, callback)
    ("radio", text, is_checked_fn, callback)
    ("menu", text, items_or_callable_returning_items)
"""
from __future__ import annotations

import ctypes
import io
import logging
import math
import queue
import threading
import time
from typing import Callable

from PIL import Image, ImageDraw

from . import __version__, dotart, iconart
from .layered import LayeredWindow, animations_wanted, on_a_monitor
from .winfocus import monitor_rect

log = logging.getLogger("localflow.ui")

# state -> (accent colour, label used by the tray tooltip / legacy callers)
STATES = {
    "loading": ("#3b82f6", "load"),
    "idle": ("#6b7280", "Flow"),
    "listening": ("#ef4444", "REC"),
    "handsfree": ("#f97316", "hands-free"),
    "processing": ("#3b82f6", "…"),
    "done": ("#22c55e", "✓"),
    "error": ("#ef4444", "ERR"),
    "paused": ("#6b7280", "paused"),  # hollow grey ring: engines unloaded, GPU free
}
ACTIVE_STATES = ("listening", "handsfree", "processing")  # the only states that animate
HANDSFREE_PULSE = ("#f97316", "#fb923c", "#ef4444")  # orange -> bright orange -> red, cycled
BG = "#1f2937"
TEXT, BUTTON, BUTTON_HOVER = "#f9fafb", "#374151", "#4b5563"
FLOW_BLUE = "#2563eb", "#3b82f6"  # the button that goes on, and under the pointer
QUIET, LOUD = 0.0008, 0.08  # microphone level (RMS) that shows as nothing and as full

WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WM_RBUTTONUP = 0x0205
GWL_EXSTYLE = -20
SYSTEM_DPI_AWARE = -2
SM_CXSMICON = 49
OFFSCREEN = -32000


def small_icon_size() -> int:
    """How many pixels an icon in the taskbar has on this screen: 16 at 100%, 24 at 150%."""
    try:
        u32 = ctypes.WinDLL("user32")
        u32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        before = u32.SetThreadDpiAwarenessContext(SYSTEM_DPI_AWARE)
        try:
            return max(16, u32.GetSystemMetrics(SM_CXSMICON))
        finally:
            u32.SetThreadDpiAwarenessContext(before)
    except Exception as e:
        log.debug("icon size: %s", e)
        return 16


def icon_handle(picture: Image.Image) -> int:
    """A Windows icon that shows this picture pixel by pixel, or 0."""
    png = io.BytesIO()
    picture.save(png, "PNG")
    make = ctypes.WinDLL("user32").CreateIconFromResourceEx
    make.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32, ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
    make.restype = ctypes.c_void_p
    return make(png.getvalue(), len(png.getvalue()), 1, 0x00030000, *picture.size, 0) or 0


def no_activate(win) -> int:
    """Keep clicks on a Tk window from taking the keyboard focus, and keep it on top. Returns its
    window handle, or 0 when that did not work. Call it before the window is first shown."""
    try:
        u32 = ctypes.windll.user32
        hwnd = u32.GetParent(win.winfo_id()) or win.winfo_id()
        style = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        u32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
        # HWND_TOPMOST re-assert without activating
        u32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # NOSIZE|NOMOVE|NOACTIVATE
        return hwnd
    except Exception as e:
        log.debug("WS_EX_NOACTIVATE failed: %s", e)
        return 0


def sharp_on_scaled_displays() -> None:
    """Windows of the calling thread are drawn in real pixels instead of being enlarged by Windows."""
    try:
        u32 = ctypes.WinDLL("user32")
        u32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u32.SetThreadDpiAwarenessContext(SYSTEM_DPI_AWARE)
    except Exception as e:
        log.debug("DPI awareness: %s", e)


def loudness(level: float) -> float:
    """0 to 1 for the level of the microphone, by ear: a quiet voice moves the dot visibly too."""
    return min(1.0, max(0.0, math.log10(max(level, 1e-6) / QUIET) / math.log10(LOUD / QUIET)))


def towards(value: float, target: float, step: float) -> float:
    return min(target, value + step) if value < target else max(target, value - step)


def flat_button(tk, parent, text: str, command: Callable[[], None], font=("Segoe UI", 9),
                colours: tuple[str, str] = (BUTTON, BUTTON_HOVER)):
    """A clickable label that lights up under the pointer. Unlike a Button it never takes focus."""
    b = tk.Label(parent, text=text, bg=colours[0], fg=TEXT, font=font, padx=9, pady=2, cursor="hand2")

    def click(_ev) -> None:
        try:
            command()
        except Exception:
            log.exception("button failed")

    b.bind("<Enter>", lambda _ev: b.configure(bg=colours[1]))
    b.bind("<Leave>", lambda _ev: b.configure(bg=colours[0]))
    b.bind("<ButtonRelease-1>", click)
    return b


def _resolve(items):
    return list(items() if callable(items) else items)


# ---------------------------------------------------------------------- Flow Dot
class FlowBar:
    """The overlay (kept under its historical name): the dot, which opens into a pill with the call
    buttons while the mouse is over it. What it looks like is decided in dotart.py."""

    HOVER_MS, LEAVE_MS = 120, 400
    OPEN_S, CLOSE_S = 0.22, 0.20
    CALL_FADE_S, GLOW_S = 0.25, 0.10
    HINT_MS = 700  # how long the pointer rests on a button before its name appears
    FRAME_MS = 10  # while it opens or closes; Windows rounds this up to its own clock
    STATE_FRAME_MS = 33  # while a state is animated
    SAVED_AS = 11  # pill_x and pill_y are this far left of and above the centre of the dot, at 96 dpi

    def __init__(
        self,
        ui_cfg: dict,
        *,
        on_click: Callable[[], None],
        on_moved: Callable[[int, int], None],
        menu_spec: Callable[[], list],
        call_spec: Callable[[], list[tuple[str, Callable[[], None]]]] | None = None,
        enabled: bool = True,
    ):
        self.cfg = ui_cfg
        self.enabled = enabled
        self.on_click = on_click
        self.on_moved = on_moved
        self.menu_spec = menu_spec
        self.call_spec = call_spec  # buttons beside the dot: (name of an icon in dotart, callback)
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._root = None
        self._window: LayeredWindow | None = None
        self._scale = 1.0
        self._x = self._y = 0  # centre of the dot on the screen
        self._state = "loading"
        self._since = time.monotonic()  # when that state began
        self._level = 0.0
        self._loudness = 0.0
        self._before: str | None = None  # the state before that one
        self._ran = 0.0  # and how long it had lasted
        self._in_call = False
        self._call_lit = 0.0
        self._drag = None
        self._hide_job = None
        self._items: list[tuple[str, Callable[[], None]]] = []
        self._side = "right"
        self._open = False
        self._expand = 0.0  # 0 = just the dot, 1 = fully open
        self._expand_from = (0.0, 0.0)  # how far open it was, and when it began to move
        self._glow = [0.0] * dotart.MAX_ITEMS  # how far the pointer has lit each button
        self._hover_item: int | None = None
        self._pressed: int | None = None
        self._hover_job = None
        self._hint: LayeredWindow | None = None
        self._hint_job = None
        self._hint_shown = False
        self._frame_job = None
        self._frame_at = 0.0
        self._left_at = 0.0  # when the pointer was last seen on the dot
        self.in_menu = False
        self.guide = None  # the tour while it is open: it shows the dot, and wants to know when it moves
        self._held: list | None = None  # what the tour shows beside the dot, which stays open for it ...
        self.pointed: int | None = None  # ... and the button it points at
        self._suppressed = False  # hidden because a fullscreen app is in front (independent of `enabled`)

    # ------------------------------------------------------------------ public (thread-safe)
    def start(self) -> None:
        if self._thread:
            self._q.put(("show", None))
            return
        self._thread = threading.Thread(target=self._run, name="flowbar", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._q.put(("quit", None))

    def hide(self) -> None:
        self._q.put(("hide", None))

    def set_suppressed(self, suppressed: bool) -> None:
        """Withdraw while a fullscreen app is in front (hide_when_fullscreen); restore afterwards."""
        self._q.put(("suppress", bool(suppressed)))

    def set_state(self, state: str, lasting: bool = False) -> None:
        """An error goes back to idle by itself after a moment, unless it is `lasting`."""
        self._q.put(("state", (state, lasting)))

    def set_level(self, level: float) -> None:
        self._level = level

    def set_call(self, active: bool) -> None:
        self._q.put(("call", bool(active)))

    def refresh(self) -> None:
        """Ask for the buttons again, in case the pill is open."""
        self._q.put(("items", None))

    def do(self, make: Callable[[object, int], None]) -> None:
        """Call `make` with the Tk root and the window of the dot, on their thread, to open another window."""
        self._q.put(("do", make))

    # ------------------------------------------------------------------ tk thread
    def _run(self) -> None:
        try:
            import tkinter as tk
        except Exception as e:  # pragma: no cover
            log.error("tkinter unavailable, Flow Bar disabled: %s", e)
            return
        sharp_on_scaled_displays()
        root = tk.Tk()
        # without a console an error in a menu entry or a click would be gone
        root.report_callback_exception = lambda *error: log.error("a click failed", exc_info=error)
        self._build(root)
        self._place_initial()
        self._paint()
        if self.enabled:
            self._show()
        self._root.after(40, self._poll)
        self._root.mainloop()

    def _build(self, root) -> None:
        """The window keeps one size, big enough for the open pill on either side of the dot. What is
        not painted is transparent and lets the mouse through."""
        import tkinter as tk

        self._tk, self._root = tk, root
        self._scale = root.winfo_fpixels("1i") / 96
        self._half_w, self._half_h = dotart.reach(self._scale)
        self._window = self._layered(root, 2 * self._half_w, 2 * self._half_h)
        self._hint = self._layered(tk.Toplevel(root), *(round(side * self._scale) for side in dotart.HINT_SIZE))
        root.bind("<ButtonPress-1>", self._press)
        root.bind("<B1-Motion>", self._motion)
        root.bind("<ButtonRelease-1>", self._release)
        root.bind("<ButtonPress-3>", self._popup)
        root.bind("<Enter>", self._hover)
        root.bind("<Motion>", self._hover)
        root.bind("<Leave>", self._unhover)

    @staticmethod
    def _layered(win, width: int, height: int) -> LayeredWindow:
        """Make `win` a hidden, always-on-top window that never takes the focus and shows pictures."""
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry(f"{width}x{height}+{OFFSCREEN}+{OFFSCREEN}")
        win.update_idletasks()
        hwnd = no_activate(win)  # clicks must not move the keyboard focus away from the user's text field
        win.deiconify()  # far outside the screen until the first picture is there
        win.update()
        window = LayeredWindow(hwnd, width, height)
        window.hide()
        return window

    def appear(self) -> None:
        """Show the dot, or hide it if it is switched off."""
        if self._suppressed or not (self.enabled or self.guide):
            self._shut()
            self._window.hide()
        else:
            self._show()

    def _show(self) -> None:
        self._window.show()
        no_activate(self._root)  # and on top again

    def _place_initial(self) -> None:
        x, y = self.cfg.get("pill_x"), self.cfg.get("pill_y")
        if isinstance(x, int) and isinstance(y, int):
            self._x, self._y = round((x + self.SAVED_AS) * self._scale), round((y + self.SAVED_AS) * self._scale)
            if on_a_monitor(self._x, self._y):
                return
        self._x = self._root.winfo_screenwidth() // 2
        self._y = self._root.winfo_screenheight() - round(83 * self._scale)

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self._q.get_nowait()
                if kind == "quit":
                    self._root.quit()
                    return
                if kind == "state":
                    self._apply_state(*payload)
                elif kind in ("call", "items"):
                    if kind == "call":
                        self._in_call = payload
                        self.hold(None)
                    if self._open and not self._held:
                        self._items = self.call_spec()  # other buttons now
                    self._paint()
                elif kind == "do":
                    try:
                        payload(self._root, self._window.hwnd)
                    except Exception:
                        log.exception("a window could not be opened")
                elif kind == "hide":
                    if self.guide:
                        self.guide.close()
                    self._shut()
                    self._window.hide()
                elif kind == "show":
                    if not self._suppressed:
                        self._show()
                elif kind == "suppress":
                    self._suppressed = payload
                    if payload:
                        self._shut()
                        self._window.hide()
                    elif self.enabled or self.guide:
                        self._show()
        except queue.Empty:
            pass
        self._root.after(60 if self._state in ACTIVE_STATES else 100, self._poll)

    def _apply_state(self, state: str, lasting: bool = False) -> None:
        if self._hide_job:
            self._root.after_cancel(self._hide_job)
            self._hide_job = None
        if state != self._state:
            now = time.monotonic()
            self._before, self._ran = self._state, now - self._since
            self._state, self._since = state, now
        if state in ("done", "error") and not lasting:
            self._hide_job = self._root.after(1000 if state == "done" else 2500, lambda: self._apply_state("idle"))
        self._paint()

    # ------------------------------------------------------------------ painting
    def _paint(self) -> None:
        if self._window is None:
            return
        now = time.monotonic()
        picture = dotart.draw(
            self._state, now - self._since, before=self._before if animations_wanted() else None,
            ran=self._ran, level=self._loudness, call=self._call_lit, expand=self._expand, items=[name for name, _ in self._items],
            glow=self._glow, pressed=self._pressed if self._pressed == self._hover_item else None, side=self._side,
            scale=self._scale)
        self._window.paint(picture, self._x - self._half_w, self._y - self._half_h)
        if self._frame_job is None:
            wait = self._next_frame_ms(now)
            if wait:
                self._frame_at = now
                self._frame_job = self._root.after(wait, self._frame)

    def _next_frame_ms(self, now: float) -> int:
        """0 when the picture stays as it is: a dot that does not move costs nothing."""
        if self._suppressed or not (self.enabled or self.guide):
            return 0
        lit = [float(i in (self._hover_item, self.pointed)) for i in range(len(self._glow))]
        if self._expand != self._open or self._call_lit != self._in_call or self._glow != lit:
            return self.FRAME_MS
        if self._open and any(name in dotart.WAITING for name, _ in self._items) and animations_wanted():
            return self.STATE_FRAME_MS
        since = now - self._since
        return (self.FRAME_MS if since < dotart.MORPH_S else self.STATE_FRAME_MS) if dotart.moves(self._state, since) else 0

    def _frame(self) -> None:
        self._frame_job = None
        now = time.monotonic()
        step = now - self._frame_at if animations_wanted() else 1.0
        start, began = self._expand_from
        done = min(1.0, (now - began) / (self.OPEN_S if self._open else self.CLOSE_S)) if step < 1.0 else 1.0
        self._expand = start + (self._open - start) * dotart.ease(done) if done < 1 else float(self._open)
        self._call_lit = towards(self._call_lit, float(self._in_call), step / self.CALL_FADE_S)
        self._glow = [towards(g, float(i in (self._hover_item, self.pointed)), step / self.GLOW_S) for i, g in enumerate(self._glow)]
        target = loudness(self._level) if self._state in ("listening", "handsfree") else 0.0
        # up at once, down slowly, like the needle of a level meter
        self._loudness += (target - self._loudness) * min(1.0, step * (30 if target > self._loudness else 9))
        self._paint()

    def _move_to(self, opened: bool) -> None:
        if opened != self._open:
            self._open = opened
            self._expand_from = (self._expand, time.monotonic())

    # ------------------------------------------------------------------ hover
    def _over(self, ev) -> int | None:
        """The button under the pointer."""
        if not self._open or self._expand < 0.6:
            return None
        return dotart.item_at(ev.x_root - self._x, ev.y_root - self._y, len(self._items), self._side, self._scale)

    def _hover(self, ev) -> None:
        if self._drag:
            return
        if not self._open and self.call_spec and self._hover_job is None:
            self._hover_job = self._root.after(self.HOVER_MS, self._unfold)
        self._point_at(self._over(ev))

    def _point_at(self, item: int | None) -> None:
        if item != self._hover_item:
            self._hover_item = item
            self._root.configure(cursor="hand2" if item is not None else "")
            self._paint()
            self._plan_hint()

    def _plan_hint(self) -> None:
        """Name the button the pointer rests on; at once when the name of its neighbour is showing."""
        if self._hint_job is not None:
            self._root.after_cancel(self._hint_job)
            self._hint_job = None
        if self._hover_item is None or self._pressed is not None:
            if self._hint_shown:
                self._hint_shown = False
                self._hint.hide()
        else:
            self._hint_job = self._root.after(1 if self._hint_shown else self.HINT_MS, self._show_hint)

    def _show_hint(self) -> None:
        self._hint_job = None
        if self._hover_item is None or self._hover_item >= len(self._items):
            return
        left, top, right, bottom = self._screen()
        x = self._x + round(dotart.CELL * (self._hover_item + 1) * self._scale) * (1 if self._side == "right" else -1)
        x = min(max(x - self._hint.width // 2, left), right - self._hint.width)
        gap = round(16 * self._scale)
        y = self._y - gap - self._hint.height
        if y < top or self.guide and self._y + gap + self._hint.height <= bottom:  # its bubble is usually above
            y = self._y + gap
        self._hint.paint(dotart.hint(self._items[self._hover_item][0], self._scale), x, y)
        self._hint.show()
        self._hint_shown = True

    def _unhover(self, _ev) -> None:
        if self._hover_job is not None:
            self._root.after_cancel(self._hover_job)
            self._hover_job = None
        self._point_at(None)

    def _unfold(self) -> None:
        self._hover_job = None
        items = self._held or self.call_spec()
        if not items or self._drag:
            return
        self._items = items
        if self._expand == 0.0:
            _left, _top, right, _bottom = self._screen()
            room = dotart.width(dotart.MAX_ITEMS if self._held else len(items), self._scale)
            self._side = "left" if self._x + room > right else "right"
        self._left_at = time.monotonic()
        if not self._open:
            self._move_to(True)
            self._root.after(60, self._watch_pointer)
        self._paint()

    def hold(self, items: list | None, pointed: int | None = None) -> None:
        """For the tour: stay open with these buttons, one of them lit, or (None) close as usual."""
        had, self._held, self.pointed = self._held, items, pointed
        if not items:
            if had:
                self._left_at = time.monotonic()
                self._watch_pointer()
                self._paint()
            return
        if self._open:  # more or fewer buttons than now: it stretches or shrinks from the length it has
            self._expand *= len(self._items) / len(items)
            self._expand_from = (self._expand, time.monotonic())
        self._unfold()

    def _screen(self) -> tuple[int, int, int, int]:
        """Edges of the monitor the dot is on."""
        return monitor_rect(self._window.hwnd) or (0, 0, self._root.winfo_screenwidth(), self._root.winfo_screenheight())

    def _pointer(self) -> tuple[int, int]:
        return self._root.winfo_pointerxy()

    def _watch_pointer(self) -> None:
        if not self._open or self._held:
            return
        px, py = self._pointer()
        if dotart.covers(px - self._x, py - self._y, len(self._items), self._side, self._scale):
            self._left_at = time.monotonic()
        if time.monotonic() - self._left_at >= self.LEAVE_MS / 1000:
            self._fold()
        else:
            self._root.after(60, self._watch_pointer)

    def _fold(self) -> None:
        self._unhover(None)
        self._pressed = None
        self._move_to(False)
        self._paint()

    def _shut(self) -> None:
        """Close without the animation, for a dot that is about to be hidden."""
        self._fold()
        self._expand, self._expand_from = 0.0, (0.0, 0.0)

    # ------------------------------------------------------------------ mouse
    def _press(self, ev) -> None:
        self._pressed = self._over(ev)
        if self._pressed is None:
            self._drag = (ev.x_root, ev.y_root, self._x, self._y, False)
        self._plan_hint()
        self._paint()

    def _motion(self, ev) -> None:
        if not self._drag:
            self._point_at(self._over(ev))  # sliding off a pressed button takes the press back
            return
        sx, sy, x, y, moved = self._drag
        dx, dy = ev.x_root - sx, ev.y_root - sy
        if moved or abs(dx) > 3 * self._scale or abs(dy) > 3 * self._scale:
            self._drag = (sx, sy, x, y, True)
            self._x, self._y = x + dx, y + dy
            if self._open or self._hover_job is not None:
                self._fold()
            else:
                self._paint()
            if self.guide:
                self.guide.follow()

    def _release(self, ev) -> None:
        drag, self._drag = self._drag, None
        pressed, self._pressed = self._pressed, None
        action = None
        if pressed is not None:
            if pressed == self._over(ev) and pressed < len(self._items):
                action = self._items[pressed][1]
                self._fold()
            else:
                self._paint()
        elif drag and drag[4]:
            def action():
                self.on_moved(round(self._x / self._scale) - self.SAVED_AS, round(self._y / self._scale) - self.SAVED_AS)
        elif drag:
            action = self.on_click
        if action is not None:
            try:
                action()
            except Exception:
                log.exception("the dot could not do that")
        if self._held:
            self._unfold()
            self.guide.follow()

    def _popup(self, ev) -> None:
        self.popup(ev.x_root, ev.y_root)

    def popup(self, x: int, y: int, items: list | None = None) -> None:
        """Open the menu, or one with other `items`."""
        self._fold()
        tk = self._tk
        try:
            menu = self._build_menu(tk.Menu(self._root, tearoff=0), items or self.menu_spec())
            if self.guide and not items:
                self.guide.menu_opened()
            self.in_menu = True
            menu.tk_popup(x, y)
        except Exception:
            log.exception("popup menu failed")
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
            self.in_menu = False
            if self.guide:
                self.guide.menu_closed()
            if self._held:
                self._unfold()

    def _build_menu(self, menu, items):
        tk = self._tk
        for it in items:
            kind = it[0]
            if kind == "sep":
                menu.add_separator()
            elif kind == "label":
                menu.add_command(label=it[1], state="disabled")
            elif kind == "cmd":
                menu.add_command(label=it[1], command=it[2])
            elif kind in ("check", "radio"):
                on = False
                try:
                    on = bool(it[2]())
                except Exception:
                    pass
                mark = ("● " if on else "○ ") if kind == "radio" else ("☑ " if on else "☐ ")
                menu.add_command(label=mark + it[1], command=it[3])
            elif kind == "menu":
                sub = tk.Menu(menu, tearoff=0)
                self._build_menu(sub, _resolve(it[2]))
                menu.add_cascade(label=it[1], menu=sub)
        return menu


# ---------------------------------------------------------------------- tray
class Tray:
    def __init__(self, menu_spec: Callable[[], list]):
        import pystray

        self._pystray = pystray
        self.menu_spec = menu_spec
        size = small_icon_size()
        self._icons = {s: iconart.tray_icon(s, size) for s in STATES}
        self._state = "loading"
        self.icon = pystray.Icon(
            "LocalFlow", self._icons["loading"], f"LocalFlow {__version__} — loading", menu=pystray.Menu(self._items)
        )

        self._keep_menu_current()
        self._keep_icon_sharp()

    def _keep_icon_sharp(self) -> None:
        """pystray makes an icon of 32 pixels, which Windows then shrinks. Hand over one that already fits."""
        theirs = getattr(self.icon, "_assert_icon_handle", None)
        if theirs is None or not hasattr(self.icon, "_icon_handle"):
            return

        def make() -> None:
            if not self.icon._icon_handle:
                try:
                    self.icon._icon_handle = icon_handle(self.icon.icon) or None
                except Exception as e:
                    log.debug("tray icon: %s", e)
                theirs()  # does nothing when there is one

        self.icon._assert_icon_handle = make

    def _keep_menu_current(self) -> None:
        """pystray builds the menu once and shows that again. Build it when it is opened instead, or it
        offers to start a call that is already running."""
        handlers = getattr(self.icon, "_message_handlers", {})
        for message, handler in list(handlers.items()):
            if handler == getattr(self.icon, "_on_notify", None):
                def on_notify(wparam, lparam, handler=handler):
                    if lparam == WM_RBUTTONUP:
                        self.icon.update_menu()
                    return handler(wparam, lparam)

                handlers[message] = on_notify

    def _items(self):
        yield from self._build(self.menu_spec())

    def _build(self, items):
        ps = self._pystray
        Item, Menu = ps.MenuItem, ps.Menu
        for it in items:
            kind = it[0]
            if kind == "sep":
                yield Menu.SEPARATOR
            elif kind == "label":
                yield Item(it[1], None, enabled=False)
            elif kind == "cmd":
                yield Item(it[1], (lambda cb=it[2]: (lambda icon, item: cb()))())
            elif kind in ("check", "radio"):
                yield Item(
                    it[1],
                    (lambda cb=it[3]: (lambda icon, item: cb()))(),
                    checked=(lambda fn=it[2]: (lambda item: bool(fn())))(),
                    radio=(kind == "radio"),
                )
            elif kind == "menu":
                yield Item(it[1], Menu((lambda sub=it[2]: (lambda: self._build(_resolve(sub))))()))

    def set_state(self, state: str, tooltip: str | None = None) -> None:
        self._state = state
        try:
            self.icon.icon = self._icons.get(state, self._icons["idle"])
            self.icon.title = tooltip or f"LocalFlow {__version__} — {state}"
        except Exception as e:
            log.debug("tray update failed: %s", e)

    def notify(self, msg: str, title: str = "LocalFlow") -> None:
        try:
            self.icon.notify(msg, title)
        except Exception:
            pass

    def run(self, setup: Callable[[], None] | None = None) -> None:
        def _setup(icon):
            icon.visible = True
            if setup:
                threading.Thread(target=setup, name="setup", daemon=True).start()

        self.icon.run(setup=_setup)

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass
