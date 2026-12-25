"""Cohere Transcribe 2.0 Nano (450M, Apache-2.0) through transcribe-cpp: on a graphics card with Vulkan,
otherwise on the processor. More accurate than Parakeet on dictation, and 0.6 GB on the card instead of 3.

Like every model of its kind it can, rarely, repeat itself without end, and it makes up a sentence for
digital silence. Neither may reach the user: `CohereEngine` gives nothing for silence and raises Unsure
for an answer that cannot be right. `WithParakeet` then has it listen to the piece in two halves, and if
that does not help either, asks Parakeet.
"""
from __future__ import annotations

import importlib.util
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import cpu, gpu
from .ahead import FRAME_S, Stopped, Timed, levels, longest_quiet, pause_level
from .asr import CPU_APP_THREADS, Engine, Stop, cpu_threads, setup_hf_cache

log = logging.getLogger("localflow.cohere")

VRAM_MB = 650  # measured with transcribe-cpp 0.6.0
SILENT_PEAK = 1e-3  # what is quieter even after it was made louder is digital silence
MIN_S = 0.1
MIN_HALF_S = 1.0  # shorter pieces are not divided
KEEP_S = 180.0  # Parakeet stays in memory this long after it had to help out


class Unsure(Exception):
    """The model's answer cannot be right. It must not be typed."""


def installed() -> bool:
    return importlib.util.find_spec("transcribe_cpp") is not None


def too_much(text: str, seconds: float) -> bool:
    """More words than anybody says in that time (fast speech is 5 a second)."""
    return len(text.split()) > 6.5 * seconds + 6


def tidy(text: str) -> str:
    """It writes times as "4.30 p.m."."""
    return re.sub(r"\b(1[0-2]|0?[1-9])\.([0-5]\d)(?=\s*[ap]\.?m\b)", r"\1:\2", text.strip(), flags=re.IGNORECASE)


class _Cancel:
    """What a Stop sets, passed on to a session, but only during the run that the Stop belongs to:
    `Session.cancel()` ends whatever runs at that moment, which may be the next piece of speech."""

    def __init__(self, session: Any):
        self._session, self._lock = session, threading.Lock()

    def over(self) -> None:
        with self._lock:
            self._session = None

    @property
    def terminate(self) -> bool:
        return False

    @terminate.setter
    def terminate(self, value: bool) -> None:
        with self._lock:
            if self._session is not None:
                self._session.cancel()


class CohereEngine(Engine):
    name = "cohere"
    quant = "q8"
    in_pieces = can_stop = True

    def __init__(self, cfg: dict[str, Any], cpu_only: bool = False):
        self.cfg, self.cpu_only = cfg, cpu_only
        self.model: Any = None
        self._session: Any = None
        self._on_card = False
        self._noise = np.random.default_rng(0).normal(0, 1e-2, 96000).astype(np.float32)  # 6 s: less does not wake a card

    def load(self) -> None:
        import transcribe_cpp

        setup_hf_cache(self.cfg)
        path = self._file()
        on_card = not self.cpu_only and gpu.speech_on_nvidia()
        if on_card and not transcribe_cpp.backend_available("vulkan"):
            raise RuntimeError("the graphics driver has no Vulkan")  # Parakeet can use this card without it
        t = time.perf_counter()
        device = None
        if on_card:  # not the graphics part of the processor, when there is one as well
            device = next((d for d in transcribe_cpp.backends() if d.kind == "vulkan"
                           and "nvidia" in f"{d.name} {d.description}".lower()), None)
        self.model = transcribe_cpp.Model(path, backend="vulkan" if on_card else "cpu", device=device)
        self._session = self.model.session(
            n_threads=cpu_threads(self.cpu_only) or cpu.threads(CPU_APP_THREADS))
        self._on_card = on_card
        log.info("Loaded %s in %.0f ms (transcribe-cpp %s, %s)", path.name, (time.perf_counter() - t) * 1000,
                 transcribe_cpp.__version__, "Vulkan" if on_card else "CPU")

    def _file(self) -> Path:
        from . import modelfetch

        folder = modelfetch.find(self.cfg, modelfetch.COHERE)
        if folder is None:
            modelfetch.fetch(self.cfg, modelfetch.COHERE)
            folder = modelfetch.find(self.cfg, modelfetch.COHERE)
        if folder is None:
            raise FileNotFoundError("The speech model could not be downloaded (no internet, or huggingface.co could not be reached).")
        return folder / modelfetch.COHERE.files[0]

    def providers(self) -> dict[str, list[str]]:
        return {} if self.model is None else {"cohere": ["CUDA (through Vulkan)" if self._on_card else "CPU"]}

    def on_gpu(self) -> bool:
        return self._on_card

    @property
    def stops_soon(self) -> bool:
        """Its encoder runs to the end: up to 2 s on two cores, a tenth of a second on a card."""
        return self._on_card

    def unload(self) -> None:
        session, model, self._session, self.model = self._session, self.model, None, None
        self._on_card = False
        if session is not None:
            session.close()
        if model is not None:
            model.close()

    def warmup(self) -> float:
        """The first run on a card makes the driver build its programs, which can take seconds."""
        t = time.perf_counter()
        self._run(self._noise)
        return (time.perf_counter() - t) * 1000

    def wake(self) -> None:
        from transcribe_cpp import errors

        if self._on_card and self._session is not None:
            try:
                self._run(self._noise)
            except errors.Aborted:  # by the Stop of a piece that waits for its turn: nothing is wrong with the card
                pass

    def _run(self, audio: np.ndarray) -> Timed:
        """The times of the words cost 6 ms; without them nobody could tell how much two windows overlap."""
        assert self._session is not None, "call load() first"
        found = self._session.run(np.ascontiguousarray(audio, dtype=np.float32), language="en",
                                  transcript_style="verbatim", timestamps="word")
        text = Timed(tidy(found.text))
        text.times = [w.t0_ms / 1000 for w in found.words] if len(found.words) == len(text.split()) else None
        return text

    def transcribe(self, audio: np.ndarray, stop: Stop | None = None) -> str:
        from transcribe_cpp import errors

        seconds = audio.size / 16000
        if seconds < MIN_S or max(float(audio.max()), -float(audio.min())) < SILENT_PEAK:
            return ""
        cancel = _Cancel(self._session)
        try:
            if stop is not None:
                stop.attach(cancel)
            text = self._run(audio)
        except errors.Aborted:
            raise Stopped from None
        except errors.OutputTruncated as e:  # also when it repeats itself
            raise Unsure(type(e).__name__) from None
        finally:
            cancel.over()
        if stop is not None and stop.is_set():
            raise Stopped
        if too_much(text, seconds):
            raise Unsure(f"{len(text.split())} words in {seconds:.1f} s")
        return text


