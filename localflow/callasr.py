"""Speech to text for calls: the engines, and the thread that runs them.

Finished phrases are always decoded by the dictation engine. It is shared, never loaded twice, and
a dictation goes first. Live text comes from the same engine, or from a small streaming model that
runs on a thread of its own (`StreamingEngine`).
"""
from __future__ import annotations

import collections
import logging
import threading
import time
from typing import Any, Protocol

import numpy as np

from . import modelfetch
from .callaudio import RATE, Segment

log = logging.getLogger("localflow.callasr")

MIN_LIVE_S = 1.0  # shorter speech gives no useful live text from a chunk engine
LIVE_SHARE = 3  # live text rests this many times as long as it took, so it uses a quarter of the time
LIVE_PEAK = 0.5  # quiet speech is raised to this for the streaming model, which misses words otherwise
ENGINE_RETRY_S = 60.0
LOG_EVERY_S = 60.0  # an error that keeps coming back is logged this often
MAX_TRIES = 3  # a segment that fails this often is skipped, so that the rest is not held up
KEY_WAIT_S = 10.0  # a finished segment waits this long for the dictation key to be released
MAX_WAITING_S = 30 * 60.0  # undecoded audio kept per side (about 58 MB)


class CallEngine(Protocol):
    own_thread: bool  # live text does not use the dictation engine

    def prepare(self) -> None: ...  # a call started
    def ready(self) -> bool: ...
    def dictation_waiting(self) -> bool: ...
    def dictating(self) -> bool: ...
    def key_held(self) -> bool: ...  # a dictation will need the engine in a moment
    def partial(self, seg_id: str, audio: np.ndarray) -> str: ...  # the whole segment so far; it only grows
    def final(self, seg_id: str, audio: np.ndarray) -> str: ...


class SharedEngine:
    """The dictation engine, for live and finished text."""

    own_thread = False

    def __init__(self, app: Any):
        self._app = app

    def prepare(self) -> None:
        pass

    def ready(self) -> bool:
        return bool(self._app.ready and not self._app.paused and self._app.engine is not None)

    def stuck(self) -> bool:
        """The engine does not come back from a dictation."""
        return bool(getattr(self._app, "stuck", False)) and self._app.engine_lock().locked()

    def dictation_waiting(self) -> bool:
        if getattr(self._app, "stuck", False):
            return False  # those that wait behind it do not need the engine
        return self._app._queue.qsize() > 0 or self._app.engine_lock().waiting() > 0

    def dictating(self) -> bool:
        return self._app.state in ("listening", "handsfree")

    def key_held(self) -> bool:
        return False  # it runs on an NVIDIA card, fast enough not to delay the dictation

    def partial(self, seg_id: str, audio: np.ndarray) -> str:
        return self._app._transcribe(audio)

    def final(self, seg_id: str, audio: np.ndarray) -> str:
        engine = self._app.engine
        try:
            return self._app._transcribe(audio)
        except Exception as e:
            log.warning("call transcription failed (%s); reloading the speech engine", type(e).__name__)
            self._app.replace_engine(failed=engine)
            return self._app._transcribe(audio)


class StreamingEngine(SharedEngine):
    """Live text from a small streaming model that runs next to the dictation engine, so captions
    do not wait for a finished phrase. Until its package and model are there, or if it fails, live
    text comes from the dictation engine."""

    KEEP = 8  # segments of which the state is kept

    def __init__(self, app: Any):
        super().__init__(app)
        self._recognizer: Any = None
        self._streams: dict[str, tuple[Any, int]] = {}  # segment id -> (stream, samples it has heard)
        self._logged = ""

    def prepare(self) -> None:
        self._streams.clear()
        if self._recognizer is None:
            try:
                self._recognizer = self._load()
            except Exception as e:
                self._fall_back(f"{type(e).__name__}: {e}")
                return
        self.own_thread = True

    def _load(self) -> Any:
        import sherpa_onnx

        folder = modelfetch.find(self._app.cfg, modelfetch.CAPTIONS)
        if folder is None:
            raise FileNotFoundError("the caption model is not downloaded yet")
        encoder, decoder, joiner, tokens = (str(folder / name) for name in modelfetch.CAPTIONS.files)
        return sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=tokens, encoder=encoder, decoder=decoder, joiner=joiner, num_threads=1, provider="cpu",
            enable_endpoint_detection=False)

    def _fall_back(self, why: str) -> None:
        self.own_thread = False
        if why != self._logged:
            self._logged = why
            log.info("live captions come from the dictation engine (%s)", why)

    def key_held(self) -> bool:
        return self._app.state == "listening"

    def partial(self, seg_id: str, audio: np.ndarray) -> str:
        if not self.own_thread:
            return super().partial(seg_id, audio)
        rec = self._recognizer
        try:
            stream, heard = self._streams.pop(seg_id, None) or (rec.create_stream(), 0)
            peak = max(float(np.abs(audio).max(initial=0.0)), LIVE_PEAK / 100)
            stream.accept_waveform(RATE, audio[heard:] * max(1.0, LIVE_PEAK / peak))
            while rec.is_ready(stream):
                rec.decode_stream(stream)
            text = rec.get_result(stream)
        except Exception as e:
            self._fall_back(type(e).__name__)
            return ""
        self._streams[seg_id] = (stream, audio.size)
        while len(self._streams) > self.KEEP:
            del self._streams[next(iter(self._streams))]
        return text


