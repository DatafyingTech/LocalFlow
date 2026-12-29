"""Call mode: records the speakers and the microphone, shows live captions and saves a transcript.

One thread per call reads the devices, cuts the audio into segments and, when the call ends, waits
for the last text and writes the file. `callasr.Decoder` turns segments into text on its own thread.
Audio stays in memory, and call text never goes to the log or a notification.
"""
from __future__ import annotations

import collections
import datetime as dt
import logging
import re
import statistics
import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pyperclip

from . import callaudio, callecho, callname, callnotes, calltranscript, cleanup, jargon, wasapi
from .callasr import CallEngine, Decoder
from .callaudio import RATE, Segment, Source
from .openfile import open_text

log = logging.getLogger("localflow.call")

POLL_S = 0.05
RESCAN_S = 2.0  # how often the list of devices is checked
SETTLE_S = 0.2  # a device that sent nothing for this long is playing nothing
STATUS_S = 0.25
ASLEEP_S = 5.0  # a longer gap between two polls means the computer slept
END_AFTER_SLEEP_S = 120.0
BEHIND_S = 10.0  # finished speech waiting longer than this is mentioned
SOUND = -3.0  # loudness (log10) that counts as something playing
SAVE_RETRY_S = 5.0


# ---------------------------------------------------------------- devices
class Devices:
    """The microphone and every output, kept open while devices come and go."""

    def __init__(self, mic: str = "", speaker: str = "", clock: Callable[[], float] = time.perf_counter):
        self._mic, self._speaker, self._clock = mic.lower(), speaker.lower(), clock
        self._open: dict[tuple[str, str], wasapi.Capture] = {}  # (kind, endpoint id)
        self._ids: dict[str, str] = {}  # endpoint id -> source id
        self._failed: set[str] = set()
        self._scan_at = 0.0
        self._started = False
        self.opened = 0
        self.has_mic = False

    def read(self) -> list[tuple[str, str, list | None]]:
        """(kind, source id, packets) per device; None in place of packets when it was lost."""
        if not self._started:
            wasapi.co_init()
            self._started = True
        if self._clock() >= self._scan_at:
            self._scan()
        out = []
        for key, capture in list(self._open.items()):
            try:
                out.append((key[0], self._source_id(key), capture.read()))
            except wasapi.WasapiError as e:
                log.info("an audio device was lost (0x%08X)", e.hresult)
                self._drop(key)
                self._scan_at = 0.0
                out.append((key[0], self._source_id(key), None))
        return out

    def reopen(self) -> None:
        self.close()
        self._scan_at = 0.0

    def close(self) -> None:
        for key in list(self._open):
            self._drop(key)

    def _drop(self, key: tuple[str, str]) -> None:
        self._open.pop(key).close()

    def _source_id(self, key: tuple[str, str]) -> str:
        return "mic" if key[0] == "me" else self._ids.setdefault(key[1], f"out{len(self._ids) + 1}")

    def _scan(self) -> None:
        self._scan_at = self._clock() + RESCAN_S
        try:
            outputs = wasapi.outputs()
            named = [e for e in outputs if self._speaker and self._speaker in e.name.lower()]
            wanted = [("caller", e.id) for e in named or outputs]
        except wasapi.WasapiError as e:
            log.info("the outputs cannot be listed right now (0x%08X)", e.hresult)
            wanted = [key for key in self._open if key[0] == "caller"]
        try:
            mic = self._find_mic()
            wanted += [("me", mic.id)] if mic else []
        except wasapi.WasapiError as e:
            log.info("the microphone cannot be found right now (0x%08X)", e.hresult)
            wanted += [key for key in self._open if key[0] == "me"]
        for key in set(self._open) - set(wanted):
            self._drop(key)
        for key in wanted:
            if key in self._open:
                continue
            try:
                self._open[key] = wasapi.Capture(key[1], loopback=key[0] == "caller")
                self.opened += 1
                self._failed.discard(key[1])
            except wasapi.WasapiError as e:
                if key[1] not in self._failed:
                    self._failed.add(key[1])
                    log.info("one audio device cannot be opened (0x%08X)", e.hresult)
        self.has_mic = any(kind == "me" for kind, _ in self._open)

    def _find_mic(self) -> wasapi.Endpoint | None:
        if self._mic:
            named = next((e for e in wasapi.inputs() if self._mic in e.name.lower()), None)
            if named:
                return named
        return wasapi.default_input()


