"""The two small windows for call notes: setting up the model, and the name under the e-mails.

They are built on the thread of the dot (`FlowBar.do`), because every Tk root needs a thread of its own.
"""
from __future__ import annotations

import ctypes
import logging
from typing import Any, Callable

from PIL import ImageTk

from . import iconart, notesmodel
from .ui import BG, BUTTON, FLOW_BLUE, STATES, TEXT, flat_button, no_activate
from .winfocus import monitor_rect, window_pid

log = logging.getLogger("localflow.noteswindow")

FONT = "Segoe UI"
SOFT = "#9ca3af"
WIDTH = 400  # of the text, in pixels at 100% scaling
POLL_MS = 200
READY_MS = 8000  # the good news goes away by itself
DWMWA_USE_IMMERSIVE_DARK_MODE = 20


def size(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


class _Window:
    """A dark window in the middle of the screen the dot is on. One that does not take the focus has no
    title bar, because Windows gives a window with one the focus when it is shown; it can be dragged anywhere."""

    def __init__(self, root, title: str, takes_focus: bool, near: int = 0):
        import tkinter as tk

        self._tk = tk
        self.seen = True  # until it is closed; may be read on any thread
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.title(title)
        self.win.configure(bg=BG)
        self._icons = [ImageTk.PhotoImage(iconart.app_icon(n), master=self.win) for n in (16, 24, 32, 48)]
        self.win.iconphoto(False, *self._icons)
        self.win.resizable(False, False)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._scale = root.winfo_fpixels("1i") / 96
        self._near = near
        self.body = tk.Frame(self.win, bg=BG)
        self.body.pack(padx=self._px(20), pady=self._px(16))
        self.win.update_idletasks()
        self.hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
        if not takes_focus:
            self.win.overrideredirect(True)
            self.win.configure(highlightthickness=1, highlightbackground=BUTTON, highlightcolor=BUTTON)
            self.win.update_idletasks()
            self.hwnd = no_activate(self.win) or self.hwnd
            self.win.bind("<ButtonPress-1>", self._grab)
            self.win.bind("<B1-Motion>", self._drag)
            return
        dark = ctypes.c_int(1)
        try:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), 4)
        except OSError:
            pass  # a light title bar on old versions of Windows

    def close(self) -> None:
        self.seen = False
        self.win.destroy()

    def _grab(self, ev) -> None:
        self._held = ev.x_root - self.win.winfo_x(), ev.y_root - self.win.winfo_y()

    def _drag(self, ev) -> None:
        self.win.geometry(f"+{ev.x_root - self._held[0]}+{ev.y_root - self._held[1]}")

    def _px(self, n: float) -> int:
        return round(n * self._scale)

    def _text(self, text: str, *, colour: str = TEXT, points: int = 10, bold: bool = False, gap: int = 8, parent=None):
        label = self._tk.Label(parent or self.body, text=text, bg=BG, fg=colour, justify="left", anchor="w", wraplength=self._px(WIDTH),
                               font=(FONT, points, "bold" if bold else "normal"))
        label.pack(fill="x", pady=(0, self._px(gap)))
        return label

    def _buttons(self, *buttons: tuple[str, Callable[[], None]]):
        """The first one is the main one, on the right."""
        row = self._tk.Frame(self.body, bg=BG)
        row.pack(fill="x", pady=(self._px(8), 0))
        for i, (text, command) in enumerate(buttons):
            colours = {} if i else {"colours": FLOW_BLUE}
            flat_button(self._tk, row, text, command, font=(FONT, 10), **colours).pack(side="right", padx=(self._px(8), 0), ipady=self._px(2))

    def _place(self) -> None:
        self.win.update_idletasks()
        left, top, right, bottom = monitor_rect(self._near or self.hwnd, without_taskbar=True) or (
            0, 0, self.win.winfo_screenwidth(), self.win.winfo_screenheight())
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        self.win.geometry(f"+{left + (right - left - w) // 2}+{top + (bottom - top - h) // 2}")


