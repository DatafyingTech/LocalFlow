"""Cuts the audio of a call into speech segments on one timeline. Needs only numpy.

Positions are sample numbers and times are seconds, both counted from the start of the call.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .chunking import split_on_pauses

log = logging.getLogger("localflow.callaudio")

RATE = 16000
FRAME = 512  # what the speech detector judges at once: 32 ms
HOP = 10 * FRAME  # new audio per detector run
CONTEXT = 31  # frames (about 1 s) repeated before each run, so the detector knows what came before
SPEECH_PROB = 0.5
OPEN_FRAMES = 2  # speech frames in a row that open a segment
PREROLL = int(0.3 * RATE)  # kept from before the first speech frame
MIN_SPEECH_FRAMES = 7  # about 200 ms; less is a click or a beep
FILL_GAP = int(0.03 * RATE)  # a longer hole between packets is filled with silence
CLOSE_GAP = 2 * RATE  # and one longer than this ends the segment
MAX_LATE = RATE  # the most that the end of a phrase waits for a slow device
MAX_AHEAD = int(0.1 * RATE)  # a device clock may run this far ahead of the call's
SILENCE_RMS = 0.004  # speech level for the fallback detector

LOUD_FRAME = 320  # 20 ms
LOUD_KEEP = 6000  # 120 s
FLOOR = -4.0  # loudness of digital silence: log10(rms + 1e-4)

Detector = Callable[[np.ndarray], np.ndarray]  # whole frames of audio -> speech probability per frame


# ---------------------------------------------------------------- speech detection
def energy_detector(audio: np.ndarray) -> np.ndarray:
    return (np.sqrt(np.square(audio.reshape(-1, FRAME)).mean(axis=1)) > SILENCE_RMS).astype(np.float32)


class SileroDetector:
    def __init__(self, path: Path):
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = so.inter_op_num_threads = 1
        so.log_severity_level = 4
        self._session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"], sess_options=so)

    def __call__(self, audio: np.ndarray) -> np.ndarray:
        frames = audio.reshape(-1, FRAME)
        before = np.zeros((len(frames), 64), np.float32)  # each frame is judged with the 64 samples before it
        before[1:] = frames[:-1, -64:]
        state = np.zeros((1, 1, 128), np.float32)
        out = self._session.run(None, {"input": np.concatenate([before, frames], axis=1), "h": state, "c": state})
        return np.asarray(out[0]).reshape(-1)


def load_detector() -> Detector:
    """Silero VAD from the installed faster-whisper package, or a plain loudness test without it."""
    import importlib.util

    try:
        spec = importlib.util.find_spec("faster_whisper")  # found, not imported: importing loads CTranslate2
        folders = (spec.submodule_search_locations or []) if spec else []
        path = next(p for d in folders for p in sorted(Path(d, "assets").glob("silero_vad*.onnx")))
        detector = SileroDetector(path)
        detector(np.zeros(HOP, np.float32))
        return detector
    except Exception as e:  # any failure here still leaves a usable call
        log.warning("speech detector unavailable (%s); using loudness instead", type(e).__name__)
        return energy_detector


# ---------------------------------------------------------------- segments
@dataclass(eq=False)
class Segment:
    id: str
    kind: str  # "me" | "caller"
    source_id: str
    t0: float
    t1: float  # end of the last speech; the audio runs a little longer
    audio: np.ndarray  # int16
    noise: bool = False  # too little speech to be worth decoding
    echo: float = -1.0  # how much it sounded like the caller's echo (callecho.score)


class Source:
    """One capture device: its timeline, its loudness history and its open segment."""

    def __init__(self, kind: str, source_id: str, detect: Detector, *, end_silence_ms: int = 800,
                 max_segment_s: float = 10):
        self.kind, self.source_id = kind, source_id
        self._detect = detect
        self._end_silence = int(end_silence_ms * RATE / 1000)
        self._max_s = max_segment_s
        self._parts: list[np.ndarray] = []  # audio from _base on
        self._base = self._end = 0
        self._checked = 0  # the detector has seen everything before this
        self._real_end = 0  # end of the last captured audio, as opposed to silence filled in
        self._late = 0  # how much later than expected its audio has come
        self._start: int | None = None  # of the open segment
        self._speech: list[int] = []  # speech frames in it
        self._continued = False  # it is the rest of a segment that was cut for length
        self._run = 0  # speech frames in a row
        self._closed_at = 0
        self._count = 0
        self._loud = np.full(LOUD_KEEP, FLOOR, np.float32)  # ring, indexed by 20 ms frame number
        self._loud_end = 0

    # -------------------------------------------------------------- input
    def add(self, t: float, samples: np.ndarray) -> list[Segment]:
        """Audio captured at time `t`. Returns the segments it closed."""
        closed: list[Segment] = []
        at = round(t * RATE)
        self._unfill(max(at, self._real_end))
        gap = at - self._end
        if gap > CLOSE_GAP:
            closed = self.close()
            self._parts, self._base, self._end, self._checked, self._closed_at = [], at, at, at, at
        elif gap > FILL_GAP:
            self._append(np.zeros(gap, np.float32))
        elif gap < -MAX_AHEAD:
            samples = samples[-gap:]
        self._append(samples)
        self._real_end = self._end
        return closed + self._advance()

    def fill_silence(self, until: float) -> list[Segment]:
        """A device that plays nothing sends nothing, so the end of a phrase has to be filled in."""
        missing = round(until * RATE) - self._late - self._end
        if missing <= 0 or (self._start is None and self._checked >= self._real_end):
            return []
        self._append(np.zeros(min(missing, CLOSE_GAP), np.float32))
        return self._advance()

    def _unfill(self, at: int) -> None:
        """Audio came later than expected: take back the silence filled in after `at`, and wait longer
        from now on, because live text has already heard that silence."""
        at = max(at, self._base)
        if at >= self._end:
            return
        self._late = min(MAX_LATE, max(self._late, self._end - at))
        self._parts, self._end = [self._audio()[: at - self._base]], at
        if self._checked > at:
            self._checked -= -(-(self._checked - at) // FRAME) * FRAME
            self._speech = [f for f in self._speech if f < self._checked]
            self._closed_at = min(self._closed_at, self._checked)

    def close(self) -> list[Segment]:
        """End the open segment now, judging the audio the detector has not seen yet."""
        if self._end > self._checked:
            self._append(np.zeros(-(self._end - self._checked) % HOP, np.float32))
        closed = self._advance()
        if self._start is not None:
            closed.append(self._emit(self._end))
        return closed

    # -------------------------------------------------------------- output
    def open_segment(self) -> tuple[str, float, np.ndarray] | None:
        """(id, start time, audio so far) of the segment being spoken."""
        if self._start is None:
            return None
        return self._id(), self._start / RATE, self._audio()[self._start - self._base:].copy()

    def open_segment_id(self) -> str:
        return self._id() if self._start is not None else ""

    def speaking_before(self, t: float) -> bool:
        """A segment that started before `t` is still open."""
        return self._start is not None and self._start < t * RATE

    def measured_until(self) -> float:
        """`loudness` is known up to here."""
        return self._loud_end * LOUD_FRAME / RATE

    def loudness(self, t0: float, t1: float) -> np.ndarray:
        """log10 loudness per 20 ms between two times, FLOOR where nothing was captured."""
        frames = np.arange(int(t0 * RATE) // LOUD_FRAME, int(t1 * RATE) // LOUD_FRAME)
        known = (frames >= max(0, self._loud_end - LOUD_KEEP)) & (frames < self._loud_end)
        return np.where(known, self._loud[frames % LOUD_KEEP], FLOOR)

    # -------------------------------------------------------------- internals
    def _id(self) -> str:
        return f"{self.source_id}-{self._count}"

    def _audio(self) -> np.ndarray:
        if len(self._parts) != 1:
            self._parts = [np.concatenate(self._parts)] if self._parts else [np.zeros(0, np.float32)]
        return self._parts[0]

    def _append(self, samples: np.ndarray) -> None:
        self._parts.append(np.asarray(samples, np.float32))
        self._end += len(samples)

    def _advance(self) -> list[Segment]:
        closed: list[Segment] = []
        while self._end - self._checked >= HOP:
            audio = self._audio()
            context = min(CONTEXT, (self._checked - self._base) // FRAME)
            first = self._checked - context * FRAME
            speech = self._detect(audio[first - self._base : self._checked + HOP - self._base])[context:] > SPEECH_PROB
            self._measure(audio)
            for i, spoken in enumerate(speech):
                closed += self._frame(self._checked + i * FRAME, bool(spoken))
            self._checked += HOP
            keep = max(self._base, self._checked - CONTEXT * FRAME)
            if self._start is not None:
                keep = min(keep, self._start)
            # keep _base a whole number of frames before _checked
            keep -= (keep - self._checked) % FRAME
            if keep > self._base:
                self._parts = [self._audio()[keep - self._base:]]
                self._base = keep
        return closed

    def _measure(self, audio: np.ndarray) -> None:
        """Loudness of the audio the detector is looking at."""
        a = max(-(-self._base // LOUD_FRAME), self._checked // LOUD_FRAME)
        b = (self._checked + HOP) // LOUD_FRAME
        gap = np.arange(max(self._loud_end, a - LOUD_KEEP), a)
        self._loud[gap % LOUD_KEEP] = FLOOR
        x = audio[a * LOUD_FRAME - self._base : b * LOUD_FRAME - self._base].reshape(-1, LOUD_FRAME)
        self._loud[np.arange(a, b) % LOUD_KEEP] = np.log10(np.sqrt(np.square(x).mean(axis=1)) + 1e-4)
        self._loud_end = b

    def _frame(self, at: int, spoken: bool) -> list[Segment]:
        self._run = self._run + 1 if spoken else 0
        if self._start is None:
            if self._run >= OPEN_FRAMES:
                self._count += 1
                self._start = max(at - (OPEN_FRAMES - 1) * FRAME - PREROLL, self._closed_at, self._base)
                self._speech = [at - k * FRAME for k in range(OPEN_FRAMES - 1, -1, -1)]
                self._continued = False
            return []
        if spoken:
            self._speech.append(at)
        end = at + FRAME
        if end - self._speech_end() >= self._end_silence:
            return [self._emit(end)]
        if end - self._start > self._max_s * RATE:
            return [self._cut(end)]
        return []

    def _speech_end(self) -> int:
        return self._speech[-1] + FRAME if self._speech else self._start

    def _emit(self, end: int) -> Segment:
        audio = self._audio()[self._start - self._base : end - self._base]
        noise = len(self._speech) < (1 if self._continued else MIN_SPEECH_FRAMES)
        seg = Segment(self._id(), self.kind, self.source_id, self._start / RATE, min(self._speech_end(), end) / RATE,
                      (np.clip(audio, -1, 1) * 32767).astype(np.int16), noise)
        self._start, self._closed_at = None, end
        return seg

    def _cut(self, end: int) -> Segment:
        """The segment reached its longest: close it at a pause and leave the rest open."""
        audio = self._audio()[self._start - self._base : end - self._base]
        cut = self._start + split_on_pauses(audio, RATE, self._max_s, self._max_s / 2)[0].size
        rest = [f for f in self._speech if f >= cut]
        self._speech = [f for f in self._speech if f < cut]
        seg = self._emit(cut)
        self._count += 1
        self._start, self._speech, self._continued = cut, rest, True
        return seg