# ---------------------------------------------------------------- one call
class Call:
    def __init__(self, manager: "CallManager"):
        self._m = manager
        cfg = manager.cfg["call"]
        self._clock = manager.clock
        self.t_start = self._clock()
        self._names = {"me": str(cfg["my_name"]), "caller": str(cfg["caller_name"])}
        self._transcript = calltranscript.Transcript(
            calltranscript.folders(manager.cfg), self._names["me"], self._names["caller"], dt.datetime.now())
        self._devices = manager.open_devices()
        self._detect: callaudio.Detector | None = None
        self._auto_stop_s = float(cfg.get("auto_stop_min") or 0) * 60
        self._segmenting = {"end_silence_ms": cfg["end_silence_ms"], "max_segment_s": cfg["max_segment_s"]}
        self._audio_lock = threading.Lock()  # guards the sources
        self._sources: dict[str, Source] = {}
        self._held: list[Segment] = []  # finished, but not with the decoder yet (_queue)
        self._text_lock = threading.Lock()  # guards everything below
        self._lines: collections.deque[tuple[str, float, float, str]] = collections.deque(maxlen=50)
        self._live: dict[str, tuple[str, float, str]] = {}  # segment id -> (source id, start, text)
        self._closed: collections.deque[str] = collections.deque(maxlen=200)  # segment ids done with
        self._pending: dict[str, Segment] = {}  # by id: those not decoded yet
        self._given_up = collections.Counter()  # (side, reason, live text was used) -> seconds
        self._decoded = threading.Condition(self._text_lock)
        self._engine_down = False
        self._stop = threading.Event()
        self._hurry = threading.Event()
        self.reason = ""
        self.unsaved = ""  # the transcript, while it cannot be written to disk
        self.stats = collections.Counter()
        self._delays: list[float] = []
        self.thread = threading.Thread(target=self._run, name="call", daemon=True)

    # -------------------------------------------------------------- from the manager
    def stop(self, reason: str = "") -> None:
        self.reason = self.reason or reason
        self._stop.set()

    def hurry(self) -> None:
        """Save now, without waiting for speech that is not decoded yet."""
        self._hurry.set()
        with self._decoded:
            self._decoded.notify_all()

    # -------------------------------------------------------------- the call's thread
    def _run(self) -> None:
        try:
            t_end = self._record()
        except Exception as e:  # whatever was captured so far still has to be saved
            log.error("call recording stopped by an error: %s", type(e).__name__, exc_info=self._m.debug)
            t_end = self._now()
            self.reason = "The call transcript stopped because of an audio error."
        try:
            self._m._recording_ended(self)
            self._devices.close()
            with self._audio_lock:
                closed = [seg for src in self._sources.values() for seg in src.close()]
            self._queue(closed)
            self._finish(t_end)
        except Exception as e:
            log.error("finishing the call failed: %s", type(e).__name__)
            self._m._finished(self, None, "Not saved yet. LocalFlow will try again when it next starts."
                              if self._transcript.restorable() else "It could not be saved.")

    def _now(self) -> float:
        return self._clock() - self.t_start

    def _record(self) -> float:
        """Read the devices until the call ends. Returns the time it ended."""
        self._devices.read()  # opens them, so nothing is missed while the detector loads
        self._detect = self._m.detector()
        last = active = self._now()
        status_at = 0.0
        while not self._stop.is_set():
            now = self._now()
            asleep, last = now - last, now
            if asleep >= END_AFTER_SLEEP_S:
                self.reason = "The computer went to sleep, so the call transcript was ended and saved."
                return now - asleep
            if asleep > ASLEEP_S:
                self._devices.reopen()
                self._note(now - asleep, f"Computer was asleep for {_length(asleep)}")
            closed, sound = self._poll(now)
            self._queue(closed)
            if sound:
                active = now
            elif self._auto_stop_s and now - active > self._auto_stop_s:
                self.reason = f"Nothing was heard for {_length(now - active)}, so the call transcript was ended and saved."
                return active
            if now >= status_at:
                status_at = now + STATUS_S
                self._show_status(now)
            self._stop.wait(POLL_S)
        return self._now()

    def _poll(self, now: float) -> tuple[list[Segment], bool]:
        """One round over the devices: finished segments, and whether anything was heard."""
        closed: list[Segment] = []
        packets = self._devices.read()
        with self._audio_lock:
            for kind, source_id, got in packets:
                src = self._sources.get(source_id)
                if src is None:
                    src = self._sources[source_id] = Source(kind, source_id, self._detect, **self._segmenting)
                if got is None:
                    closed += src.close()
                for t, _flags, samples in got or []:
                    closed += src.add(t / 1e7 - self.t_start, samples)
            for src in self._sources.values():
                closed += src.fill_silence(now - SETTLE_S)
            sound = any(src.open_segment_id() for src in self._sources.values()) or any(
                src.loudness(now - 1, now).max() > SOUND for src in self._sources.values() if src.kind == "caller")
        return closed, sound

    def _queue(self, closed: list[Segment]) -> None:
        """Hand finished segments to the decoder. One that sounded like echo is judged by what the caller
        said, so it waits until the caller's segment is finished too."""
        for seg in closed:
            if seg.noise:
                self._forget(seg.id)
                continue
            with self._audio_lock:
                src = self._sources[seg.source_id]
                seg.echo = callecho.score(src, self._rivals(src), seg.t0, seg.t1)
            self.stats["segments"] += 1
            with self._text_lock:
                self._pending[seg.id] = seg
            self._held.append(seg)
        with self._audio_lock:
            early = [seg for seg in self._held if seg.echo >= callecho.SUSPECT and any(
                src.speaking_before(seg.t1) for src in self._rivals(self._sources[seg.source_id]))]
        ready = [seg for seg in self._held if seg not in early]
        self._held = early
        for seg in sorted(ready, key=lambda seg: seg.echo >= callecho.SUSPECT):
            self._m.decoder.put(self, seg)

    def _rivals(self, src: Source) -> list[Source]:
        """Sources whose sound `src` may be repeating: the speakers for the microphone, and the
        outputs that were there first for another output playing the same thing."""
        callers = [s for s in self._sources.values() if s.kind == "caller"]
        return callers[: callers.index(src)] if src in callers else callers

    def _finish(self, t_end: float) -> None:
        self._m._show(self, "finishing")
        stuck = getattr(self._m.decoder.engine, "stuck", bool)
        with self._decoded:
            while self._pending and not self._hurry.is_set() and not stuck():
                self._decoded.wait(1.0)
            rest = list(self._pending.values())
        self._m.decoder.abandon(self)
        for seg in rest:
            self.give_up(seg, "LocalFlow was closed" if self._hurry.is_set() else "speech recognition did not answer")
        for (kind, why, shown), seconds in self._given_up.items():
            how = "is only in its live version" if shown else "was not transcribed"
            self._note(t_end, f"{_length(seconds)} of speech ({self._names[kind]}) {how}: {why}")
        while True:
            try:
                with self._text_lock:
                    path = self._transcript.finish(t_end, always=bool(self._given_up))
                break
            except OSError as e:
                if not self.unsaved:
                    log.warning("the call transcript cannot be written (%s)", type(e).__name__)
                    self.unsaved = self._transcript.text(t_end)
                    self._m._cannot_save(self)
                if self._hurry.wait(SAVE_RETRY_S):
                    raise
        self._log_numbers(t_end)
        if path and self._transcript.moved:
            self._m._notify(f"The folder for call transcripts could not be used, so this one was saved in {path.parent}")
        self._m._finished(self, path, "Saved" if path else "No speech was heard, so nothing was saved")

    # -------------------------------------------------------------- from the decoder
    def open_segments(self) -> list[tuple[str, str, float, np.ndarray]]:
        """What is being said right now, without what is only the caller's echo."""
        out, hidden = [], []
        with self._audio_lock:
            for src in self._sources.values():
                seg = src.open_segment()
                if seg is None:
                    continue
                rivals = self._rivals(src)
                measured = src.measured_until() - callecho.LATE_S
                if measured - seg[1] < callecho.MIN_COMPARE_S:
                    echo = any(r.open_segment_id() for r in rivals)  # too early to tell
                else:
                    echo = callecho.score(src, rivals, seg[1], measured) >= callecho.CERTAIN
                if echo:
                    hidden.append(seg[0])
                else:
                    out.append((seg[0], src.kind, seg[1], seg[2]))
        for seg_id in hidden:
            if seg_id in self._live:
                self._forget(seg_id, for_good=False)
        return out

    def live(self, seg_id: str, kind: str, t0: float, text: str) -> None:
        text = self._dictionary(text)
        with self._text_lock:
            if not text or seg_id in self._closed:
                return
            self._live[seg_id] = (seg_id.rpartition("-")[0], t0, text)
            self._transcript.live(kind, seg_id, t0, text)
            self.stats["live"] += 1
        self._m._show(self, "show", seg_id, kind, t0, text, True)

    def finished(self, seg: Segment, text: str, took: float) -> None:
        self.stats["decode_ms"] += round(took * 1000)
        self.stats["audio_ms"] += round(seg.audio.size / RATE * 1000)
        try:
            self._take(seg, self._dictionary(text))
        finally:  # a segment that is never marked done would keep the call from ending
            self._done(seg)

    def give_up(self, seg: Segment, why: str) -> None:
        """The segment will not be decoded. Its live text is kept if there is any."""
        with self._text_lock:
            if seg.id in self._closed:
                return  # decoded just now
            text = self._live.get(seg.id, ("", 0.0, ""))[2]
            if not callecho.certain(seg):
                self._given_up[seg.kind, why, bool(text)] += seg.audio.size / RATE
        self._take(seg, text)
        self._done(seg)

    def _take(self, seg: Segment, text: str) -> None:
        now = self._now()
        with self._audio_lock:
            rivals = {s.source_id for s in self._rivals(self._sources[seg.source_id])}
        with self._text_lock:
            said = [(a, b, t) for sid, a, b, t in self._lines if sid in rivals]
            said += [(a, now, t) for sid, a, t in self._live.values() if sid in rivals]
        own = callecho.own_words(seg, text, said) if re.search(r"\w", text) else ""
        if not own:
            self.stats["echo"] += bool(text)
            self._forget(seg.id)
        else:
            with self._text_lock:
                if seg.id in self._closed:
                    return  # given up while it was being decoded
                self._live.pop(seg.id, None)
                self._closed.append(seg.id)
                self._lines.append((seg.source_id, seg.t0, seg.t1, own))
                self._transcript.line(seg.kind, seg.id, seg.t0, seg.t1, own)
                self._delays.append(now - seg.t1)
            self._m._show(self, "show", seg.id, seg.kind, seg.t0, own, False)

    def engine_stopped(self, stopped: bool) -> None:
        if stopped and not self._engine_down:
            self._note(self._now(), "Speech recognition stopped here and is tried again every minute")
        self._engine_down = stopped

    # -------------------------------------------------------------- shared pieces
    def _done(self, seg: Segment) -> None:
        with self._decoded:
            self._pending.pop(seg.id, None)
            self._decoded.notify_all()

    def _dictionary(self, text: str) -> str:
        own = self._m.cfg["cleanup"].get("dictionary") or {}
        return cleanup.apply_dictionary(jargon.correct_jargon(text, own), own)

    def _forget(self, seg_id: str, for_good: bool = True) -> None:
        with self._text_lock:
            self._live.pop(seg_id, None)
            self._transcript.drop(seg_id)
            if for_good:
                self._closed.append(seg_id)
        self._m._show(self, "remove", seg_id)

    def _note(self, t: float, text: str) -> None:
        with self._text_lock:
            self._transcript.note(max(0.0, t), text)

    def _show_status(self, now: float) -> None:
        with self._text_lock:
            self._transcript.retry()
            problem = self._transcript.problem
        oldest = self._m.decoder.oldest_waiting(self)
        behind = now - oldest if oldest is not None else 0.0
        if problem:
            text = f"Not saving: {problem}"
        elif self._engine_down:
            text = "Speech engine stopped"
        elif not self._m.decoder.engine.ready():
            text = "Loading the speech engine"
        elif behind > BEHIND_S:
            text = f"Catching up ({behind:.0f} s)"
        elif not self._devices.has_mic:
            text = "No microphone"
        else:
            text = ""
        with self._audio_lock:
            levels: dict[str, bool] = {}
            for src in self._sources.values():
                levels[src.kind] = levels.get(src.kind, False) or bool(src.loudness(now - 0.6, now).max() > SOUND)
        self._m._show(self, "status", text, now, levels)

    def _log_numbers(self, t_end: float) -> None:
        """How the call went, in numbers: the only way to learn how fast somebody's PC is."""
        s, d = self.stats, self._delays
        log.info("call: %.0f s, %d segments, %d live updates, decode %.0f ms per s of audio, text after "
                 "%.1f s median / %.1f s worst, %d echo dropped, %d devices opened",
                 t_end, s["segments"], s["live"], s["decode_ms"] / max(1e-3, s["audio_ms"] / 1000),
                 statistics.median(d) if d else 0, max(d, default=0), s["echo"], self._devices.opened)