class SetupWindow(_Window):
    """Asks before anything is downloaded, then shows how far it is. Closing it does not stop the download."""

    def __init__(self, root, setup: Any, on_start: Callable[[], None], ready_text: Callable[[], str], near: int = 0):
        super().__init__(root, "LocalFlow: call notes", takes_focus=False, near=near)
        self._setup, self._on_start, self._ready_text = setup, on_start, ready_text
        self._page = ""
        self._job = None
        self._show("progress" if setup.running else "ask")
        self._place()
        self.win.deiconify()
        self._poll()

    def close(self) -> None:
        if self._job is not None:
            self.win.after_cancel(self._job)
            self._job = None
        super().close()

    def _show(self, page: str) -> None:
        self._page = page
        for child in self.body.winfo_children():
            child.destroy()
        getattr(self, f"_{page}")()

    def _ask(self) -> None:
        self._text("Notes after a call", points=13, bold=True)
        self._text("LocalFlow can write a draft of the work notes for your ticket after a call, and of an e-mail to the "
                   "caller when the problem was solved. This is a trial: the drafts contain mistakes, so read every line before you use it.")
        self._text("This needs an AI model. It runs only on this computer, and nothing from your calls leaves it.")
        table = self._tk.Frame(self.body, bg=BG)
        table.pack(fill="x", pady=(self._px(2), self._px(8)))
        have = notesmodel.on_disk()
        left = f", {size(have)} of it is already here" if have > 1e6 else ""
        for row, (what, says) in enumerate((("Download", f"about {size(self._setup.total)}, once{left}"), ("Memory", notesmodel.MEMORY_TEXT),
                                            ("Time", notesmodel.TIME_TEXT))):
            for column, (text, colour) in enumerate(((what, SOFT), (says, TEXT))):
                self._tk.Label(table, text=text, bg=BG, fg=colour, font=(FONT, 10), justify="left", wraplength=self._px(WIDTH - 90)).grid(
                    row=row, column=column, sticky="nw", padx=(0, self._px(14)), pady=self._px(1))
        self._text("Dictation, captions and transcripts work without it.", colour=SOFT, gap=0)
        self._buttons(("Set it up", self._start), ("Not now", self.close))

    def _progress(self) -> None:
        self._text("Setting up call notes", points=13, bold=True)
        self._line = self._text("")
        self._bar = self._tk.Canvas(self.body, width=self._px(WIDTH), height=self._px(6), bg=BUTTON, highlightthickness=0)
        self._bar.pack(pady=(0, self._px(10)))
        self._done = self._bar.create_rectangle(0, 0, 0, self._px(6), fill=FLOW_BLUE[0], width=0)
        self._text("You can close this window and go on working.", colour=SOFT, gap=0)
        self._buttons(("Close", self.close), ("Cancel", self._cancel))

    def _failed(self) -> None:
        self._text("That did not work", points=13, bold=True)
        self._text(self._setup.problem, colour=STATES["error"][0])
        self._text("Everything else goes on working.", colour=SOFT, gap=0)
        self._buttons(("Try again", self._start), ("Close", self.close))

    def _ready(self) -> None:
        self._text("Call notes are ready", points=13, bold=True)
        self._text(self._ready_text(), gap=0)
        self._buttons(("Close", self.close))
        self.win.after(READY_MS, lambda: self.seen and self.close())

    def _start(self) -> None:
        self._on_start()
        self._show("progress")

    def _cancel(self) -> None:
        self._setup.cancel()
        self.close()

    def _poll(self) -> None:
        s = self._setup
        if self._page == "progress":
            if s.running:
                part = min(1.0, s.done / s.total)
                self._line.configure(text=f"{s.stage}: {size(s.done)} of {size(s.total)}" if s.stage == "Downloading" else f"{s.stage} ...")
                self._bar.coords(self._done, 0, 0, part * self._px(WIDTH), self._px(6))
            else:
                self._show("failed" if s.problem else "ready")
        self._job = self.win.after(POLL_MS, self._poll)


class NamesWindow(_Window):
    """The name and the team under the e-mails. It needs the keyboard, and gives it back when it closes."""

    def __init__(self, root, name: str, team: str, on_save: Callable[[str, str], None], near: int = 0):
        u32 = ctypes.windll.user32
        self._before = u32.GetForegroundWindow()
        super().__init__(root, "LocalFlow: your name for e-mails", takes_focus=True, near=near)
        self._on_save = on_save
        self._text("The resolution e-mail after a call ends with this.", gap=10)
        self._entries = []
        for label, value in (("First and last name", name), ("Team or company (optional)", team)):
            self._text(label, colour=SOFT, points=9, gap=2)
            entry = self._tk.Entry(self.body, bg=BUTTON, fg=TEXT, insertbackground=TEXT, relief="flat", font=(FONT, 11), width=38)
            entry.insert(0, value)
            entry.pack(fill="x", ipady=self._px(4), pady=(0, self._px(10)))
            self._entries.append(entry)
        self._buttons(("Save", self.save), ("Cancel", self.close))
        self.win.bind("<Return>", lambda _ev: self.save())
        self.win.bind("<Escape>", lambda _ev: self.close())
        self._place()
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        self._entries[0].focus_set()
        self._entries[0].select_range(0, "end")

    def save(self) -> None:
        name, team = (" ".join(entry.get().split()) for entry in self._entries)
        self.close()
        self._on_save(name, team)

    def close(self) -> None:
        u32 = ctypes.windll.user32
        ours = u32.GetForegroundWindow() == self.hwnd
        super().close()
        if ours and self._before and u32.IsWindow(self._before) and window_pid(self._before) != ctypes.windll.kernel32.GetCurrentProcessId():
            u32.SetForegroundWindow(self._before)