def together(halves: list[str], at: float) -> Timed:
    """The text of two halves, the second of which began `at` seconds later."""
    text = Timed(" ".join(h for h in halves if h))
    times = [getattr(h, "times", None) if h else [] for h in halves]
    text.times = None if None in times else [*times[0], *(t + at for t in times[1])]
    return text


def in_two(audio: np.ndarray, sr: int = 16000) -> int:
    """Where to divide a piece: in the longest pause of its middle half, or at its quietest place there."""
    lv = levels(audio, sr)
    first, last = lv.size // 4, lv.size - lv.size // 4
    a, b = longest_quiet(lv[first:last], pause_level(lv))
    middle = (a + b) / 2 if b > a else float(np.argmin(lv[first:last]))
    return int((first + middle) * FRAME_S * sr)


class WithParakeet:
    """`first`, and Parakeet when that cannot load, or for a piece that it is not sure of.
    `make_parakeet(True)` makes one that runs on the processor."""

    def __init__(self, first: Any, make_parakeet: Callable[[bool], Any], has_parakeet: Callable[[], bool]):
        self._first, self._make, self._has = first, make_parakeet, has_parakeet
        self._now: Any = first
        self._parakeet: Any = None  # loaded for a piece, and kept for a while
        self._until = 0.0
        self._lock = threading.Lock()
        self.on_drop: Callable[[], None] | None = None  # called when a piece of speech had to be left out

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._now, name)

    def load(self) -> None:
        self._now = self._first
        try:
            self._first.load()
            self._first.warmup()
            return
        except Exception as e:  # noqa: BLE001 - a missing DLL, a broken driver, a damaged file: Parakeet works without them
            log.warning("the Cohere speech model cannot be used (%s: %s); Parakeet takes its place",
                        type(e).__name__, str(e).splitlines()[0][:200] if str(e) else "")
            e.__traceback__ = None
        try:
            self._first.unload()
        except Exception:  # noqa: BLE001
            log.debug("unload failed", exc_info=True)
        parakeet = self._make(False)
        parakeet.load()
        self._now = parakeet

    def unload(self) -> None:
        now, self._now = self._now, self._first
        now.unload()
        self._until = 0.0
        self._forget()

    def _ask_parakeet(self, audio: np.ndarray, stop: Any) -> str:
        """Loading it takes seconds, and a model that went wrong once may do so again: it stays for KEEP_S."""
        with self._lock:
            if self._parakeet is None:
                parakeet = self._make(True)
                parakeet.load()
                self._parakeet = parakeet
            text = self._parakeet.transcribe(audio, stop)
            self._until = time.monotonic() + KEEP_S
        timer = threading.Timer(KEEP_S + 0.05, self._forget)
        timer.daemon = True
        timer.start()
        return text

    def _forget(self) -> None:
        with self._lock:
            if self._parakeet is not None and time.monotonic() >= self._until:
                self._parakeet.unload()
                self._parakeet = None

    def transcribe(self, audio: np.ndarray, stop: Any = None) -> str:
        try:
            return self._now.transcribe(audio, stop)
        except Unsure as e:
            log.warning("the speech model's answer for %.1f s of audio cannot be right (%s)", audio.size / 16000, e)
        if self._parakeet is None and audio.size >= 2 * MIN_HALF_S * 16000:
            at = in_two(audio)
            try:
                halves = [self._now.transcribe(part, stop) for part in (audio[:at], audio[at:])]
                log.info("listening to it in two halves went well")
                return together(halves, at / 16000)
            except Unsure:
                pass
        if self._has():
            return self._ask_parakeet(audio, stop)
        if self.on_drop is not None:
            self.on_drop()
        return ""
