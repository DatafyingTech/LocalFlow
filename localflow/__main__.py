"""LocalFlow entry point:  python -m localflow [--debug] [--config path] [--version] [--doctor]
                                             [--transcribe FILE] [--explorer-menu on|off|status]

Wiring: hotkeys / Flow Bar -> audio -> ASR -> cleanup rules -> (LLM) -> inject; tray + pill for
state; JSONL history; per-utterance latency log. A single worker thread drains an utterance
queue so hands-free chunks are pasted strictly in order.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gc
import logging
import os
import subprocess
import platform
import queue
import re
import secrets
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from . import audio as audiomod
from . import autostart, cleanup, config, cpu, explorer_menu, gpu, guard, inject, layout, llm, modelfetch, oldconfig, shortcuts, sounds, voice, winfocus
from .ahead import MAX_WINDOW_S, Ahead, Stitcher, Stopped
from .llmtrial import LlmTrial
from .asr import (PARAKEET_MODEL, CudaNotActiveError, Stop, create_engine, download_size, engine_name, model_is_cached,
                  parakeet_quantization)
from . import notesmodel
from .call import CallManager
from .callasr import SharedEngine, StreamingEngine
from .captions import CaptionWindow
from .history import History
from .locks import FairLock
from .openfile import open_text
from .hotkeys import Hotkeys
from .tour import Tour
from .ui import FlowBar, Tray

log = logging.getLogger("localflow")
LOG_PATH = config.PROJECT_DIR / "localflow.log"

# A transcription slower than this is not the engine being slow; it is the GPU being busy.
# Measured normal range on a free RTX 4070 SUPER: 85-400 ms.
SLOW_ASR_MS = 1000.0
# On the CPU it depends on the length: a laptop needs 50-100 ms for a second of speech.
SLOW_CPU_SHARE = 0.25
# the user is told that a dictation is still being worked on after this long
PATIENCE_S = 4.0
STUCK_S, STUCK_PER_S = 30.0, 2.0  # a dictation that takes longer than this, and this for every second of speech, is stuck
# A card that is busy with a game does not get faster by being kept awake: after so many seconds of work
# in vain it is left alone for this long each time.
WAKE_PUSH_S = 1.5
WAKE_SELDOM_S = 0.25


# the speech models in the menu, by their name in config.yaml
ENGINE_LABELS = {
    "auto": "Best for this computer",
    "cohere": "Cohere Transcribe 2.0 Nano (English)",
    "parakeet": "Parakeet TDT 0.6B v2 (English)",
    "whisper": "Whisper large-v3-turbo (many languages)",
}


class ASRError(RuntimeError):
    """The speech engine raised while transcribing (wrapped so callers can tell it apart)."""


def _breaker_open(client) -> bool:
    """llm.OllamaClient.breaker_open(), tolerant of stand-in clients that do not have one."""
    fn = getattr(client, "breaker_open", None)
    try:
        return bool(fn()) if callable(fn) else False
    except Exception:  # noqa: BLE001
        return False


# recordings the speech engine could not transcribe even after a reload (outside the repo)
FAILED_AUDIO_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "LocalFlow" / "failed_audio"

# phone `last_insert` values meaning the text did NOT go straight into the field
CLIPBOARD_FALLBACKS = ("clipboard", "paste")
CLIPBOARD_WARN_EVERY = 5
JOIN_S = 600.0  # after that the next dictation is no longer taken for the rest of the last one
OWN_KEYS_S = 0.2

NAMING_KEEP_S = 30  # seconds the model stays loaded after naming a call, when dictation does not use it
NOT_UNDERSTOOD = "speech, but no words"
UNHEARD_S = 0.4  # more speech than usual without a word: worth telling the user
POLISH_FIND_S = 20.0  # how long the polish hotkey waits for Ollama to start ...
POLISH_LOAD_S = 60.0  # ... and for the model to load


@dataclass
class PipelineResult:
    """What one utterance became. `empty` means there is nothing to paste (dropped clip, silence,
    or cleanup removed everything); `reason` says which, for the log."""

    text: str = ""
    raw: str = ""
    level: str = ""
    llm_used: bool = False
    press_enter: bool = False
    empty: bool = False
    audio_s: float = 0.0
    timings: dict = field(default_factory=lambda: {"asr_ms": 0.0, "rules_ms": 0.0, "llm_ms": 0.0, "total_ms": 0.0})
    reason: str = ""
    snippet_fired: bool = False
    plain: str = ""  # `text` before lists, letters and paragraphs were laid out


def setup_logging(debug: bool) -> None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    fh = RotatingFileHandler(LOG_PATH, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stderr is not None:  # absent under pythonw
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        root.addHandler(sh)
    for noisy in ("httpx", "huggingface_hub", "urllib3", "PIL", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


class App:
    calls: CallManager | None = None
    llm_trial: LlmTrial | None = None
    startup_notice = ""  # shown once the app is ready
    _polishing = False
    _switching = False  # the other speech model is being downloaded or loaded
    _ahead: Ahead | None = None  # transcribes the recording that is being made
    _awake: Ahead | None = None  # keeps the card awake while the phone records
    _quick_s = float("inf")  # the shortest wake-up of the card so far
    _pushed_s = 0.0  # work done since the card was last seen awake
    _cost_s = 0.0  # seconds of work for a second of speech, measured

    def __init__(self, cfg: dict, cfg_path: Path):
        self.cfg = cfg
        self.cfg_path = cfg_path
        self.debug = bool(cfg.get("debug"))
        self.engine = None
        self.ready = False
        self.load_error = ""  # why the speech engine is not loaded (empty = no failure)
        self.state = "loading"
        self.handsfree = False
        self.polish_mode = False
        self.paused = False  # engines unloaded (Pause)
        self._pause_lock = threading.Lock()
        self._auto_resume_timer: threading.Timer | None = None
        self.tap_max_ms = int(cfg["hotkeys"].get("tap_max_ms", 250))
        cfg.setdefault("gpu", {})

        self.recorder = audiomod.Recorder(cfg["audio"])
        self.recorder.on_max_duration = self._on_max_duration
        self.recorder.on_chunk = self._on_chunk
        self.history = History(cfg["history"])
        self.llm = llm.OllamaClient(
            cfg["llm"],
            backtrack_phrases=list(cfg["cleanup"].get("backtrack_strong") or []) + list(cfg["cleanup"].get("backtrack_weak") or []),
        )
        # llm_ok is a live fact, not a startup one: OllamaMonitor re-probes while it is False
        # (background timer + on every dictation + on /v1/health and /v1/warm) so an Ollama that
        # came up after LocalFlow does not leave cleanup disabled until the next restart.
        # ... and when Ollama is simply not running (its own Startup shortcut does not always
        # fire), the monitor starts it: re-probing forever for something nobody will launch is
        # a slow way to stay on rules-only cleanup.
        self.llm_mon = llm.OllamaMonitor(
            self.llm, interval_s=30.0, on_back=self._on_llm_back,
            autostart=bool(cfg["llm"].get("autostart_ollama", True)),
            host=cfg["llm"].get("host", ""),
            wanted=self._llm_wanted,
        )
        self.llm_trial = LlmTrial(cfg["llm"], self.llm)
        self.llm.card_free = gpu.free_mb
        self._polish_lock = threading.Lock()  # held while the model for the polish hotkey is found and loaded
        self._told: set[str] = set()
        # a cleanup model on the CPU would take the time that a call needs
        self.llm.hold = lambda: not gpu.nvidia_present() and self.calls is not None and self.calls.busy
        self._autostart_on = False

        self.pill = FlowBar(
            cfg["ui"],
            on_click=self.toggle_handsfree,
            on_moved=self._pill_moved,
            menu_spec=self.menu_spec,
            call_spec=self.call_spec,
            enabled=bool(cfg["ui"].get("overlay", True)),
        )
        self.tray = Tray(menu_spec=self.menu_spec)
        self.notes_model = notesmodel.NotesModel(cfg)
        self.tour = Tour(self)
        self.calls = CallManager(
            cfg, SharedEngine(self) if gpu.speech_on_nvidia() else StreamingEngine(self),
            captions=CaptionWindow(cfg["call"], on_stop=self.stop_call, on_open=self.open_last_call,
                                   on_copy=lambda: self.calls.copy_unsaved(), on_moved=self._captions_moved),
            notify=self.tray.notify,
            on_active=self._call_active,
            name_model=self._naming_model,
            needed=lambda: self.busy() or self._pipe_lock.locked(),
            notes_model=self.notes_model,
            resting=lambda: self.paused,
            on_notes=self.pill.refresh,
        )
        self.notes_setup = notesmodel.Setup(self._notes_set_up)
        self._notes_for: Path | None = None  # the call whose notes were asked for before there was a model
        self._notes_window = self._names_window = None  # used on the thread of the dot
        self.hotkeys = Hotkeys(
            cfg["hotkeys"],
            on_ptt_start=self.start_recording,
            on_ptt_stop=self.stop_recording,
            on_toggle_handsfree=self.toggle_handsfree,
            on_cancel=self.cancel,
            on_repaste=self.repaste,
            on_polish_start=lambda: self.start_recording(polish=True),
            on_polish_stop=lambda held_ms=0.0: self.stop_recording(held_ms),
            is_active=lambda: self.state in ("listening", "handsfree", "processing"),  # "paused" is not active
            is_handsfree=lambda: self.handsfree,
        )
        self._queue: queue.Queue = queue.Queue()
        # one utterance at a time through ASR + LLM: the worker below and the phone API share it.
        # First come, first served: ten phone requests (or a phone and a desktop dictation) fired
        # at once are handled in arrival order, never one starved behind later arrivals.
        self._pipe_lock = FairLock()
        self.restarting = False  # set by restart(): the phone gets a 503 instead of a dead socket
        self._insert_streak: dict[str, int] = {}  # app -> phone clipboard fallbacks in a row
        self.server = None  # localflow.server.DictationServer while phone access is on
        cfg.setdefault("server", {})
        self._worker = threading.Thread(target=self._worker_loop, name="pipeline", daemon=True)
        self._worker.start()
        self._level_thread = None
        self.fullscreen = winfocus.FullscreenWatcher(self._on_fullscreen_change, interval_s=1.0)

    # ------------------------------------------------------------------ Ollama health
    @property
    def llm_ok(self) -> bool:
        """Live answer from the monitor (not a startup-only flag)."""
        t = self.llm_trial
        return self.llm_mon.ok and not (t is not None and (t.off() or t.pending()))

    def _llm_off(self) -> str:
        """Why the cleanup model must not be contacted at all, or ""."""
        return self.llm_trial.off() if self.llm_trial is not None else ""

    def _llm_wanted(self) -> bool:
        """Contact Ollama without being asked: at startup and to see whether it came back."""
        return self._polishing or not self._llm_off() and self._llm_level_on()

    def _llm_in_use(self) -> bool:
        """Does any kind of dictation use the AI model? With the built-in rules only, Ollama is left alone."""
        ccfg = self.cfg["cleanup"]
        levels = [ccfg.get("level"), ccfg.get("handsfree_level"), *(ccfg.get("per_app") or {}).values()]
        return not self._llm_off() and any(str(lv or "none").lower() != "none" for lv in levels)

    def _llm_level_on(self) -> bool:
        return str(self.cfg["cleanup"].get("level", "none")).lower() != "none"

    def _on_llm_back(self) -> None:
        """Ollama answers: load the model, or first find out whether it is fast enough here."""
        if not self._llm_in_use():
            return  # only the polish hotkey asked, and it loads the model itself
        lvl = self.cfg["cleanup"].get("level", "none")
        level = lvl if lvl in llm.LEVEL_RULES else "light"
        if self.llm_trial.pending():
            threading.Thread(target=self._try_llm, args=(level,), name="llm-trial", daemon=True).start()
        elif not self._llm_off():
            self.llm.warm_now(level=level)

    def _try_llm(self, level: str) -> None:
        why = self.llm_trial.run(level, idle=lambda: not (
            self.llm.hold() or self.busy() or self._pipe_lock.locked() or self.calls.notes_state == "writing"))
        if llm.looks_unreachable(why):
            self.llm_mon.mark_down(why)  # another trial when it is back

    def _naming_model(self) -> tuple[Any, Any] | None:
        """The model for naming call transcripts. Nobody waits for it, so one that is too slow for
        dictation will do; it is unloaded again right after. None when AI is switched off or not there."""
        off = self.cfg["llm"].get("enabled") in (False, "off", "false")
        if off or self.paused or self.llm.no_room() or not self.llm.available() or not self.llm.has_model():
            return None
        if self._llm_off() or self.llm_trial is not None and self.llm_trial.pending():
            return self.llm, 0
        return self.llm, self.llm.keep_alive if self._llm_in_use() else NAMING_KEEP_S

    # ------------------------------------------------------------------ the polish hotkey
    def _tell_once(self, text: str, title: str = "LocalFlow: polish") -> None:
        if text not in self._told:
            self._told.add(text)
            self.tray.notify(text, title)

    def _model_missing(self) -> str:
        """Find Ollama and the model, and start Ollama if it is only not running. Returns what is missing, or ""."""
        if self._llm_off():
            return f"The AI model is not used: {self._llm_off()}."
        self._polishing = True
        try:
            until = time.monotonic() + POLISH_FIND_S
            while not (self.llm_mon.ok or self.llm_mon.check(force=True)):
                if self.llm.available():
                    return f"Ollama is here, but the model is not. Run this once:  ollama pull {self.llm.model}"
                if not self.llm_mon.launcher.installed() and llm.host_is_local(self.llm.host):
                    return f"This needs Ollama (ollama.com) and its model {self.llm.model}, about 3.3 GB."
                if time.monotonic() >= until:
                    return "Ollama does not answer. Start it from the Windows Start menu."
                time.sleep(0.5)
            return ""
        except Exception as e:  # noqa: BLE001 - the text is still typed, without the model
            log.debug("looking for the model failed", exc_info=True)
            return f"Ollama could not be asked ({type(e).__name__})."
        finally:
            self._polishing = False

    def _polish_model(self, tell: bool) -> bool:
        """Get the model ready for the polish hotkey: from key-down in the background, and once more, with
        a word to the user, when the text waits for it."""
        waiting = "Loading the AI model for polish. Your text follows in a few seconds."
        if not self._polish_lock.acquire(timeout=0.3 if tell else 0):
            if not tell:
                return False
            self.tray.notify(waiting, "LocalFlow: polish")
            self._polish_lock.acquire()
        try:
            missing = self._model_missing()
            if not missing and not self.llm.is_loaded():
                started = self.llm.warm_now("high", asked=True)
                if tell and started:
                    self.tray.notify(waiting, "LocalFlow: polish")
                if not self.llm.wait_warm(POLISH_LOAD_S) or not self.llm.is_loaded():
                    missing = "The AI model could not be loaded now. Please try again in a moment."
            if missing and tell:
                log.info("polish without the model: %s", missing)
                self._tell_once(f"{missing}\nUntil then the built-in rules clean your text.")
            return not missing
        finally:
            self._polish_lock.release()

    def _prepare_polish(self) -> None:
        threading.Thread(target=self._polish_model, args=(False,), name="polish-model", daemon=True).start()

    def _prepare_llm(self, level: str) -> None:
        """Dictation starts: get the model ready while the user speaks."""
        if level == "none" or self._llm_off():
            return
        self.probe_llm_async()  # Ollama may have come back since the last dictation
        if self.llm_ok:
            self.llm.warm_if_idle(level)

    def probe_llm_async(self) -> None:
        """Re-probe Ollama off the calling thread (used on the hotkey path, which must not block)."""
        if self.llm_mon.ok or self._llm_off():
            return
        threading.Thread(target=self.llm_mon.check, name="llm-probe", daemon=True).start()

    # ------------------------------------------------------------------ menu (tray + pill)
    def menu_spec(self) -> list:
        ccfg = self.cfg["cleanup"]
        # light, medium and high do the same thing, so the menu offers one of them and keeps the stored value
        def with_ai() -> bool:
            return str(ccfg.get("level", "none")).lower() != "none"

        polish = "+".join(str(k).capitalize() for k in self.cfg["hotkeys"].get("polish") or [])
        cleanup_items = [
            ("radio", "Built-in rules only (fastest)", lambda: not with_ai(), lambda: self.set_ai(False)),
            ("radio", "Rules, plus AI for messy sentences", with_ai,
             lambda: None if with_ai() else self.set_ai(True)),
            *([("label", "Hands-free speech still uses AI (config.yaml)")]
              if not with_ai() and str(ccfg.get("handsfree_level", "none")).lower() != "none" else []),
            *([("label", "The rules are off in config.yaml")] if ccfg.get("rules") is False else []),
            *([("sep",), ("label", f"To have AI improve your wording, hold {polish}")] if polish else []),
        ]
        engines = [
            ("radio", label, (lambda n=name: self.cfg["asr"]["engine"] == n), (lambda n=name: self.set_engine(n)))
            for name, label in ENGINE_LABELS.items()
        ]

        def mics():
            cur = (self.cfg["audio"].get("device") or "").lower()
            items = [("radio", "System default", lambda: cur == "", lambda: self.set_mic(""))]
            for _, name in audiomod.list_input_devices():
                items.append(
                    ("radio", name, (lambda n=name: bool(cur) and cur in n.lower()), (lambda n=name: self.set_mic(n)))
                )
            return items

        hf_label = "Stop hands-free" if self.handsfree else "Start hands-free dictation"
        pause_item = ("cmd", "Resume LocalFlow", self.resume) if self.paused else ("cmd", "Pause LocalFlow (frees memory)", self.pause)
        if self.calls.active:
            calls = [("cmd", "Stop call transcript", self.stop_call), 
                     ("cmd", "Hide captions" if self.calls.captions_shown else "Show captions", self.calls.toggle_captions)]
        else:
            calls = [("cmd", "Start call transcript", self.start_call)]
        return [
            ("label", f"LocalFlow {__version__} — {self.state}"),
            ("sep",),
            ("cmd", hf_label, self.toggle_handsfree),
            *calls,
            *([("cmd", "Copy unsaved call transcript", self.calls.copy_unsaved)] if self.calls.unsaved else []),
            ("cmd", "Open last call transcript", self.open_last_call),
            *self._notes_entry(),
            ("cmd", "Open transcripts folder", self.calls.open_folder),
            ("menu", "Call notes", self._notes_items),
            ("sep",),
            ("cmd", "Re-paste last (Shift+Alt+Z)", self.repaste),
            pause_item,
            ("sep",),
            ("menu", "Clean up what I say", cleanup_items),
            *([("label", f"AI cleanup is off: {self._llm_off()}")] if self._llm_off() else []),
            ("menu", "Speech model (restart to apply)", engines),
            ("menu", "Microphone", mics),
            *([("check", "Low VRAM mode (frees 2.4 GB, slower)" if gpu.speech_on_nvidia() else
                "Compact speech model (less memory)", self.low_vram_on, self.toggle_low_vram)]
              if engine_name(self.cfg) == "parakeet" else []),
            ("check", "Force keystroke typing", lambda: bool(self.cfg["inject"].get("force_scancode", False)), self.toggle_force_scancode),
            ("check", "Hide dot in fullscreen apps", lambda: bool(self.cfg["ui"].get("hide_when_fullscreen", False)), self.toggle_hide_fullscreen),
            ("check", "Auto-pause in fullscreen apps", lambda: bool(self.cfg["gpu"].get("auto_pause_fullscreen", False)), self.toggle_auto_pause),
            ("check", "Show Flow Bar", lambda: self.pill.enabled, self.toggle_overlay),
            ("check", "Start with Windows", lambda: self._autostart_on, self.toggle_autostart),
            ("check", "Right-click a file to transcribe", explorer_menu.is_enabled, self.toggle_explorer_menu),
            ("menu", "Sounds", self._sound_items),
            ("sep",),
            ("check", "Enable phone access", lambda: bool(self.cfg["server"].get("enabled", False)), self.toggle_server),
            ("cmd", "Phone setup", self.phone_setup),
            ("sep",),
            ("cmd", "Open config.yaml", lambda: self._open_text(self.cfg_path)),
            ("cmd", "Open history", self.open_history),
            ("cmd", "Open log", lambda: self._open_text(LOG_PATH)),
            ("cmd", "Run doctor", self.run_doctor),
            ("cmd", "Show the tour", self.tour.show),
            ("cmd", f"About LocalFlow {__version__}", self.about),
            ("sep",),
            ("cmd", "Restart LocalFlow", self.restart),
            ("cmd", "Quit LocalFlow", self.quit),
        ]

    # ------------------------------------------------------------------ calls
    def call_spec(self) -> list:
        """Buttons beside the dot while the mouse is over it: (icon, callback)."""
        if self.calls.active:
            return [("stop", self.stop_call),
                    ("captions" if self.calls.captions_shown else "captions_off", self.calls.toggle_captions)]
        items = [("headphones", self.start_call)]
        if self.calls.last_transcript is not None:
            items.append(("transcript", self.open_last_call))
        if self.calls.last_transcript is not None and self.notes_on():
            notes = {"there": "notes", "writing": "notes_busy"}.get(self.calls.notes_state, "notes_new")
            items.append(("notes_setup" if self.notes_setup.running and notes == "notes_new" else notes, self.call_notes))
        return items

    def start_call(self) -> None:
        """Record at once. Speech is decoded as soon as the engine is there."""
        if self.load_error:
            self.tray.notify(f"{self.load_error}\n{self.LOAD_REMEDY}", "LocalFlow: speech engine")
            return
        self.calls.start()
        if self.paused:
            threading.Thread(target=self.resume, name="call-resume", daemon=True).start()

    def _call_active(self, active: bool) -> None:
        self.pill.set_call(active)
        self.tour.call(active)

    def stop_call(self) -> None:
        self.calls.stop()

    def open_last_call(self) -> None:
        self.calls.open_last()

    # ------------------------------------------------------------------ call notes
    def notes_on(self) -> bool:
        return self.cfg["call"].get("notes") in ("click", "always")

    def try_notes(self) -> None:
        self.cfg["call"]["notes"] = False if self.notes_on() else "click"
        self.save_cfg()
        self.pill.refresh()
        if self.notes_on() and not self.notes_model.ready:
            self.set_up_notes()

    def _notes_entry(self) -> list:
        """The same as the button beside the dot."""
        state = self.calls.notes_state if self.notes_on() else ""
        if not state:
            return []
        if state == "there":
            return [("cmd", "Open last call notes", self.call_notes), ("cmd", "Copy work notes", self.calls.copy_notes),
                    *([("cmd", "Copy resolution e-mail", lambda: self.calls.copy_notes(email=True))] if self.calls.has_email else [])]
        if state == "writing":
            return [("label", "Writing the notes for the last call")]
        if self.notes_setup.running:
            return [self._setup_item()]
        return [("cmd", "Write notes for the last call", self.call_notes)]

    def _setup_item(self) -> tuple:
        s = self.notes_setup
        return ("cmd", f"Setting up call notes ({100 * s.done // s.total} %)" if s.running else "Set up call notes...", self.set_up_notes)

    def _notes_items(self) -> list:
        ccfg = self.cfg["call"]
        items = [("check", "Try call notes (they can contain mistakes)", self.notes_on, self.try_notes)]
        if not self.notes_on():
            pass
        elif self.notes_model.ready:
            items += [("check", "Write notes after every call", lambda: ccfg.get("notes") == "always", self.toggle_notes),
                     ("check", "Open them when they are ready", lambda: bool(ccfg.get("notes_open_when_done")), self.toggle_notes_open)]
        else:
            items.append(self._setup_item())
        if self.notes_on():
            items.append(("cmd", "Your name for e-mails...", self.ask_names))
        size = notesmodel.on_disk()
        if size and not self.notes_setup.running:
            items += [("sep",), ("cmd", f"Remove the AI model for notes ({size / 1e9:.1f} GB)", self.remove_notes_model)]
        return items

    def call_notes(self) -> None:
        """Open the notes of the last call, or have them written, which may need the model first."""
        state = self.calls.notes_state
        if state == "there":
            self.calls.open_last_notes()
        elif state == "writing":
            self.tray.notify("The notes are being written. They open when they are ready.")
        else:
            self.set_up_notes(self.calls.last_transcript)

    def set_up_notes(self, transcript: Path | None = None) -> None:
        """Offer to set up the model if there is none, and write the notes of the call that was clicked on."""
        def look() -> None:
            if not self.notes_setup.running:
                self._notes_for = transcript
                self.notes_model.refresh()
                if self.notes_model.ready:
                    self._notes_set_up("")
                    return
            self.pill.do(self._show_notes_setup)

        threading.Thread(target=look, name="notes-look", daemon=True).start()

    def _show_notes_setup(self, root, near: int) -> None:
        from .noteswindow import SetupWindow

        if self._notes_window is not None and self._notes_window.seen:
            return
        self._notes_window = SetupWindow(
            root, self.notes_setup, self._start_notes_setup, near=near, ready_text=lambda:
            "The notes of your last call are being written and open by themselves." if self._notes_for else
            "After a call, click the notepad beside the dot.")

    def _start_notes_setup(self) -> None:
        self.notes_setup.start()
        self.pill.refresh()

    def _notes_set_up(self, problem: str) -> None:
        self.pill.refresh()
        if problem:
            if self._notes_window is None or not self._notes_window.seen:
                self.tray.notify(f"Call notes could not be set up. {problem}")
            return
        if self._notes_for is not None:
            self.calls.write_notes(self._notes_for)
        elif self._notes_window is None or not self._notes_window.seen:
            self.tray.notify("Call notes are ready. After a call, click the notepad beside the dot.")

    def toggle_notes(self) -> None:
        self.cfg["call"]["notes"] = "click" if self.cfg["call"].get("notes") == "always" else "always"
        self.save_cfg()

    def toggle_notes_open(self) -> None:
        self.cfg["call"]["notes_open_when_done"] = not self.cfg["call"].get("notes_open_when_done")
        self.save_cfg()

    def ask_names(self) -> None:
        def show(root, near: int) -> None:
            from .noteswindow import NamesWindow

            if self._names_window is None or not self._names_window.seen:
                call = self.cfg["call"]
                self._names_window = NamesWindow(root, str(call.get("technician") or ""), str(call.get("team") or ""), save, near=near)

        def save(technician: str, team: str) -> None:
            self.cfg["call"].update(technician=technician, team=team)
            self.save_cfg()

        self.pill.do(show)

    def remove_notes_model(self) -> None:
        if self.calls.notes_state == "writing":
            self.tray.notify("The model is writing notes right now. Try again when it is done.")
        elif notesmodel.remove():
            self.tray.notify("The AI model for call notes is removed. You can set it up again at any time.")
        else:
            self.tray.notify("Some files of the AI model are in use and could not be removed. Restart LocalFlow and try again.")
        self.pill.refresh()

    def _captions_moved(self, x: int, y: int, w: int, h: int) -> None:
        self.cfg["call"].update(caption_x=x, caption_y=y, caption_w=w, caption_h=h)
        self.save_cfg()

    def _call_needs_engine(self) -> bool:
        """Tell the user when a call is using the speech engine, so it cannot be unloaded now."""
        if self.calls is None or not self.calls.busy:
            return False
        self.tray.notify("Stop the call transcript first." if self.calls.active else
                         "The last call transcript is still being written. Try again in a moment.", "LocalFlow")
        return True

    # ------------------------------------------------------------------ state / settings
    def set_state(self, state: str, text: str | None = None) -> None:
        self.state = state
        # the dot must not look ready again while nothing can be transcribed
        self.pill.set_state(state, lasting=bool(self.load_error) or self.paused)
        self.tray.set_state(state)
        self.tour.state(state)

    def save_cfg(self) -> None:
        try:
            config.save(self.cfg, self.cfg_path)
        except Exception as e:
            log.warning("could not save config: %s", e)

    def set_ai(self, on: bool) -> None:
        """The choice in the menu. It counts for hands-free speech too."""
        self.cfg["cleanup"]["handsfree_level"] = "medium" if on else "none"
        self.set_level("medium" if on else "none")

        def follow() -> None:
            if on:
                missing = self._model_missing()
                if missing:
                    self._tell_once(f"{missing}\nUntil then the built-in rules clean your text.", "LocalFlow: AI clean-up")
            elif self.llm_mon.ok:
                self.llm.unload()  # give the memory back now

        threading.Thread(target=follow, name="ai-choice", daemon=True).start()

    def set_level(self, level: str) -> None:
        self.cfg["cleanup"]["level"] = level
        self.save_cfg()
        log.info("cleanup level -> %s", level)
        if level != "none":
            self.probe_llm_async()  # it was left alone while the level was "none"
            if self.llm_ok:
                self.llm.warm_now(level=level)

    def set_engine(self, name: str) -> None:
        if name == self.cfg["asr"]["engine"]:
            return
        self.cfg["asr"]["engine"] = name
        self.save_cfg()
        self.tray.notify(f"Speech model: {ENGINE_LABELS.get(name, name)}. Restart LocalFlow to use it.")

    def set_mic(self, name: str) -> None:
        self.cfg["audio"]["device"] = name
        self.save_cfg()
        try:
            self.recorder.open(name)
            self.tray.notify(f"Microphone: {self.recorder.current_device_name()}")
        except Exception as e:
            log.error("mic change failed: %s", e)
            self.tray.notify(f"Could not open microphone: {e}")

    def toggle_overlay(self) -> None:
        self.pill.enabled = not self.pill.enabled
        self.cfg["ui"]["overlay"] = self.pill.enabled
        self.save_cfg()
        if self.pill.enabled:
            self.pill.start()
        else:
            self.pill.hide()

    def refresh_autostart(self) -> None:
        """Cache the scheduled-task state so building the menu never shells out."""
        try:
            self._autostart_on = autostart.is_enabled()
        except Exception as e:  # noqa: BLE001
            log.debug("autostart state unknown: %s", e)

    def toggle_autostart(self) -> None:
        """Register / unregister the per-user \"LocalFlow\" logon task (no elevation needed)."""
        want = not self._autostart_on

        def _run():
            try:
                ok, msg = (autostart.enable() if want else autostart.disable())
            except Exception as e:  # noqa: BLE001
                ok, msg = False, f"{type(e).__name__}: {e}"
            self.refresh_autostart()
            if ok:
                log.info("autostart -> %s", "on" if want else "off")
                self.tray.notify(
                    "LocalFlow will start automatically when you sign in to Windows."
                    if want else "LocalFlow will no longer start automatically.",
                    "LocalFlow",
                )
            else:
                log.error("autostart change failed: %s", msg)
                self.tray.notify(f"Could not change autostart: {msg}", "LocalFlow")

        threading.Thread(target=_run, name="autostart", daemon=True).start()

    FILE_MENU_HINT = (f'Right-click an audio or video file and choose "{explorer_menu.LABEL}". '
                      'On Windows 11 it is under "Show more options".')

    def _add_file_menu(self) -> None:
        """The entry for files is there from the first start on. After that it is up to the user."""
        if not self.cfg["ui"].get("add_file_menu"):
            return
        self.cfg["ui"]["add_file_menu"] = False
        try:
            oldconfig._write(self.cfg_path, self.cfg, {"add_file_menu": ("true", "false")})
            added = explorer_menu.add()
        except OSError as e:
            log.warning("could not add the entry to Explorer's menu: %s", e)
            return
        if added:
            log.info("Explorer menu -> on")
            if not self.cfg["ui"].get("show_tour"):  # which tells it too
                self.tray.notify(f"{self.FILE_MENU_HINT}\nTo take it out: right-click the dot, Right-click a file to transcribe.",
                                 "New: turn a recording into text")

    @staticmethod
    def _add_icons() -> None:
        """What an older version put into Windows gets the icon too."""
        try:
            explorer_menu.add_icon()
        except OSError as e:
            log.warning("could not add the icon to Explorer's menu: %s", e)
        shortcuts.repair()

    def toggle_explorer_menu(self) -> None:
        """Add / remove "Transcribe with LocalFlow" in Explorer's right-click menu."""
        want = not explorer_menu.is_enabled()
        try:
            if want:
                explorer_menu.enable()
            else:
                explorer_menu.disable()
        except OSError as e:
            log.error("Explorer menu change failed: %s", e)
            self.tray.notify(f"Could not change the right-click menu: {e}")
            return
        log.info("Explorer menu -> %s", "on" if want else "off")
        self.tray.notify(self.FILE_MENU_HINT if want else "Removed from the right-click menu.")

    def set_volume(self, level: int) -> None:
        self.cfg["ui"]["sounds"] = level > 0
        if level:
            self.cfg["ui"]["sound_volume"] = level
        self.save_cfg()
        sounds.play("handsfree", level)  # what it sounds like now

    def toggle_force_scancode(self) -> None:
        self.cfg["inject"]["force_scancode"] = not self.cfg["inject"].get("force_scancode", False)
        self.save_cfg()
        log.info("force keystroke typing -> %s", self.cfg["inject"]["force_scancode"])

    # ------------------------------------------------------------------ low VRAM mode
    def low_vram_on(self) -> bool:
        return parakeet_quantization(self.cfg) == "int8"

    def busy(self) -> bool:
        """True while audio is being captured or an utterance is in the pipeline."""
        return self.handsfree or self.state in ("listening", "handsfree", "processing")

    def toggle_low_vram(self) -> None:
        """Switch the speech model between full precision and the compact int8 build.

        Measured on an RTX 4070 SUPER: 3,019 MB and 74 ms per dictation at full precision,
        625 MB and 429 ms at int8, with word-for-word identical transcripts on four real
        recordings. So this trades about a third of a second for about 2.4 GB of VRAM. On a CPU
        int8 is the faster one too, and the default (asr.parakeet_quantization).
        """
        if engine_name(self.cfg) != "parakeet":
            self.tray.notify("Low VRAM mode applies to the Parakeet speech engine only.", "LocalFlow")
            return
        if self.busy():
            self.tray.notify("LocalFlow is busy. Finish this dictation, then try again.", "LocalFlow")
            return
        if self._call_needs_engine():
            return
        if self._switching:
            self.tray.notify("The other speech model is still being downloaded.", "LocalFlow")
            return
        self._switching = True
        threading.Thread(target=self._switch_precision, args=(not self.low_vram_on(),), name="low-vram", daemon=True).start()

    def _switch_precision(self, want_int8: bool) -> None:
        """Download the other speech model if needed, then load it, then save the setting. Dictation
        goes on with the old model until then, and keeps it if anything fails."""
        on_nvidia = gpu.speech_on_nvidia()
        label = "Full precision" if not want_int8 else "Low VRAM mode" if on_nvidia else "The compact speech model"
        asr_cfg = self.cfg["asr"]
        old = asr_cfg.get("parakeet_quantization")
        new = "int8" if want_int8 else None if on_nvidia else "fp32"  # unset means int8 without an NVIDIA card
        try:
            wanted = {**self.cfg, "asr": {**asr_cfg, "parakeet_quantization": new}}
            if not model_is_cached(wanted) and asr_cfg.get("parakeet_model") == PARAKEET_MODEL:
                which = "compact" if want_int8 else "full-precision"
                self.tray.notify(f"Downloading the {which} speech model ({download_size(wanted)}). This happens once. "
                                 "You can keep dictating.", "LocalFlow")
                if not modelfetch.fetch(self.cfg, modelfetch.SPEECH["int8" if want_int8 else None]):
                    self.tray.notify(f"The {which} speech model could not be downloaded, so nothing was changed. "
                                     "Check the internet connection and try again.", "LocalFlow")
                    return
            with self._pipe_lock:  # after the dictations that are waiting
                with self._pause_lock:  # not while it is being paused or resumed
                    later = self.paused or not self.ready
                    if later:
                        asr_cfg["parakeet_quantization"] = new
                        self.save_cfg()
                    if self.paused:
                        self.engine = None  # Resume makes a new one
                if later:
                    self.tray.notify(f"{label} will be used the next time the speech model loads.", "LocalFlow")
                    return
                self._set_worker_state("loading")
                t = time.perf_counter()
                try:
                    asr_cfg["parakeet_quantization"] = new
                    self.replace_engine(warm=True)
                except Exception as e:  # noqa: BLE001
                    log.exception("switching to %s failed", label)
                    asr_cfg["parakeet_quantization"] = old
                    try:
                        self.replace_engine(warm=True)
                    except Exception:  # noqa: BLE001
                        log.exception("the previous speech model cannot be loaded either")
                        self._set_worker_state("error")
                        self.tray.notify(f"The speech model could not be loaded: {e}\n{self.LOAD_REMEDY}", "LocalFlow error")
                        return
                    self._set_worker_state("paused" if self.paused else "idle")
                    self.tray.notify(f"Could not switch, so nothing was changed: {e}", "LocalFlow error")
                    return
                self.save_cfg()
                self._set_worker_state("paused" if self.paused else "idle")
            ms = (time.perf_counter() - t) * 1000
            log.info("%s active: speech engine reloaded in %.0f ms (GPU=%s)", label, ms, self.engine.on_gpu())
            self.tray.notify(
                f"{label} is active." if not on_nvidia else
                "Low VRAM mode is on: the speech model now uses about 0.6 GB instead of 3.0 GB, "
                "and each dictation takes about a third of a second longer."
                if want_int8 else
                "Full precision is back: about 3.0 GB of video memory, fastest recognition.",
                "LocalFlow",
            )
        finally:
            self._switching = False

    def toggle_hide_fullscreen(self) -> None:
        on = not self.cfg["ui"].get("hide_when_fullscreen", False)
        self.cfg["ui"]["hide_when_fullscreen"] = on
        self.save_cfg()
        self.pill.set_suppressed(on and self.fullscreen.fullscreen)

    def toggle_auto_pause(self) -> None:
        on = not self.cfg["gpu"].get("auto_pause_fullscreen", False)
        self.cfg["gpu"]["auto_pause_fullscreen"] = on
        self.save_cfg()
        if on and self.fullscreen.fullscreen and not self.paused:
            self.pause(auto=True)

    # ------------------------------------------------------------------ fullscreen / GPU friendliness
    def _on_fullscreen_change(self, fullscreen: bool, info: winfocus.ForegroundInfo) -> None:
        """Watcher thread callback (1 s poll)."""
        self.tour.fullscreen(fullscreen)
        if self.cfg["ui"].get("hide_when_fullscreen", False):
            self.pill.set_suppressed(fullscreen)
        if not self.cfg["gpu"].get("auto_pause_fullscreen", False):
            return
        if self._auto_resume_timer:
            self._auto_resume_timer.cancel()
            self._auto_resume_timer = None
        if fullscreen:
            if not self.paused and self.ready:
                threading.Thread(target=self.pause, kwargs={"auto": True}, name="auto-pause", daemon=True).start()
        elif self.paused and getattr(self, "_auto_paused", False):
            delay = float(self.cfg["gpu"].get("auto_resume_delay_s", 5))
            self._auto_resume_timer = threading.Timer(delay, self._auto_resume)
            self._auto_resume_timer.daemon = True
            self._auto_resume_timer.start()

    def _auto_resume(self) -> None:
        if self.paused and not self.fullscreen.fullscreen:
            self.resume()

    def pause(self, auto: bool = False) -> None:
        """Unload Parakeet and evict gemma from VRAM. A dictation only gives the error sound until Resume."""
        if auto and self.calls is not None and self.calls.busy:
            return  # the call itself may be the fullscreen window
        if not auto and self._call_needs_engine():
            return
        with self._pause_lock:
            if self.paused or not self.ready:
                return
            if self.handsfree:
                self.toggle_handsfree()
            elif self.state == "listening":
                self.cancel()
            self.paused = True
            self._auto_paused = auto
            self.set_state("paused")
            t = time.perf_counter()
            try:
                if self.engine is not None:
                    with self.engine_lock():
                        self.engine.unload()
            except Exception:
                log.exception("ASR unload failed")
            gc.collect()
            if self.llm_ok:
                self.llm.unload()
            log.info("paused (%s): ASR + LLM unloaded in %.0f ms; GPU free", "auto" if auto else "manual", (time.perf_counter() - t) * 1000)
            self.tray.set_state("paused", "LocalFlow — paused (memory freed)")

    def resume(self) -> None:
        with self._pause_lock:
            if not self.paused:
                return
            self._quick_s, self._pushed_s = float("inf"), 0.0
            self.set_state("loading")
            t = time.perf_counter()
            try:
                with self.engine_lock():
                    if self.engine is None:
                        self.engine = self._new_engine()
                    self.engine.load()
                    self.engine.warmup()
            except Exception as e:
                log.exception("ASR reload failed")
                self.set_state("error", "ASR reload failed")
                self.tray.notify(f"ASR reload failed: {e}", "LocalFlow error")
                return
            self.paused = False
            self._auto_paused = False
            self.set_state("idle")
            log.info("resumed: ASR reloaded in %.0f ms (GPU=%s)", (time.perf_counter() - t) * 1000, self.engine.on_gpu())
        if self.llm_ok and self._llm_wanted():
            self.llm.warm_now(level=self.cfg["cleanup"]["level"])

    def about(self) -> None:
        engine = getattr(self.engine, "name", self.cfg["asr"].get("engine", "?"))
        gpu_txt = "GPU" if (self.engine is not None and self.engine.on_gpu()) else "CPU"
        self.tray.notify(
            f"LocalFlow {__version__}\n"
            f"ASR: {engine} ({gpu_txt}) | clean-up: "
            f"{'rules, plus AI for messy sentences' if self.llm_ok and self._llm_level_on() else 'rules only'}\n"
            f"Python {platform.python_version()} | fully local, nothing is uploaded\n"
            "Diagnostics: double-click doctor.bat (or Run doctor in this menu)",
            f"About LocalFlow {__version__}",
        )

    def run_doctor(self) -> None:
        """Open a console window running doctor.bat, so the report can be read and copied."""
        repo = config.PROJECT_DIR
        bat = repo / "doctor.bat"
        if not bat.exists():
            self.tray.notify("doctor.bat is missing from the LocalFlow folder.", "LocalFlow")
            return
        try:
            import subprocess

            subprocess.Popen(["cmd", "/c", "start", "", "doctor.bat"], cwd=str(repo))
        except Exception as e:
            log.warning("could not start doctor.bat: %s", e)
            self.tray.notify(f"Could not run doctor.bat: {e}", "LocalFlow")

    def _open_text(self, path: Path) -> None:
        try:
            open_text(path)
        except OSError as e:
            log.warning("%s could not be opened: %s", path.name, e)
            self.tray.notify(f"{path.name} could not be opened. It is in {path.parent}", "LocalFlow")

    def open_history(self) -> None:
        if self.history.path.exists():
            self._open_text(self.history.path)
        else:
            self.tray.notify("No history yet.")

    def _pill_moved(self, x: int, y: int) -> None:
        self.cfg["ui"]["pill_x"], self.cfg["ui"]["pill_y"] = int(x), int(y)
        self.save_cfg()

    def _volume(self) -> int:
        return sounds.volume(self.cfg["ui"])

    def _sound_items(self) -> list:
        now = self._volume()
        nearest = min((v for _, v in sounds.VOLUMES), key=lambda v: abs(v - now)) if now else 0
        return [("radio", name, (lambda v=v: nearest == v), (lambda v=v: self.set_volume(v)))
                for name, v in (("Off", 0), *sounds.VOLUMES)]

    # ------------------------------------------------------------------ startup
    # Failure sentences for the notification. Each one names what actually went wrong; the
    # remedy below is appended to all of them, because it is the same in every case.
    LOAD_REMEDY = (
        "LocalFlow is running but cannot transcribe. Right-click the dot → Restart LocalFlow to "
        "try again, or pick another one under \"Speech model\"."
    )

    def _load_failure_reason(self, e: Exception) -> str:
        """One plain sentence naming the real cause of a failed engine load."""
        engine = engine_name(self.cfg)
        label = "Whisper" if engine == "whisper" else "speech"
        detail = str(e).strip().splitlines()[0][:200] or type(e).__name__
        text = f"{type(e).__name__} {e}".lower()
        if "offline" in text or "cached snapshot" in text or "localentrynotfound" in text:
            return (f"The {label} model could not be downloaded (no internet, or huggingface.co "
                    "could not be reached).")
        if "connection" in text or "timed out" in text or "timeout" in text or "dns" in text:
            return f"The {label} model could not be downloaded: {detail}"
        if "no space" in text or "errno 28" in text:
            return f"There is not enough disk space for the {label} model."
        return f"The {label} model could not be loaded: {detail}"

    def _fail_load(self, reason: str, title: str = "LocalFlow: speech engine") -> None:
        """Record a failed load, tell the user, and stay alive in the error state.

        The reason is shown as a notification and saved for --doctor.
        """
        self.load_error = reason
        try:
            config.save_last_error(reason, engine=str(self.cfg["asr"].get("engine", "")))
        except Exception:  # noqa: BLE001 - recording the failure must never add a second one
            log.debug("could not record the load failure", exc_info=True)
        try:
            self.set_state("error", reason)
        except Exception:  # noqa: BLE001
            log.debug("could not set the error state", exc_info=True)
        try:
            self.tray.set_state("error", "LocalFlow — cannot transcribe (see the notification)")
            self.tray.notify(f"{reason}\n{self.LOAD_REMEDY}", title)
        except Exception:  # noqa: BLE001
            log.debug("could not show the error notification", exc_info=True)
        # the menu, the dot and the log stay usable; the hotkeys do not start, because there is
        # nothing behind them, and start_recording() refuses while `ready` is False anyway
        self.refresh_autostart()

    def load_models(self) -> None:
        """Load the speech engine and start everything that depends on it.

        Nothing in here may raise: this runs on the tray's setup thread, and an exception that
        escapes takes the whole app down with no message.
        """
        try:
            self._load_models()
        except Exception as e:  # noqa: BLE001 - last line of defence; the app must survive
            log.exception("startup failed")
            self._fail_load(self._load_failure_reason(e))

    def _load_models(self) -> None:
        # First run after install.bat -SkipSmoke: the model is not cached yet, so engine.load()
        # will spend several minutes downloading it. Say so, or the app just looks hung.
        downloading = not model_is_cached(self.cfg)
        try:
            self.set_state("loading")
            if downloading:
                size = download_size(self.cfg)
                msg = (
                    f"Downloading the speech model ({size}). This happens once and can take "
                    "several minutes on a normal connection. The blue arc in the dot stops when LocalFlow is ready."
                )
                log.info("Speech model is not cached yet - downloading it now (%s, one time).", size)
                self.tray.set_state("loading", "LocalFlow — downloading speech model (one time)…")
                self.tray.notify(msg, "LocalFlow: first-run download")
            t = time.perf_counter()
            self.engine = self._new_engine()
            self.engine.load()
            ms_load = (time.perf_counter() - t) * 1000
            voice.prepare()
            ms_warm = self.engine.warmup()
            self._learn_quick()
            log.info("ASR %s ready: load %.0f ms, warmup %.0f ms, GPU=%s", self.engine.name, ms_load, ms_warm, self.engine.on_gpu())
        except CudaNotActiveError as e:
            log.error("%s", e)
            self.load_error = f"{e} Set asr.allow_cpu_fallback: true to run on CPU."
            config.save_last_error(self.load_error, engine=str(self.cfg["asr"].get("engine", "")))
            self.set_state("error", "CUDA not active")
            self.tray.set_state("error", "LocalFlow — cannot transcribe (see the notification)")
            self.tray.notify(f"{e}\nSet asr.allow_cpu_fallback: true to run on CPU.\n{self.LOAD_REMEDY}",
                             "LocalFlow: GPU error")
            self.refresh_autostart()
            return
        except Exception as e:
            log.exception("ASR load failed")
            reason = self._load_failure_reason(e)
            if downloading and "could not be downloaded" not in reason:
                reason = f"The speech model could not be downloaded: {str(e).splitlines()[0][:200]}"
            self._fail_load(reason, "LocalFlow: speech model")
            return
        config.clear_last_error()
        self.load_error = ""

        try:
            self.recorder.open()
        except Exception as e:
            log.error("audio open failed: %s", e)
            self.tray.notify(f"Microphone error: {e}", "LocalFlow")

        if not self._llm_wanted():
            log.info("AI cleanup is off (%s); Ollama is not contacted", self._llm_off() or "built-in rules only")
        elif self.llm_mon.start():
            self._on_llm_back()  # in the background; dictation uses the rules until the model is warm
        elif self.llm.available():
            log.warning("Ollama is running but model %s is missing (ollama pull %s); LLM cleanup disabled "
                        "until it appears (re-checked every 30 s)", self.llm.model, self.llm.model)
        else:
            log.warning("Ollama not reachable at %s; rules-only cleanup for now (re-checking every 30 s)", self.llm.host)

        self.refresh_autostart()
        self.ready = True
        self.hotkeys.start()
        self.fullscreen.start()
        self.set_state("idle")
        self.tray.set_state("idle", f"LocalFlow {__version__} — hold {'+'.join(sorted(self.hotkeys.ptt))} to talk")
        log.info("LocalFlow %s ready.", __version__)
        if self.startup_notice:
            self.tray.notify(self.startup_notice, "LocalFlow: clean-up")
        self._add_file_menu()
        self._add_icons()
        self.tour.offer()
        self.calls.recover()
        threading.Thread(target=self._fetch_models, name="model-fetch", daemon=True).start()

    def _fetch_models(self) -> None:
        """Get what is missing in the background. The wanted speech model replaces its stand-in as soon as
        nobody is using that."""
        if not modelfetch.fetch_missing(self.cfg) or engine_name(self.cfg) == getattr(self.engine, "name", ""):
            return
        while self.busy() or self.paused or self.calls.busy or self._queue.unfinished_tasks:
            time.sleep(5)
        with self._pipe_lock:
            try:
                self.replace_engine(warm=True)
                log.info("the speech model is now %s", self.engine.name)
            except Exception:  # noqa: BLE001 - the next dictation loads it again
                log.exception("switching to the new speech model failed")

    def _new_engine(self):
        engine = create_engine(self.cfg)
        if hasattr(engine, "on_drop"):
            engine.on_drop = self._tell_dropped
        return engine

    def _tell_dropped(self) -> None:
        self.tray.notify("A part of your speech could not be made out and was left out. Please read the text again.", "LocalFlow")

    # ------------------------------------------------------------------ recording
    def start_recording(self, polish: bool = False) -> None:
        if not self.ready or self.state in ("listening", "handsfree"):
            return
        if self.paused:
            sounds.play("error", self._volume())  # engines unloaded: Resume from the tray / dot menu first
            return
        self.polish_mode = polish
        if polish:
            self._prepare_polish()
        else:
            self._prepare_llm(self._level_for_window(inject.foreground_window_title()))
        try:
            self.recorder.start()
        except Exception as e:
            self._no_microphone(e)
            return
        self._ahead = self._start_ahead()
        self.set_state("listening")
        sounds.play("start", self._volume())
        self._start_level_feed()

    def _no_microphone(self, e: Exception) -> None:
        self.set_state("error", "Mic error")
        log.error("recorder.start failed: %s", e)
        sounds.play("error", self._volume())
        self.tray.notify("No microphone could be opened, so nothing is being recorded. Is it plugged in, and may apps use it "
                         "(Windows Settings > Privacy & security > Microphone)?")

    def _start_level_feed(self) -> None:
        def feed():
            told = False
            while self.state in ("listening", "handsfree"):
                if not told and self.recorder.dead():
                    told = True
                    log.warning("the microphone stopped delivering sound during a dictation")
                    sounds.play("error", self._volume())
                    self.tray.notify("The microphone was disconnected. What you said until then is kept and will be typed when you finish.")
                self.pill.set_level(0.0 if told else self.recorder.level)
                time.sleep(0.05)

        self._level_thread = threading.Thread(target=feed, daemon=True)
        self._level_thread.start()

    def stop_recording(self, held_ms: float = 1e9) -> None:
        if self.handsfree or self.state != "listening":
            return
        if held_ms <= self.tap_max_ms:
            # a tap (possibly the first half of a double-tap) is not an utterance
            self._drop_recording()
            self.set_state("idle")
            return
        self._submit(self.recorder.stop(), self.polish_mode, False)
        sounds.play("stop", self._volume())

    def _submit(self, audio, polish: bool | str, from_handsfree: bool) -> None:
        """Queue a finished recording. The state changes first: the next one may start right away."""
        self.set_state("processing")
        ahead, self._ahead = self._ahead, None
        if ahead is not None:
            ahead.close()
        inject.look_at_clipboard()
        self._queue.put((audio, polish, from_handsfree, ahead))

    def toggle_handsfree(self) -> None:
        if not self.ready:
            return
        if self.paused and not self.handsfree:
            sounds.play("error", self._volume())
            return
        if self.handsfree:
            self.handsfree = False
            # whole: the text of the whole speech at once, cleaned at the enhanced level
            self._submit(self.recorder.stop(),
                         self.cfg["cleanup"].get("handsfree_level", "none") if self._handsfree_whole() else False, True)
            sounds.play("handsfree_off", self._volume())
            log.info("hands-free off")
        else:
            chunked = not self._handsfree_whole()
            try:
                if self.state == "listening" and self.recorder.recording:
                    self.recorder.set_chunked(chunked)  # PTT hold upgraded to hands-free
                    if chunked:
                        self._drop_ahead()
                else:
                    self.recorder.start(chunked=chunked)
                    self._ahead = None if chunked else self._start_ahead()
            except Exception as e:
                self._no_microphone(e)
                return
            self.handsfree = True
            self.polish_mode = False
            self._prepare_llm(self.cfg["cleanup"].get("handsfree_level", "none") if not chunked
                              else self.cfg["cleanup"].get("level", "none"))
            self.set_state("handsfree")
            sounds.play("handsfree", self._volume())
            self._start_level_feed()
            if chunked:
                log.info("hands-free on (chunked: paste at each %d ms pause)",
                         self.cfg["audio"].get("handsfree_silence_ms", 700))
            else:
                log.info("hands-free on (whole: pasted when you stop; cleanup level %s)",
                         self.cfg["cleanup"].get("handsfree_level", "none"))

    def _handsfree_whole(self) -> bool:
        return str(self.cfg["audio"].get("handsfree_mode", "whole")).lower() != "chunked"

    def _on_chunk(self, audio) -> None:
        """Called from the audio thread when a hands-free pause closes a chunk."""
        self._queue.put((audio, False, True, None))

    def _on_max_duration(self) -> None:
        log.info("max duration reached; finalising")
        if self.handsfree:
            self.toggle_handsfree()
        else:
            self.stop_recording()

    def cancel(self) -> None:
        if self.state in ("listening", "handsfree") or self.handsfree:
            self._drop_recording()
            self.handsfree = False
            self.set_state("idle")
            sounds.play("cancel", self._volume())
            log.info("cancelled")

    def _insert_method(self) -> str:
        icfg = self.cfg["inject"]
        return inject.resolve_method(icfg.get("method", "auto"), icfg.get("type_apps"),
                                     force_scancode=bool(icfg.get("force_scancode", False)))

    def _remember_place(self, text: str) -> None:
        """The cursor stands behind `text` now. Our own Ctrl+V comes past the key listener as well, a moment later."""
        self._last_put = (text, winfocus.foreground_window(), time.monotonic() + OWN_KEYS_S)

    def _joint(self, text: str, method: str) -> str:
        """A space when this dictation follows the last one: same window, and no key or mouse button since."""
        before, window, at = self.__dict__.get("_last_put") or ("", 0, 0.0)
        if (not before or not self.cfg["inject"].get("join_dictations", True) or not window or winfocus.foreground_window() != window
                or getattr(self.__dict__.get("hotkeys"), "touched_at", 0.0) > at or time.monotonic() - at > JOIN_S):
            return ""
        return inject.joint(before, text, self._takes_line_breaks(method))

    @staticmethod
    def _takes_line_breaks(method: str) -> bool:
        """Typed text presses Enter at a line break, and a terminal runs every pasted line."""
        return method == "paste" and layout.destination(winfocus.foreground().process) != "terminal"

    def _drop_recording(self) -> None:
        self.recorder.cancel()
        self._drop_ahead()

    def _drop_ahead(self) -> None:
        ahead, self._ahead = self._ahead, None
        if ahead is not None:
            ahead.cancel()

    # ------------------------------------------------------------------ transcribing during the recording
    def _start_ahead(self) -> Ahead | None:
        """Transcribe this recording while it is made, and keep a graphics card awake meanwhile. The
        processor of a laptop is spared: it does nothing until 3 s were said, or 8 s if it is busy or the
        battery is being saved, and nothing twice."""
        engine = self.engine
        on_card = getattr(engine, "on_gpu", bool)()
        pieces = getattr(engine, "in_pieces", False) and self._window_s() > 0
        if not pieces and not on_card:
            return None
        number, load = self.recorder.number, cpu.Load()
        pace = dict(keep_s=12.0, long_s=15.0, min_s=0.6, rest=0.5) if on_card else \
            dict(once=True, min_s=lambda: 8.0 if load.busy() else 3.0, rest=0.5, overlap_s=3.0, trust_s=0.7)
        return Ahead(
            lambda first: self.recorder.blocks(first, number), self._decode_ahead if pieces else None,
            stop=Stop, free=self._engine_idle, wake=self._wake_card if on_card else None,
            repair=lambda: self.replace_engine(failed=engine), sr=self.recorder.sr, max_s=self._window_s(),
            stoppable=getattr(engine, "stops_soon", True), cost_s=lambda seconds: self._cost_s * seconds, **pace).start()

    def _engine_idle(self) -> bool:
        """Nobody else needs the speech engine now."""
        return not (self.paused or self.engine is None or self._queue.unfinished_tasks
                    or self._pipe_lock.locked() or self.engine_lock().waiting())

    def _keep_awake(self) -> None:
        """The phone is recording: have the card awake when the recording arrives."""
        self._stop_awake()
        if self.engine is not None and self.ready and not self.paused and self.engine.on_gpu():
            self._awake = Ahead(lambda n: [], None, stop=Stop, free=self._engine_idle, wake=self._wake_card).start()
            timer = threading.Timer(Ahead.AWAKE_S, self._awake.cancel)
            timer.daemon = True
            timer.start()

    def _stop_awake(self) -> None:
        awake, self._awake = self._awake, None
        if awake is not None:
            awake.cancel()

    def _wake_card(self) -> float:
        """Do a little work on the card while the user speaks. Returns the seconds until the next time.

        A card that rests needs 0.3-0.4 s of work before its clocks go up, and lowers them again within a
        tenth of a second. Kept at work it takes 36 W and does 6 s of speech in 90 ms; with a run every
        quarter of a second it takes 23 W and 150 ms, asleep more than 200 (RTX 4070 SUPER). Whether it is
        awake shows in the time of a run: about 40 ms, or 200."""
        if not self.engine.on_gpu() or not self.engine_lock().acquire(blocking=False):
            return WAKE_SELDOM_S  # the processor stands in for it, or somebody is using it
        try:
            t = time.perf_counter()
            self.engine.wake()
            took = time.perf_counter() - t
        finally:
            self.engine_lock().release()
        if not self.engine.on_gpu():  # it has just been given up
            return WAKE_SELDOM_S
        self._quick_s = min(self._quick_s, took)
        if took < 1.7 * self._quick_s + 0.005:
            self._pushed_s = 0.0
        else:
            self._pushed_s += took
        return 0.0 if self._pushed_s < WAKE_PUSH_S else WAKE_SELDOM_S

    def _learn_quick(self) -> None:
        """How long the wake-up takes on a card that is awake, right after the model was loaded."""
        self._quick_s, self._pushed_s = float("inf"), 0.0
        if self.engine.on_gpu() and hasattr(self.engine, "wake"):
            for _ in range(8):
                self._wake_card()

    def _decode_ahead(self, audio, stop: Stop | None) -> str:
        """One window of the recording being made, or its last one (without `stop`)."""
        audio = self.recorder.prepare(audio)
        lock = self.engine_lock()
        while not lock.acquire(timeout=-1 if stop is None else 0.05):
            if stop.is_set():
                raise Stopped
        try:
            t = time.perf_counter()
            with cpu.full_speed():
                text = self.engine.transcribe(audio, stop) if self.engine.can_stop else self.engine.transcribe(audio)
            seconds = len(audio) / self.recorder.sr
            if seconds > 3:
                cost = (time.perf_counter() - t) / seconds
                self._cost_s = cost if not self._cost_s else 0.7 * self._cost_s + 0.3 * cost
            return text
        finally:
            lock.release()

    def _window_s(self) -> float:
        """The longest piece of audio the engine gets, 0 = everything in one go."""
        wanted = float((self.cfg.get("asr") or {}).get("max_chunk_s", 30) or 0)
        limit = getattr(self.engine, "window_s", 0.0) or MAX_WINDOW_S
        return min(wanted, limit) if wanted > 0 else 0.0

    def repaste(self) -> None:
        icfg = self.cfg["inject"]
        method = self._insert_method()
        laid_out, plain = self.__dict__.get("_last_result") or ("", "")
        text = laid_out if self._takes_line_breaks(method) else plain  # it may go to another window now
        if text and inject.inject(
            text,
            method=method,
            restore_ms=int(icfg.get("restore_clipboard_ms", 150)),
            scancode_delay_ms=int(icfg.get("scancode_delay_ms", 12)),
            scancode_newlines=bool(icfg.get("scancode_newlines", False)),
            scancode_max_chars=int(icfg.get("scancode_max_chars", 500)),
        ):
            self._remember_place(text)
            log.info("re-pasted last text (%s)", method)

    # ------------------------------------------------------------------ pipeline
    stuck = False  # a dictation has been under way for far too long

    def _got_stuck(self, audio) -> None:
        """It has taken so long that it will hardly end. The dots must not go on for ever: say so, keep the
        recording, and write down what every thread is waiting for."""
        self.stuck = True
        names = {t.ident: t.name for t in threading.enumerate()}
        for ident, frame in sys._current_frames().items():
            where = [f"{Path(f.f_code.co_filename).name}:{line} {f.f_code.co_name}" for f, line in traceback.walk_stack(frame)]
            log.error("stuck: %s waits in %s", names.get(ident, ident), " < ".join(where[:7]))
        saved = self._save_failed_audio(audio)
        self._set_worker_state("error")
        self._notify_failed("This dictation got stuck. Right-click the dot and choose Restart LocalFlow, then say it again.", saved)

    def _worker_loop(self) -> None:
        while True:
            audio, polish, from_handsfree, ahead = self._queue.get()
            limit = threading.Timer(STUCK_S + STUCK_PER_S * len(audio) / self.recorder.sr, self._got_stuck, (audio,))
            limit.daemon = True
            limit.start()
            try:
                with self._pipe_lock:
                    self._process(audio, polish, from_handsfree, ahead)
            except Exception:
                log.exception("pipeline failed")
                saved = self._save_failed_audio(audio)
                self._set_worker_state("error")
                self._notify_failed("This dictation could not be finished.", saved)
            finally:
                limit.cancel()
                self.stuck = False
                self._queue.task_done()

    def _level_for_window(self, title: str) -> str:
        level = self.cfg["cleanup"].get("level", "none")
        for sub, lv in (self.cfg["cleanup"].get("per_app") or {}).items():
            if sub and sub.lower() in title.lower():
                return lv
        return level

    def _after_state(self, ok: bool = True) -> None:
        if self.handsfree:
            self.set_state("handsfree")
        else:
            self._set_worker_state("done" if ok else "error")

    def _set_worker_state(self, state: str) -> None:
        """Show how a dictation is going, unless the user is already recording the next one."""
        if not self.recorder.recording:
            self.set_state(state)

    def engine_lock(self) -> FairLock:
        """Held while the speech engine runs or is replaced, by dictation and calls alike. A thread
        that needs `_pipe_lock` too takes that one first."""
        return self.__dict__.setdefault("_asr_lock", FairLock())

    def replace_engine(self, failed=None, warm: bool = False) -> None:
        """Load the speech engine again. With `failed`, only if nobody has replaced that one yet."""
        with self.engine_lock():
            if failed is not None and self.engine is not failed:
                return
            if self.engine is not None:
                try:
                    self.engine.unload()
                except Exception:  # noqa: BLE001 - it is being thrown away
                    log.debug("engine.unload failed", exc_info=True)
            gc.collect()
            self.engine = self._new_engine()
            self.engine.load()
            self._quick_s, self._pushed_s = float("inf"), 0.0
            if warm:
                self.engine.warmup()

    def _transcribe(self, prepared) -> str:
        """engine.transcribe, in pieces that overlap when the clip is longer than the engine takes.

        faster-whisper windows long audio itself, so Whisper always gets the whole clip.
        """
        with self.engine_lock(), cpu.full_speed():
            max_s = self._window_s()
            sr = getattr(getattr(self, "recorder", None), "sr", 16000)
            if getattr(self.engine, "name", "") == "whisper" or max_s <= 0 or len(prepared) <= max_s * sr:
                return self.engine.transcribe(prepared)
            return Stitcher(self.engine.transcribe, sr, max_s).finish(prepared)

    def run_pipeline(self, audio, *, mode: str = "ptt", level_override: str | None = None, app_title: str = "",
                     line_breaks: bool = True, phone: bool = False, ahead: Ahead | None = None,
                     tell: bool = False) -> PipelineResult:
        """Audio -> text, with no side effects (no state change, injection, history or log line).

        mode: "ptt" (one phrase, cleaned at cleanup.level / per_app for `app_title`),
              "polish" (the polish hotkey: llm.polish at level high),
              "handsfree" (a whole speech: llm.cleanup_long at cleanup.handsfree_level, in
              sentence-aligned segments).
        `level_override` replaces the mode's level. `line_breaks=False`: the text goes to a place where
        a line break does harm, so lists and letters stay in one line. `phone`: `app_title` is an app on
        the phone. `ahead` has transcribed some of this audio already. `tell`: say so when it takes
        long. Raises ASRError if the engine fails.
        """
        t0 = time.perf_counter()
        ccfg = self.cfg["cleanup"]
        res = PipelineResult(audio_s=round(len(audio) / self.recorder.sr, 2))
        ok, why = self.recorder.is_usable(audio)
        if not ok:
            res.empty, res.reason = True, f"dropped: {why}"
            res.timings["total_ms"] = (time.perf_counter() - t0) * 1000
            return res
        patience = threading.Timer(PATIENCE_S, self._tell_waiting)
        patience.daemon = True
        if tell:
            patience.start()
        try:
            raw, ms_asr = self._speech_to_text(audio, ahead)
        finally:
            patience.cancel()
        res.raw = raw or ""
        res.timings["asr_ms"] = ms_asr
        if ms_asr > SLOW_ASR_MS:
            if self.engine is None or self.engine.on_gpu():  # usually a game, a render or another model holding the card
                log.warning("slow transcription (%.0f ms) - something else may be using the GPU", ms_asr)
            elif ms_asr > SLOW_CPU_SHARE * 1000 * res.audio_s:
                log.warning("slow transcription (%.0f ms) - the processor may be busy with something else", ms_asr)
        if not raw or not re.search(r"\w", raw):
            # silence / breath noise: the ASR returns nothing (or just punctuation) -> drop quietly
            spoken = voice.unheard(self.recorder.prepare(audio), []) > UNHEARD_S
            res.empty, res.reason = True, NOT_UNDERSTOOD if spoken else f"silence ({why})"
            res.timings["total_ms"] = (time.perf_counter() - t0) * 1000
            return res
        if len(raw.split()) <= voice.FEW_WORDS and voice.made_up(raw, self.recorder.prepare(audio)):
            log.info("%.1fs audio: a noise and no voice, so nothing is typed", res.audio_s)
            res.empty, res.reason = True, f"silence ({why}, no voice)"
            res.timings["total_ms"] = (time.perf_counter() - t0) * 1000
            return res

        whole_speech = mode == "handsfree"
        polish = mode == "polish"
        if level_override:
            level = level_override
        elif whole_speech:
            level = ccfg.get("handsfree_level", "none")
        elif polish:
            level = "high"
        else:
            level = self._level_for_window(app_title)
        res.level = level
        # the rules need no model: spoken punctuation, clear corrections, and at the end the layout
        t = time.perf_counter()
        try:
            cr = cleanup.clean(raw, ccfg, arrange=False)
        except Exception as e:  # noqa: BLE001 - what was said is worth more than how it looks
            log.error("the text rules failed (%s); the text stays as it was heard", type(e).__name__)
            cr = cleanup.CleanResult(raw)
        ms_rules = (time.perf_counter() - t) * 1000
        text = cr.text
        res.press_enter, res.snippet_fired = cr.press_enter, cr.snippet_fired

        # Text that is already clean is not sent to the model: that saves the wait, and nothing can go
        # wrong with it. Breaker open = the model stalled within the last llm.breaker_s: skip it too.
        ms_llm, used = 0.0, False
        there = self.llm_mon.ok if polish else self.llm_ok  # polish was asked for, so it needs no trial
        if text and level != "none" and there and not cr.snippet_fired and (
                polish or guard.needs_model(text, ccfg.get("backtrack_strong") or [])) and not _breaker_open(self.llm):
            t_llm = time.perf_counter()  # every cleanup bound counts from here, /api/ps included
            # A cold model costs 7-19 s and a contended one usually runs out the timeout and is
            # thrown away anyway, so ask first (a few ms) and skip rather than make the user
            # wait. Checked here, before the branch, so a long hands-free speech is covered too.
            cold = llm.skip_because_cold(
                self.llm, level=level if level in llm.LEVEL_RULES else "light",
                enabled=not polish and bool(self.cfg["llm"].get("skip_when_cold", True)),
            )
            if cold:
                out = llm.LLMResult(text, False, 0.0, "cold: model not loaded")
            elif _breaker_open(self.llm):  # /api/ps itself just stalled
                out = llm.LLMResult(text, False, (time.perf_counter() - t_llm) * 1000, "stalled: no answer to /api/ps")
            elif polish:
                out = self.llm.polish(text)
            elif whole_speech:
                out = self.llm.cleanup_long(text, level, started=t_llm)
            else:
                out = self.llm.cleanup(text, level, started=t_llm)
            ms_llm, used = out.ms, out.used
            if out.used:
                try:
                    text = cleanup.post_llm(out.text, ccfg, text)
                except Exception as e:  # noqa: BLE001
                    log.error("the rules after the model failed (%s); its text is not used", type(e).__name__)
            else:
                log.info("LLM not used (%s); the text keeps what the rules made of it", out.reason)
                if llm.looks_unreachable(out.reason):
                    # Ollama went away mid-session (crash, sign-out, service restart): stop
                    # pretending it is there and let the monitor watch for its return
                    self.llm_mon.mark_down(out.reason)
        if text and not cr.snippet_fired:
            t = time.perf_counter()
            res.plain = text
            try:
                text, _ = cleanup.finish(text, ccfg, app=app_title, line_breaks=line_breaks, phone=phone)
            except Exception as e:  # noqa: BLE001
                log.error("the layout rules failed (%s); the text stays in one piece", type(e).__name__)
            ms_rules += (time.perf_counter() - t) * 1000

        res.text, res.llm_used = text, used
        res.timings.update(asr_ms=ms_asr, rules_ms=ms_rules, llm_ms=ms_llm, total_ms=(time.perf_counter() - t0) * 1000)
        if not text:
            res.empty, res.reason = True, "cleaned away"
        return res

    def _speech_to_text(self, audio, ahead: Ahead | None) -> tuple[str, float]:
        """(text, milliseconds). If the engine fails it is loaded again, and the same audio is
        transcribed again: the CUDA context dies when the PC wakes from sleep or the display driver
        resets ("CUDA failure 999"), and nothing works until the model is reloaded."""
        t = time.perf_counter()
        recording = self._ahead
        if recording is not None and recording is not ahead:
            recording.make_way()
        if ahead is None or not ahead.transcribes:
            prepared = self.recorder.prepare(audio)
            again = lambda: self._transcribe(prepared)  # noqa: E731
        else:
            prepared, again = audio, lambda: ahead.finish(audio)
        engine = self.engine
        try:
            raw = again()
        except Exception as e:
            return self._recover_engine_and_retry(prepared, e, again, engine)
        return raw, (time.perf_counter() - t) * 1000

    def _tell_waiting(self) -> None:
        self.tray.notify("Still working on your last dictation. Nothing is lost.", "LocalFlow")

    def _process(self, audio, polish: bool = False, from_handsfree: bool = False, ahead: Ahead | None = None) -> None:
        t_release = time.perf_counter()
        ok, why = self.recorder.is_usable(audio)
        if not ok:
            log.info("clip dropped: %s", why)
            if ahead is not None:
                ahead.cancel()
            if not self.handsfree:
                self._set_worker_state("idle")
            return
        if not self.handsfree:
            self._set_worker_state("processing")
        title = inject.foreground_window_title()
        icfg = self.cfg["inject"]
        # `polish` is False (normal), True (polish hotkey) or a level name: a whole hands-free
        # speech, cleaned at cleanup.handsfree_level in sentence-aligned segments.
        if isinstance(polish, str):
            mode, level_override = "handsfree", polish
        elif polish:
            mode, level_override = ("polish", None) if self._polish_model(tell=True) else ("ptt", "none")
        else:
            mode, level_override = "ptt", None
        try:
            res = self.run_pipeline(audio, mode=mode, level_override=level_override, app_title=title,
                                    line_breaks=self._takes_line_breaks(self._insert_method()),
                                    ahead=ahead, tell=True)
        except ASRError:
            log.exception("ASR failed")
            self._after_state(ok=False)
            sounds.play("error", self._volume())
            return
        if res.empty:
            if res.reason == NOT_UNDERSTOOD:
                log.warning("%.1fs audio: somebody spoke, but the speech engine wrote nothing", res.audio_s)
                sounds.play("error", self._volume())
                self.tray.notify("That could not be understood, so nothing was typed. Please say it again.", "LocalFlow")
                self._after_state(ok=False)
            elif res.reason.startswith("silence"):
                log.debug("empty transcription (%s): %r", why, res.raw)
                if self.handsfree:
                    self.set_state("handsfree")
                else:
                    self._set_worker_state("idle")
            else:
                log.info("nothing to paste after cleanup (raw=%r)", res.raw)
                self._after_state()
            return
        text, raw, level, used = res.text, res.raw, res.level, res.llm_used
        ms_asr, ms_rules, ms_llm = res.timings["asr_ms"], res.timings["rules_ms"], res.timings["llm_ms"]

        method = self._insert_method()
        self._last_result = (text, res.plain or text)
        if self.stuck:  # the user has long gone on to something else: nothing is typed there
            log.warning("a dictation that was stuck has ended after all; it can be pasted")
            self.tray.notify("Your dictation is ready after all. Shift+Alt+Z pastes it.", "LocalFlow")
            self._after_state()
            return
        trailing = bool(icfg.get("handsfree_trailing_space", True)) if from_handsfree else bool(icfg.get("trailing_space", False))
        lead = self._joint(text, method)
        t = time.perf_counter()
        pasted = inject.inject(
            text,
            lead=lead,
            press_enter=res.press_enter,  # only ever pressed when the user literally said "press enter"
            method=method,
            restore_ms=int(icfg.get("restore_clipboard_ms", 150)),
            trailing_space=trailing,
            enter_delay_ms=int(icfg.get("enter_delay_ms", 150)),
            scancode_delay_ms=int(icfg.get("scancode_delay_ms", 12)),
            scancode_newlines=bool(icfg.get("scancode_newlines", False)),
            scancode_max_chars=int(icfg.get("scancode_max_chars", 500)),
        )
        ms_inject = (time.perf_counter() - t) * 1000
        self._remember_place(text + " " * trailing if pasted and not res.press_enter else "")
        total = (time.perf_counter() - t_release) * 1000

        self.history.append(
            raw, text, ms_asr, ms_llm, ms_rules=round(ms_rules, 2), ms_total=round(total, 1),
            level=level, llm_used=used, press_enter=res.press_enter, handsfree=from_handsfree,
            app=title[:80], audio_s=round(len(audio) / self.recorder.sr, 2),
        )
        log.info(
            "%.1fs audio | asr %.0f ms | rules %.1f ms | llm %.0f ms (%s, %s) | inject %.0f ms (%s) | total %.0f ms | %r",
            len(audio) / self.recorder.sr, ms_asr, ms_rules, ms_llm, level, "used" if used else "skipped",
            ms_inject, method, total, text if self.debug else text[:60],
        )
        if not pasted:
            self.tray.notify("Paste failed — the text is on your clipboard (Ctrl+V).")
        elif method == "scancode" and 0 < int(icfg.get("scancode_max_chars", 500)) < len(text.strip()):
            self.tray.notify("Only the first part was typed here: long texts are cut in full-screen programs. "
                             "To get all of it, go to another window and paste the last text again.")
        self._after_state(ok=pasted)

    # ------------------------------------------------------------------ phone API
    def note_last_insert(self, app: str, last_insert: str | None) -> None:
        """Track how the phone delivered its previous result (docs/API.md `last_insert`).

        A run of clipboard fallbacks from one app means the phone keyboard could not type into
        it; every 5th in a row is a WARNING naming the app, so a regression in phone typing
        shows up in the desktop log instead of only on the phone.
        """
        if not last_insert:
            return
        app = app or "phone"
        streak = self.__dict__.setdefault("_insert_streak", {})
        if last_insert in CLIPBOARD_FALLBACKS:
            n = streak.get(app, 0) + 1
            streak[app] = n
            if n % CLIPBOARD_WARN_EVERY == 0:
                log.warning("phone typing into %s fell back to the clipboard %d times in a row "
                            "(last: %s); the keyboard may not be able to type into this app", app, n, last_insert)
        elif last_insert in ("commit", "settext"):
            streak.pop(app, None)
        # "none" (nothing was delivered) and unknown values neither extend nor break the run

    def dictate_remote(self, audio, mode: str, level: str | None, app: str,
                       last_insert: str | None = None, one_line: bool = False) -> PipelineResult:
        """Server entry point (called under self._pipe_lock by the server): pipeline + history + log.

        `last_insert` is the phone's report of how it delivered the PREVIOUS result; it is logged
        next to this dictation and stored in its history record as `prev_insert`. `one_line`: the
        phone's field takes a single line, so nothing is laid out.
        """
        self._stop_awake()
        if level and level != "none":
            self.probe_llm_async()  # this request asks for the model, whatever the setting is
        self.note_last_insert(app, last_insert)
        prev = f" | prev insert: {last_insert}" if last_insert else ""
        res = self.run_pipeline(audio, mode=mode, level_override=level, app_title=app, phone=True,
                                line_breaks=not one_line)
        if res.empty:
            log.info("phone %s (%s): %s%s", app, mode, res.reason, prev)
            res.raw = ""  # contract: raw is empty alongside text when nothing was said
            return res
        t = res.timings
        extra = {"prev_insert": last_insert} if last_insert else {}
        self.history.append(
            res.raw, res.text, t["asr_ms"], t["llm_ms"], ms_rules=round(t["rules_ms"], 2), ms_total=round(t["total_ms"], 1),
            level=res.level, llm_used=res.llm_used, press_enter=res.press_enter, handsfree=(mode == "handsfree"),
            app=app[:80], audio_s=res.audio_s, **extra,
        )
        log.info(
            "%.1fs audio | asr %.0f ms | rules %.1f ms | llm %.0f ms (%s, %s) | phone %s (%s)%s | total %.0f ms | %r",
            res.audio_s, t["asr_ms"], t["rules_ms"], t["llm_ms"], res.level, "used" if res.llm_used else "skipped",
            app, mode, prev, t["total_ms"], res.text if self.debug else res.text[:60],
        )
        return res

    def server_status(self, probe: bool = True) -> dict:
        # /v1/health and the status page both land here: re-probe so a phone asking "is the PC
        # ok?" gets today's answer, not the answer from whenever LocalFlow started.
        # /v1/dictate passes probe=False: there the probe runs in the background, because a
        # synchronous one against a dead or hung Ollama cost the phone up to 1.8 s per request
        # before transcription even started.
        in_use = self._llm_in_use()  # with the built-in rules only, Ollama is left alone
        if in_use and probe:
            self.llm_mon.check()
        elif in_use:
            self.probe_llm_async()
        restarting = bool(getattr(self, "restarting", False))
        return {
            "version": __version__,
            "engine": getattr(self.engine, "name", self.cfg["asr"].get("engine", "")),
            "gpu": bool(self.engine is not None and self.engine.on_gpu()),
            "llm": self.llm.model if in_use else "",
            "llm_ok": in_use and self.llm_ok,
            "ready": self.ready and not restarting,
            "paused": self.paused,
            # empty unless the speech engine failed to load: the phone (and /v1/health) then get
            # a reason instead of an unexplained ready:false forever
            "error": "LocalFlow is restarting; try again in a few seconds" if restarting else self.load_error,
        }

    def _ensure_token(self) -> str:
        scfg = self.cfg["server"]
        if not scfg.get("token"):
            scfg["token"] = secrets.token_urlsafe(24)  # 32 chars
            self.save_cfg()
            log.info("phone API token created and saved to %s", self.cfg_path.name)
        return scfg["token"]

    def start_server(self) -> None:
        """Start the phone API thread (idempotent). Never blocks: tailscale setup runs in the background."""
        if self.server is not None:
            return
        from .server import DictationServer

        scfg = self.cfg["server"]
        self._ensure_token()
        try:
            self.server = DictationServer(
                scfg, pipeline=self.dictate_remote, status=self.server_status, warm=self.warm_remote,
                quick_status=lambda: self.server_status(probe=False),
                lock=self._pipe_lock,
                max_seconds=float(self.cfg["audio"].get("max_seconds", 1200)),
            )
            self.server.start()
        except Exception as e:
            log.error("phone API failed to start on %s:%s: %s", scfg.get("bind"), scfg.get("port"), e)
            self.server = None
            self.tray.notify(f"Phone access could not start: {e}", "LocalFlow")

    def warm_remote(self) -> dict:
        """The phone started recording: reload the cleanup model in the background if it was
        unloaded after idling, exactly as the desktop does on hotkey key-down."""
        loaded = True
        self._keep_awake()
        in_use = self._llm_in_use()
        if in_use:
            self.llm_mon.check()
        if self.llm is not None and in_use and self.llm_ok:
            try:
                level = self.cfg["cleanup"].get("handsfree_level", "none")
                resident = self.llm.is_loaded()  # ask Ollama; the idle timer can be wrong
                loaded = bool(resident) if resident is not None else not self.llm.needs_warm()
                if not loaded:
                    self.llm.warm_now(level=level)
                else:
                    self.llm.warm_if_idle(level=level)
            except Exception as e:  # noqa: BLE001
                log.debug("warm_remote: %s", e)
        return {"llm_loaded": loaded}

    def stop_server(self) -> None:
        srv, self.server = self.server, None
        if srv is not None:
            srv.stop()

    def toggle_server(self) -> None:
        on = not self.cfg["server"].get("enabled", False)
        self.cfg["server"]["enabled"] = on
        self.save_cfg()
        log.info("phone access -> %s", "on" if on else "off")
        if on:
            self.start_server()
        else:
            self.stop_server()

    def phone_setup(self) -> None:
        """Small dialog with the URL, the token and a "Copy setup line" button (URL|TOKEN)."""
        token = self._ensure_token()
        enabled = bool(self.cfg["server"].get("enabled", False))
        port = int(self.cfg["server"].get("port", 8770))
        url = (self.server.public_url if self.server else None) or ""
        if not url:
            from .server import tailscale_available, tailscale_dnsname

            name = tailscale_dnsname() if tailscale_available() else None
            url = f"http://{name}" if name else f"http://127.0.0.1:{port}"
        note = "" if enabled else 'Phone access is OFF: tick "Enable phone access" in the menu first.'

        def _dialog():
            try:
                import tkinter as tk
                from tkinter import ttk
            except Exception as e:
                log.error("tkinter unavailable for the phone setup dialog: %s", e)
                self.tray.notify(f"{note}\nURL: {url}\nToken: {token}", "LocalFlow phone setup")
                return
            root = tk.Tk()
            root.title("LocalFlow — Phone setup")
            root.attributes("-topmost", True)
            root.resizable(False, False)
            frm = ttk.Frame(root, padding=14)
            frm.grid()
            if note:
                ttk.Label(frm, text=note, foreground="#b45309", wraplength=420).grid(column=0, row=0, columnspan=2, sticky="w", pady=(0, 8))
            ttk.Label(frm, text="URL").grid(column=0, row=1, sticky="w", padx=(0, 8))
            e1 = ttk.Entry(frm, width=52)
            e1.insert(0, url)
            e1.configure(state="readonly")
            e1.grid(column=1, row=1, sticky="w", pady=2)
            ttk.Label(frm, text="Token").grid(column=0, row=2, sticky="w", padx=(0, 8))
            e2 = ttk.Entry(frm, width=52)
            e2.insert(0, token)
            e2.configure(state="readonly")
            e2.grid(column=1, row=2, sticky="w", pady=2)
            status = ttk.Label(frm, text="Paste the setup line into the phone app. Health check: URL + /v1/health", wraplength=420)
            status.grid(column=0, row=3, columnspan=2, sticky="w", pady=(8, 4))

            def copy():
                line = f"{url}|{token}"
                try:
                    import pyperclip

                    pyperclip.copy(line)
                except Exception:
                    root.clipboard_clear()
                    root.clipboard_append(line)
                    root.update()
                status.configure(text="Copied  URL|TOKEN  to the clipboard.")

            btns = ttk.Frame(frm)
            btns.grid(column=0, row=4, columnspan=2, sticky="e")
            ttk.Button(btns, text="Copy setup line", command=copy).grid(column=0, row=0, padx=(0, 6))
            ttk.Button(btns, text="Close", command=root.destroy).grid(column=1, row=0)
            root.eval("tk::PlaceWindow . center")
            root.mainloop()

        threading.Thread(target=_dialog, name="phone-setup", daemon=True).start()

    # ------------------------------------------------------------------ shutdown
    def _recover_engine_and_retry(self, prepared, first_error: Exception, again=None,
                                  failed=None) -> tuple[str, float]:
        """Reload the speech engine after a runtime failure and transcribe the same audio again. If the
        card is of no use any more, the processor does it. `failed` is the engine it happened with."""
        again = again or (lambda: self._transcribe(prepared))
        # its frames hold the broken engine: two models at once, on a card that may be nearly full,
        # made a reload take minutes
        first_error.__traceback__ = first_error.__context__ = None
        log.warning("ASR failed (%s); reloading the speech engine and retrying this dictation",
                    str(first_error).splitlines()[0][:160])
        try:
            self._set_worker_state("loading")
        except Exception:  # noqa: BLE001
            pass
        try:
            t = time.perf_counter()
            self.replace_engine(failed=failed)
            # no separate warmup: the retry below is the first run anyway, and the user is waiting
            reload_ms = (time.perf_counter() - t) * 1000
            t = time.perf_counter()
            raw = again()
            ms_asr = (time.perf_counter() - t) * 1000
        except Exception as e2:
            log.error("ASR still failing after an engine reload: %s", str(e2).splitlines()[0][:200])
            e2.__traceback__ = e2.__context__ = None
            try:
                return self._transcribe_on_cpu(prepared)
            except Exception as e3:  # noqa: BLE001
                log.error("transcribing on the processor failed too: %s", str(e3).splitlines()[0][:200] if str(e3) else type(e3).__name__)
            saved = self._save_failed_audio(prepared)
            self._notify_failed("The speech engine could not recover. Right-click the dot and choose Restart LocalFlow.", saved)
            raise ASRError(str(e2)) from first_error
        log.info("speech engine reloaded in %.0f ms (GPU=%s); the dictation was recovered",
                 reload_ms, self.engine.on_gpu())
        return raw, ms_asr

    def _transcribe_on_cpu(self, prepared) -> tuple[str, float]:
        """This one dictation, with a model that is loaded for it and forgotten again."""
        t = time.perf_counter()
        engine = create_engine(self.cfg, cpu_only=True)
        engine.load()
        text = Stitcher(engine.transcribe).finish(prepared) if engine.in_pieces else engine.transcribe(prepared)
        ms = (time.perf_counter() - t) * 1000
        log.warning("transcribed on the processor in %.0f ms, because the graphics card failed", ms)
        return text, ms

    def _notify_failed(self, what: str, saved: str) -> None:
        try:
            self.tray.notify(what + (f" The recording was saved to {saved}." if saved else ""), "LocalFlow")
        except Exception:  # noqa: BLE001
            pass

    def _save_failed_audio(self, audio) -> str:
        """Keep a recording that could not be turned into text (failed_audio/*.wav), so an
        utterance is never simply gone. Returns the path, or "" if it could not be written."""
        try:
            import wave

            import numpy as np

            d = FAILED_AUDIO_DIR
            d.mkdir(parents=True, exist_ok=True)
            p = d / f"{dt.datetime.now():%Y%m%d-%H%M%S-%f}.wav"
            sr = int(getattr(getattr(self, "recorder", None), "sr", 16000))
            with wave.open(str(p), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes((np.clip(np.asarray(audio, dtype=np.float32), -1, 1) * 32767).astype("<i2").tobytes())
            log.warning("the recording that could not be transcribed was saved to %s", p)
            return str(p)
        except Exception:  # noqa: BLE001
            log.warning("could not save the failed recording", exc_info=True)
            return ""

    def _finish_in_flight(self, timeout: float = 8.0) -> bool:
        """Let the dictation in progress finish before the process goes away.

        New phone requests get a 503 ("restarting") at once; queued desktop utterances and the
        one in progress are finished and delivered before the restart proceeds. Bounded, so a
        wedged pipeline cannot block a restart. Returns True if drained.
        """
        self.restarting = True
        deadline = time.monotonic() + timeout
        q = getattr(self, "_queue", None)
        while q is not None and q.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)
        got = self._pipe_lock.acquire(timeout=max(0.0, deadline - time.monotonic()))
        if got:
            self._pipe_lock.release()
            time.sleep(0.2)  # the phone handler writes its response just after the lock is released
            log.info("restart: no dictation in flight")
        else:
            log.warning("restart: a dictation was still running after %.0f s; restarting anyway", timeout)
        return got

    def restart(self) -> None:
        """Start a fresh copy and get this one out of the way, even if it is wedged.

        A detached helper waits for this process to exit, kills it if it has not gone within a
        few seconds (a stuck worker thread must not be able to block a restart), then launches
        LocalFlow again. We then try a normal quit, with a hard exit as the backstop.
        """
        log.info("restart requested from the menu")
        self._finish_in_flight()
        if self.calls is not None:
            self.calls.shutdown()  # before the hard exit below can cut it off
        self.notes_setup.cancel(1.0)
        pid = os.getpid()
        repo = str(config.PROJECT_DIR)
        pyw = str(Path(sys.executable).with_name("pythonw.exe"))
        if not Path(pyw).exists():
            pyw = sys.executable
        ps = (
            f"$p={pid}; Wait-Process -Id $p -Timeout 6 -ErrorAction SilentlyContinue; "
            f"Stop-Process -Id $p -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 700; "
            f"Start-Process -FilePath '{pyw}' -ArgumentList '-m','localflow' -WorkingDirectory '{repo}'"
        )
        try:
            flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED | NEW_PROCESS_GROUP | NO_WINDOW
            subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                cwd=repo, creationflags=flags, close_fds=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:  # noqa: BLE001
            log.error("could not start the restart helper: %s", e)
            self.tray.notify(f"Restart failed: {e}", "LocalFlow")
            return
        # If the graceful quit hangs on whatever froze the app, leave anyway; the helper is waiting.
        t = threading.Timer(3.0, lambda: os._exit(0))
        t.daemon = True
        t.start()
        self.quit()

    def quit(self) -> None:
        log.info("quitting")
        try:
            self.llm_mon.stop()
            self.fullscreen.stop()
            self.hotkeys.stop()
            self.recorder.close()
            if self.calls is not None:
                self.calls.shutdown()
            self.notes_setup.cancel(1.0)
            self.pill.stop()
            srv, self.server = self.server, None
            if srv is not None:
                srv.stop(remove_tailscale=False)  # the mapping is harmless while the app is down
        finally:
            self.tray.stop()

    def run(self) -> None:
        self.pill.start()
        if self.cfg["server"].get("enabled", False):
            self.start_server()  # answers 503 until load_models sets ready
        self.tray.run(setup=self.load_models)