def _length(seconds: float) -> str:
    return f"{round(seconds / 60)} min" if seconds >= 60 else f"{round(seconds)} s"


# ---------------------------------------------------------------- all calls
class CallManager:
    """Starts and stops calls. `captions` is a captions.CaptionWindow, or anything with its methods."""

    def __init__(self, cfg: dict[str, Any], engine: CallEngine, *, captions: Any, notify: Callable[[str], None],
                 on_active: Callable[[bool], None], devices: Callable[[], Any] | None = None,
                 open_file: Callable[[str], None] | None = None, detector: Callable[[], Any] = callaudio.load_detector,
                 clock: Callable[[], float] = time.perf_counter,
                 name_model: Callable[[], tuple[Any, Any] | None] = lambda: None,
                 needed: Callable[[], bool] = lambda: False, notes_model: Any = None,
                 resting: Callable[[], bool] = lambda: False, on_notes: Callable[[], None] = lambda: None):
        """`name_model`: the language model that names transcripts, see callname.Namer. `needed`: somebody
        is dictating, so the computer has no time for that now. `notes_model`: a notesmodel.NotesModel, and
        `resting`: it must wait although nobody dictates. `on_notes`: `notes_state` is another now."""
        self.cfg, self.clock, self.detector = cfg, clock, detector
        self._namer = callname.Namer(str(cfg["call"]["my_name"]), str(cfg["call"]["caller_name"]), model=name_model,
                                     busy=lambda: self.busy or needed(), renamed=self._renamed)
        self._notes_model, self._on_notes = notes_model, on_notes
        self._notes = callnotes.Writer(cfg, notes_model, busy=lambda: self.busy or needed() or resting(), done=self._noted,
                                        rename=self._add_subject)
        self._notes_told: set[str] = set()
        self._unnamed: dict[Path, str] = {}  # transcripts that may still change their name -> why they get notes
        self._renames: dict[Path, Path] = {}
        self._opened: set[Path] = set()
        self.debug = bool(cfg.get("debug"))
        self.decoder = Decoder(engine, float(cfg["call"]["partial_interval_s"]))
        self.last_transcript: Path | None = None
        self.last_notes: Path | None = None  # those of `last_transcript`
        self.has_email = False  # and whether there is an e-mail among them
        self._captions, self._notify, self._on_active = captions, notify, on_active
        self._devices, self._open_file = devices, open_file
        self._needed = needed
        self._closing = False
        self._lock = threading.Lock()
        self._recording: Call | None = None
        self._shown: Call | None = None  # the call the caption window belongs to
        self._unfinished: list[Call] = []

    @property
    def active(self) -> bool:
        """A call is being recorded."""
        return self._recording is not None

    @property
    def busy(self) -> bool:
        """A call is being recorded, or its last text is still being decoded."""
        return any(not call.unsaved for call in self._unfinished)

    @property
    def unsaved(self) -> str:
        """The transcripts that cannot be written to disk. They are lost when the app closes."""
        return "\n".join(call.unsaved for call in self._unfinished if call.unsaved)

    def start(self) -> None:
        with self._lock:
            if self._recording is not None:
                return
            call = self._recording = self._shown = Call(self)
            self._unfinished.append(call)
            self._on_active(True)
        self._captions.begin()
        self.decoder.begin(call)
        call.thread.start()
        log.info("call transcript started")

    def stop(self, reason: str = "") -> None:
        call = self._recording
        if call is not None:
            call.stop(reason)

    def shutdown(self, timeout: float = 8.0) -> None:
        """Save every call before the app goes away. Speech not decoded in time becomes a note."""
        self._closing = True
        self._notes.close(0)
        self.stop()
        deadline = time.monotonic() + timeout
        calls = list(self._unfinished)
        for call in calls:
            call.thread.join(max(0.0, deadline - time.monotonic()))
        for call in calls:
            call.hurry()
            call.thread.join(2.0)
        self._notes.close()

    def recover(self) -> None:
        """Save the calls that were cut off when LocalFlow last closed."""
        where = calltranscript.folders(self.cfg)
        saved = [path for folder in where for path in calltranscript.recover(folder)]
        if self.last_transcript is None:
            self.last_transcript = calltranscript.latest(where)
            self.last_notes = callnotes.find(self.last_transcript) if self.last_transcript else None
            self.has_email = self.last_notes is not None and bool(callnotes.part(self.last_notes, callnotes.EMAIL))
        for path in saved:
            self._name(path, opens=False)
        if saved:
            log.info("recovered %d call transcript(s)", len(saved))
            self._notify("A call that was cut off has been saved. Hover over the dot to open the last transcript.")

    @property
    def captions_shown(self) -> bool:
        return self._captions.visible

    def toggle_captions(self) -> None:
        self._captions.toggle()

    def open_last(self) -> None:
        if self.last_transcript is not None and self.last_transcript.exists():
            self._opened.add(self.last_transcript)
            self._open(self.last_transcript)
        else:
            self._notify("There is no call transcript yet.")

    def open_folder(self) -> None:
        for where in calltranscript.folders(self.cfg):
            try:
                where.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                problem = e.strerror
                continue
            self._open(where)
            return
        self._notify(f"The transcripts folder cannot be opened: {problem}")

    def copy_unsaved(self) -> None:
        text = self.unsaved
        if not text:
            self._notify("The call transcript is saved.")
            return
        try:
            pyperclip.copy(text)
        except pyperclip.PyperclipException:
            self._notify("The clipboard is in use by another app. Try again.")

    # -------------------------------------------------------------- notes
    @property
    def notes_state(self) -> str:
        """"there", "writing" or "missing" for the last call, and "" when there was none."""
        with self._lock:  # a transcript may be getting another name right now
            if self.last_transcript is None:
                return ""
            soon = self._unnamed.get(self.last_transcript)
            coming = soon == "asked" or soon is not None and self._notes_wanted and self._notes_model.ready
            coming = coming or self.last_transcript in [self._renames.get(path, path) for path in self._notes.writing()]
            return "there" if self.last_notes is not None else "writing" if coming else "missing"

    @property
    def _notes_wanted(self) -> bool:
        return self._notes_model is not None and self.cfg["call"].get("notes") == "always"

    def write_notes(self, transcript: Path | None = None) -> None:
        """Write the notes of a call because somebody asked for them."""
        transcript = transcript or self.last_transcript
        with self._lock:
            transcript = self._renames.get(transcript, transcript)
            if transcript in self._unnamed:  # it gets them as soon as it has its name
                self._unnamed[transcript] = "asked"
                return
        if transcript is None or not transcript.exists():
            self._notify("The transcript of the last call is not there any more.")
            return
        self._notes.add(transcript, "asked")
        self._on_notes()

    def copy_notes(self, email: bool = False) -> None:
        """Put the work notes, or the e-mail, of the last call on the clipboard."""
        text = callnotes.part(self.last_notes, callnotes.EMAIL if email else callnotes.WORK) if self.last_notes else ""
        if not text:
            self._notify("The notes for the last call have no such part any more.")
            return
        try:
            pyperclip.copy(text)
            self._notify(f"The {'resolution e-mail is' if email else 'work notes are'} on the clipboard. Please check before you use them.")
        except pyperclip.PyperclipException:
            self._notify("The clipboard is in use by another app. Try again.")

    def open_last_notes(self) -> None:
        notes = self.last_notes
        if notes is not None and notes.exists():
            self._opened.add(notes)
            self._open(notes)
            return
        self.last_notes = None
        self._notify("There are no notes for the last call.")

    def _add_subject(self, transcript: Path, about: str) -> Path:
        """Name the transcript after what the notes say, unless it has a subject or somebody has it open."""
        if not about or not self.cfg["call"].get("name_files", True) or transcript in self._opened:
            return transcript
        return self._namer.add_subject(transcript, about)

    def _noted(self, transcript: Path, notes: Path | None, problem: str, why: str) -> Callable[[], None]:
        """The writer is done with a call."""
        with self._lock:
            self._opened.discard(notes)  # an earlier file of this name was deleted
            if notes is not None and self.last_transcript == transcript:
                self.has_email = bool(callnotes.part(notes, callnotes.EMAIL))
                self.last_notes = notes

        def then() -> None:
            self._on_notes()
            if notes is None:
                if why == "asked" or (problem != callnotes.TOO_SHORT and problem not in self._notes_told):
                    self._notes_told.add(problem)
                    self._notify(problem)
            elif why == "asked" or (why != "recovered" and self.cfg["call"].get("notes_open_when_done", True)):
                self._open_done(notes)

        return then

    # -------------------------------------------------------------- when a transcript is saved
    def _name(self, path: Path, opens: bool, why: str = "recovered") -> None:
        """Give the file its name, open it if somebody waits for it, and write the notes."""
        def named(path: Path) -> None:
            if opens:
                self._open_done(path)
            if self._notes_wanted and not self._closing:
                self._notes_model.refresh()
            with self._lock:
                why = self._unnamed.pop(path)
                if why == "asked" or self._notes_wanted and self._notes_model.ready:
                    self._notes.add(path, why)
            self._on_notes()

        with self._lock:
            self._unnamed[path] = why
        if self.cfg["call"].get("name_files", True):
            self._namer.name(path, named, soon=opens)
        else:
            threading.Thread(target=named, args=(path,), name="call-saved", daemon=True).start()

    @property
    def _opens_when_done(self) -> bool:
        return bool(self.cfg["call"].get("open_when_done", True)) and not self._closing

    def _open_done(self, path: Path) -> None:
        """A window that opens takes the keyboard, so never while somebody dictates or is in the next call."""
        while (self._needed() or self.active) and not self._closing:
            time.sleep(0.2)
        if not self._closing and path not in self._opened:
            self._opened.add(path)
            self._open(path)

    def _renamed(self, old: Path, new: Path) -> None:
        with self._lock:
            if self.last_transcript == old:
                self.last_transcript = new
            for first in [old, *(k for k, v in self._renames.items() if v == old)]:
                self._renames[first] = new
            if old in self._unnamed:
                self._unnamed[new] = self._unnamed.pop(old)

    # -------------------------------------------------------------- from the calls
    def open_devices(self) -> Any:
        if self._devices is not None:
            return self._devices()
        return Devices(str(self.cfg["audio"].get("device") or ""), str(self.cfg["call"].get("speaker") or ""), self.clock)

    def _open(self, path: Path) -> None:
        try:
            (self._open_file or open_text)(str(path))
        except OSError as e:
            self._notify(f"Windows could not open it: {e.strerror}")

    def _show(self, call: Call, method: str, *args: Any) -> None:
        if self._shown is call:
            getattr(self._captions, method)(*args)

    def _recording_ended(self, call: Call) -> None:
        self.decoder.end(call)
        with self._lock:  # a call that starts now must not be told of before this one's end
            self._recording = None
            self._on_active(False)
        if self._opens_when_done and self._shown is call:
            self._captions.hide()
        if call.reason:
            self._notify(call.reason)

    def _cannot_save(self, call: Call) -> None:
        self._show(call, "unsaved")
        self._show(call, "reveal")  # its button copies the text
        self._notify("The call transcript cannot be saved: the disk is full or the folder cannot be used. It is only in "
                     "memory, and lost when LocalFlow closes. Right-click the dot to copy it.")

    def _finished(self, call: Call, path: Path | None, message: str) -> None:
        with self._lock:
            self._unfinished.remove(call)
            if path is not None:
                self.last_transcript, self.last_notes = path, None
        if path is not None:
            opens = self._opens_when_done
            self._name(path, opens, "")
            if opens:
                return
        if self._shown is call and self._captions.visible:
            self._captions.saved(path is not None, message)
        else:
            self._notify(f"Call transcript: {message}")