class Decoder:
    """Decodes the finished segments of every call in order, and live text in between."""

    def __init__(self, engine: CallEngine, live_interval_s: float = 1.5, clock=time.monotonic):
        self.engine = engine
        self._interval = live_interval_s
        self._clock = clock
        self._cond = threading.Condition()
        self._queue: collections.deque[tuple[Any, Segment, float]] = collections.deque()  # with the time it came
        self._live: Any = None  # the call being recorded
        self._thread: threading.Thread | None = None
        self._live_thread: threading.Thread | None = None
        self._retry_at = 0.0
        self._failures = 0  # in a row, of the segment that is next
        self._next_live_at = 0.0
        self._log_at = 0.0
        self._last_live = ""  # segment decoded last, so that the two sides take turns

    # -------------------------------------------------------------- from the calls
    def begin(self, call: Any) -> None:
        with self._cond:
            self._live = call
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, name="call-decode", daemon=True)
                self._thread.start()
            self._cond.notify_all()
            before = self._live_thread
            self._live_thread = threading.Thread(target=self._live_loop, args=(call, before), name="call-live", daemon=True)
            self._live_thread.start()

    def end(self, call: Any) -> None:
        with self._cond:
            if self._live is call:
                self._live = None

    def put(self, call: Any, segment: Segment) -> None:
        """Queue a finished segment. When too much is waiting, the oldest is given up."""
        with self._cond:
            self._queue.append((call, segment, self._clock()))
            same = [j for j in self._queue if j[0] is call and j[1].kind == segment.kind]
            waiting = sum(s.audio.size for _, s, _ in same)
            while waiting > MAX_WAITING_S * RATE and len(same) > 1:
                oldest = same.pop(0)
                self._queue.remove(oldest)
                waiting -= oldest[1].audio.size
                call.give_up(oldest[1], "the computer could not keep up")
            self._cond.notify_all()

    def oldest_waiting(self, call: Any) -> float | None:
        """End time of the oldest segment of this call that is not decoded yet."""
        with self._cond:
            return next((s.t1 for c, s, _ in self._queue if c is call), None)

    def abandon(self, call: Any) -> float:
        """Forget what this call still has waiting. Returns its length in seconds."""
        with self._cond:
            mine = [j for j in self._queue if j[0] is call]
            for job in mine:
                self._queue.remove(job)
            return sum(s.audio.size for _, s, _ in mine) / RATE

    # -------------------------------------------------------------- decode thread
    def _loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue and self._live is None:
                    self._cond.wait()
            try:
                worked = self._step()
            except Exception as e:  # the message could hold call text, so only the type is logged
                if self._clock() >= self._log_at:
                    self._log_at = self._clock() + LOG_EVERY_S
                    log.error("call decoding failed: %s", type(e).__name__)
                self._next_live_at = self._clock() + ENGINE_RETRY_S
                worked = False
            if not worked:
                time.sleep(0.05)

    def _step(self) -> bool:
        if not self.engine.ready() or self.engine.dictation_waiting():
            return False
        with self._cond:
            came = self._queue[0][2] if self._queue else None
        if came is not None:
            if self.engine.key_held() and self._clock() - came < KEY_WAIT_S:
                return False
            return self._clock() >= self._retry_at and self._final()
        if self.engine.own_thread or self.engine.dictating():
            return False
        return self._partial()

    def _final(self) -> bool:
        with self._cond:
            job = call, seg, _ = self._queue.popleft()
        t = self._clock()
        try:
            text = self.engine.final(seg.id, seg.audio.astype(np.float32) / 32767)
        except Exception as e:
            self._failures += 1
            log.error("the speech engine cannot decode the call (%s), try %d", type(e).__name__, self._failures)
            call.engine_stopped(True)
            if self._failures == MAX_TRIES:
                self._failures = 0
                call.give_up(seg, "speech recognition failed")
                return True
            with self._cond:
                self._queue.appendleft(job)
            self._retry_at = self._clock() + ENGINE_RETRY_S
            return False
        self._failures = 0
        call.engine_stopped(False)
        call.finished(seg, text, self._clock() - t)
        return True

    def _partial(self) -> bool:
        call = self._live
        if call is None or self._clock() < self._next_live_at:
            return False
        ready = [s for s in call.open_segments() if s[3].size >= MIN_LIVE_S * RATE]
        if not ready:
            return False
        seg_id, kind, t0, audio = next((s for s in ready if s[0] != self._last_live), ready[0])
        t = self._clock()
        text = self.engine.partial(seg_id, audio)
        took = self._clock() - t
        self._last_live = seg_id
        self._next_live_at = self._clock() + max(self._interval, LIVE_SHARE * took)
        call.live(seg_id, kind, t0, text)
        return True

    # -------------------------------------------------------------- live thread
    def _live_loop(self, call: Any, before: threading.Thread | None) -> None:
        """Live text from an engine that does not share the decode thread."""
        if before is not None:
            before.join()  # that of the last call: the engine serves one thread at a time
        self.engine.prepare()
        shown: dict[str, str] = {}
        while self._live is call and self.engine.own_thread:
            segments = call.open_segments()
            shown = {s[0]: shown.get(s[0], "") for s in segments}
            for seg_id, kind, t0, audio in segments:
                text = self.engine.partial(seg_id, audio)
                if text and text != shown[seg_id]:
                    shown[seg_id] = text
                    call.live(seg_id, kind, t0, text)
            time.sleep(0.1)