# Held for the life of the process: releasing the handle would let a second instance start.
_SINGLETON_HANDLE = None
MUTEX_NAME = "Local\\LocalFlowSingleton"


def already_running() -> bool:
    """True when another LocalFlow is live in this Windows session.

    A named mutex, not a lock file: Windows destroys it when the owning process dies, so a
    crash or a sign-out can never leave a stale lock that blocks the next start (exactly the
    situation the autostart task exists for).
    """
    global _SINGLETON_HANDLE
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        err = kernel32.GetLastError()
        if not handle:
            return False  # cannot tell; better to run than to refuse to start
        _SINGLETON_HANDLE = handle
        return err == 183  # ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001
        return False


def _notify_already_running() -> None:
    """A message box, since a second instance has no tray icon of its own to pop a balloon from.

    MessageBoxTimeoutW so an unattended start (the logon task firing next to a running app)
    cannot leave a modal dialog waiting for a click forever.
    """
    if sys.platform != "win32":
        return
    text = ("LocalFlow is already running.\n\nLook for the dot near the bottom of the screen, "
            "or the tray icon.")
    try:
        import ctypes

        user32 = ctypes.windll.user32
        flags = 0x40 | 0x10000  # MB_ICONINFORMATION | MB_SETFOREGROUND
        try:
            user32.MessageBoxTimeoutW(None, text, "LocalFlow", flags, 0, 8000)
        except AttributeError:
            user32.MessageBoxW(None, text, "LocalFlow", flags)
    except Exception:  # noqa: BLE001
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="localflow", description="Local push-to-talk dictation for Windows.")
    ap.add_argument("--debug", action="store_true", help="verbose logging in a console")
    ap.add_argument("--config", default=None, help="path to config.yaml")
    ap.add_argument("--version", action="version", version=f"LocalFlow {__version__}")
    ap.add_argument(
        "--verbose", action="store_true",
        help="with --doctor: include audio device names and full paths (not for public pastes)",
    )
    ap.add_argument(
        "--doctor", action="store_true",
        help="print an environment diagnostic report (paste this into bug reports) and exit",
    )
    ap.add_argument(
        "--transcribe", metavar="FILE", default=None,
        help="transcribe an audio or video file to a .txt next to it, and exit",
    )
    ap.add_argument(
        "--explorer-menu", choices=("on", "off", "status"), default=None,
        help="add or remove the Explorer right-click entry, and exit",
    )
    args = ap.parse_args(argv)

    if args.transcribe is not None:
        from .filetranscribe import run as transcribe_run

        return transcribe_run(args.transcribe, config_path=args.config)

    if args.explorer_menu:
        return explorer_menu.main(args.explorer_menu)

    if args.doctor:
        from .doctor import main as doctor_main

        return doctor_main(verbose=args.verbose)

    cfg_path = Path(args.config) if args.config else config.CONFIG_PATH
    cfg = config.load(cfg_path)
    if args.debug:
        cfg["debug"] = True
    setup_logging(bool(cfg.get("debug")))
    log.info("LocalFlow %s starting (Python %s, config %s)", __version__, platform.python_version(), cfg_path)

    if already_running():
        # A second tray icon means a second hotkey listener and a second dot: every keystroke
        # would be grabbed twice. Say so and leave the running instance alone.
        log.warning("LocalFlow is already running (single-instance guard); this second instance is exiting")
        _notify_already_running()
        return 0

    history = cfg.get("history") or {}
    notice = oldconfig.settle(cfg, cfg_path, config.resolve_path(history.get("path") or "history.jsonl"), LOG_PATH)
    app = App(cfg, cfg_path)
    app.startup_notice = notice
    try:
        app.run()
    except KeyboardInterrupt:
        app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
