"""The caption window of a call: both sides live, on top of everything, never taking the focus.

It has its own thread and Tk root. The root is created for the first call and only ever hidden,
because Tk objects that are freed on another thread can crash Python.
"""
from __future__ import annotations

import bisect
import ctypes
import logging
import queue
import threading
from ctypes import wintypes
from typing import Any, Callable

from .filetranscribe import clock
from .ui import BG, BUTTON, HANDSFREE_PULSE, STATES, TEXT, flat_button, no_activate, sharp_on_scaled_displays
from .winfocus import monitor_rect

log = logging.getLogger("localflow.captions")

W, H = 640, 200  # default size, in pixels at 100% scaling
MIN_W, MIN_H = 440, 110
ABOVE_DOT = 80  # room left for the dot at the bottom of the screen
KEEP_ROWS = 500
SAVED_MS = 60_000  # the window hides itself this long after a call
POLL_MS, IDLE_MS = 100, 250
FONT = "Segoe UI"
GREY = STATES["idle"][0]
LIVE = "#9ca3af"
COLOURS = {"me": STATES["done"][0], "caller": HANDSFREE_PULSE[1]}
EXCLUDE_FROM_CAPTURE = 0x11
MONITOR_DEFAULTTONULL = 0


class CaptionWindow:
    def __init__(self, cfg: dict[str, Any], *, on_stop: Callable[[], None], on_open: Callable[[], None],
                 on_copy: Callable[[], None], on_moved: Callable[[int, int, int, int], None]):
        self.cfg = cfg  # the `call` section
        self.visible = False
        self._on_stop, self._on_open, self._on_copy, self._on_moved = on_stop, on_open, on_copy, on_moved
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._root: Any = None
        self._rows: dict[str, tuple[float, str, str, bool]] = {}  # segment id -> (start, side, text, live)
        self._order: list[tuple[float, str]] = []  # (start, segment id): line n of the text is entry n-1
        self._follow = True  # keep the newest line in view; off while the reader has scrolled up
        self._hide_job = None
        self._grab: tuple[int, int, int, int, bool] | None = None

    # ------------------------------------------------------------------ public (any thread)
    def begin(self) -> None:
        """A call starts: show the window, empty."""
        if self._thread is None and self._root is not None:
            return  # half built: replacing it would free it on another thread, and Tcl then ends the process
        self.visible = True
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="captions", daemon=True)
            self._thread.start()
        self._post(self._begin)

    def show(self, seg_id: str, kind: str, t0: float, text: str, live: bool) -> None:
        self._post(self._show, seg_id, kind, t0, text, live)

    def remove(self, seg_id: str) -> None:
        self._post(self._remove, seg_id)

    def status(self, text: str, seconds: float, levels: dict[str, bool]) -> None:
        self._post(self._status, text, seconds, levels)

    def finishing(self) -> None:
        self._post(self._finishing)

    def unsaved(self) -> None:
        self._post(self._unsaved)

    def saved(self, has_file: bool, message: str) -> None:
        self._post(self._saved, has_file, message)

    def reveal(self) -> None:
        if self._thread is not None:
            self.visible = True
            self._post(self._reveal)

    def hide(self) -> None:
        if self._thread is not None:
            self.visible = False
            self._post(self._hide)

    def toggle(self) -> None:
        """Hide the window, or show it again. Text that arrives while it is hidden is in it later."""
        if self._thread is not None:
            self.visible = not self.visible
            self._post(self._reveal if self.visible else self._hide)

    def _post(self, handler: Callable[..., None], *args: Any) -> None:
        if self._thread is not None:
            self._q.put((handler, args))

    # ------------------------------------------------------------------ tk thread
    def _run(self) -> None:
        try:
            sharp_on_scaled_displays()
            self._build()
        except Exception as e:  # the call and its transcript do not need the window
            log.error("the caption window is unavailable: %s", e)
            self.visible = False
            self._thread = None  # the next call tries again
            return
        self._root.after(0, self._poll)
        self._root.mainloop()

    def _build(self) -> None:
        import tkinter as tk

        root = self._root = tk.Tk()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.93)
        root.configure(bg=BG)
        self._scale = root.winfo_fpixels("1i") / 96

        head = tk.Frame(root, bg=BG)
        head.pack(side="top", fill="x", padx=6, pady=(4, 0))
        self._dot = tk.Label(head, text="●", bg=BG, fg=GREY, font=(FONT, 10))
        self._dot.pack(side="left")
        self._title = tk.Label(head, text="", bg=BG, fg=TEXT, font=(FONT, 10, "bold"))
        self._title.pack(side="left", padx=(2, 8))
        self._sides = {}
        for kind, key in (("caller", "caller_name"), ("me", "my_name")):
            side = tk.Label(head, text=f"● {self.cfg[key]}", bg=BG, fg=GREY, font=(FONT, 9))
            side.pack(side="left", padx=(0, 6))
            self._sides[kind] = side
        hide = flat_button(tk, head, "Hide", self._hide)
        hide.pack(side="right", padx=(4, 0), before=self._dot)
        self._stop = flat_button(tk, head, "Stop", self._on_stop)
        self._open = flat_button(tk, head, "Open transcript", self._on_open)
        self._copy = flat_button(tk, head, "Copy transcript", self._on_copy)
        self._note = tk.Label(head, text="", bg=BG, fg=STATES["error"][0], font=(FONT, 9), anchor="w")
        self._note.pack(side="left", fill="x", expand=True)

        # at the bottom first, so that a small window cuts the text and not the grip
        grip = tk.Label(root, text="◢", bg=BG, fg=BUTTON, font=(FONT, 8), cursor="size_nw_se")
        grip.place(relx=1, rely=1, anchor="se")
        size = int(self.cfg.get("caption_font_size") or 14)
        text = self._text = tk.Text(root, wrap="word", bg=BG, fg=TEXT, font=(FONT, size), bd=0, highlightthickness=0,
                                    padx=8, pady=2, cursor="arrow", state="disabled", spacing3=2)
        text.pack(side="top", fill="both", expand=True, padx=(0, round(12 * self._scale)), pady=(0, 4))
        text.bindtags((str(text), "all"))  # no selecting, typing or focus: this is a display
        text.bind("<MouseWheel>", self._scroll)
        text.bind("<Configure>", lambda _ev: self._to_end())
        text.tag_configure("live", foreground=LIVE)
        for kind, colour in COLOURS.items():
            text.tag_configure(kind, foreground=colour, font=(FONT, size, "bold"))
        grip.lift()

        for w in (head, self._dot, self._title, self._note, *self._sides.values()):
            self._draggable(w, resize=False)
        self._draggable(grip, resize=True)

        root.update_idletasks()
        self._hwnd = no_activate(root)
        self._place()
        if self.cfg.get("hide_from_screen_share", True):
            u32 = ctypes.WinDLL("user32")
            u32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            if not u32.SetWindowDisplayAffinity(self._hwnd, EXCLUDE_FROM_CAPTURE):
                log.info("captions cannot be hidden from screen sharing on this version of Windows")

    def _poll(self) -> None:
        try:
            while True:
                handler, args = self._q.get_nowait()
                handler(*args)
        except queue.Empty:
            pass
        except Exception as e:  # the message could hold call text
            log.error("caption window: %s", type(e).__name__)
        self._root.after(POLL_MS if self.visible else IDLE_MS, self._poll)

    # ------------------------------------------------------------------ what the call says
    def _begin(self) -> None:
        self._cancel_hide()
        self._rows.clear()
        self._order.clear()
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.configure(state="disabled")
        self._follow = True
        self._open.pack_forget()
        self._copy.pack_forget()
        self._stop.pack(side="right", before=self._dot)  # before: the last to go when space is short
        self._title.configure(text="Recording 0:00")
        self._dot.configure(fg=STATES["listening"][0])
        self._note.configure(text="")
        self._reveal()

    def _status(self, text: str, seconds: float, levels: dict[str, bool]) -> None:
        self._title.configure(text=f"Recording {clock(seconds)}")
        self._note.configure(text=text)
        for kind, label in self._sides.items():
            label.configure(fg=COLOURS[kind] if levels.get(kind) else GREY)

    def _finishing(self) -> None:
        self._stop.pack_forget()
        self._dot.configure(fg=GREY)
        self._title.configure(text="Finishing…")
        self._note.configure(text="")
        for label in self._sides.values():
            label.configure(fg=GREY)

    def _unsaved(self) -> None:
        self._title.configure(text="Not saved")
        self._note.configure(text="Copy it before closing LocalFlow")
        self._copy.pack(side="right", before=self._dot)

    def _saved(self, has_file: bool, message: str) -> None:
        self._copy.pack_forget()
        self._title.configure(text=message)
        self._note.configure(text="")
        if has_file:
            self._open.pack(side="right", before=self._dot)
        self._hide_job = self._root.after(SAVED_MS, self._hide)

    def _show(self, seg_id: str, kind: str, t0: float, text: str, live: bool) -> None:
        text = " ".join(text.split())
        old = self._rows.get(seg_id)
        row = (t0, kind, text, live)
        if old == row:
            return
        self._rows[seg_id] = row
        self._text.configure(state="normal")
        if old is None:
            n = bisect.bisect(self._order, (t0, seg_id))
            self._order.insert(n, (t0, seg_id))
            self._text.insert(f"{n + 1}.0", "\n")
        else:
            n = self._order.index((old[0], seg_id))
            self._text.delete(f"{n + 1}.0", f"{n + 1}.end")
        name = self.cfg["my_name" if kind == "me" else "caller_name"]
        self._text.insert(f"{n + 1}.0", f"{name}: ", kind, text, "live" if live else "")
        while len(self._order) > KEEP_ROWS:
            del self._rows[self._order.pop(0)[1]]
            self._text.delete("1.0", "2.0")
        self._text.configure(state="disabled")
        self._to_end()

    def _remove(self, seg_id: str) -> None:
        row = self._rows.pop(seg_id, None)
        if row is None:
            return
        n = self._order.index((row[0], seg_id))
        del self._order[n]
        self._text.configure(state="normal")
        self._text.delete(f"{n + 1}.0", f"{n + 2}.0")
        self._text.configure(state="disabled")
        self._to_end()

    def _to_end(self) -> None:
        if self._follow and self._order:
            self._text.see(f"{len(self._order)}.end")

    def _scroll(self, ev) -> None:
        self._text.yview_scroll(-1 if ev.delta > 0 else 1, "units")
        self._follow = self._text.bbox(f"{len(self._order)}.0") is not None

    # ------------------------------------------------------------------ window
    def _reveal(self) -> None:
        self.visible = True
        self._root.deiconify()

    def _hide(self) -> None:
        self._cancel_hide()
        self.visible = False
        self._root.withdraw()

    def _cancel_hide(self) -> None:
        if self._hide_job is not None:
            self._root.after_cancel(self._hide_job)
            self._hide_job = None

    def _place(self) -> None:
        x, y, w, h = (self.cfg.get(f"caption_{k}") for k in "xywh")
        s = self._scale
        w = max(round(MIN_W * s), w) if isinstance(w, int) else round(W * s)
        h = max(round(MIN_H * s), h) if isinstance(h, int) else round(H * s)
        if not (isinstance(x, int) and isinstance(y, int) and _on_a_screen(x + w // 2, y + 10)):
            left, top, right, bottom = monitor_rect(self._hwnd, without_taskbar=True) or (
                0, 0, self._root.winfo_screenwidth(), self._root.winfo_screenheight())
            x, y = left + (right - left - w) // 2, max(top, bottom - h - round(ABOVE_DOT * s))
        self._root.geometry(f"{w}x{h}+{x}+{y}")

    def _draggable(self, widget, resize: bool) -> None:
        def press(ev) -> None:
            r = self._root
            a, b = (r.winfo_width(), r.winfo_height()) if resize else (r.winfo_x(), r.winfo_y())
            self._grab = (ev.x_root, ev.y_root, a, b, False)

        def motion(ev) -> None:
            if self._grab is None:
                return
            sx, sy, a, b, _ = self._grab
            a2, b2 = a + ev.x_root - sx, b + ev.y_root - sy
            if resize:
                size = max(round(MIN_W * self._scale), a2), max(round(MIN_H * self._scale), b2)
                self._root.geometry("%dx%d" % size)
            else:
                self._root.geometry(f"+{a2}+{b2}")
            self._grab = (sx, sy, a, b, True)

        def release(_ev) -> None:
            moved, self._grab = self._grab is not None and self._grab[4], None
            if moved:
                self._root.update_idletasks()
                r = self._root
                self._on_moved(r.winfo_x(), r.winfo_y(), r.winfo_width(), r.winfo_height())

        widget.bind("<ButtonPress-1>", press)
        widget.bind("<B1-Motion>", motion)
        widget.bind("<ButtonRelease-1>", release)


def _on_a_screen(x: int, y: int) -> bool:
    u32 = ctypes.WinDLL("user32")
    u32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    u32.MonitorFromPoint.restype = wintypes.HANDLE
    return bool(u32.MonitorFromPoint(wintypes.POINT(x, y), MONITOR_DEFAULTTONULL))
