"""A speech engine on the graphics card, with one on the processor to stand in for it.

When a game or a video editor needs the card's memory, Windows moves the speech model out to normal
memory and back, and a clip that takes 0.1 s takes 20. The free memory does not show this reliably,
the time does: a run that is not back after about a second is given up, and the processor, which
needs a few tenths of a second, does the same audio. The card's memory is then handed to the program
that wants it. The model goes back when there has been room for a while. A run that fails (the PC was
asleep, the display driver was reset) is handled in the same way.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

import numpy as np

from .ahead import Stopped

log = logging.getLogger("localflow.spare")

PATIENCE_S = 1.0  # normal is 0.03-0.1 s, up to 0.3 s when the card was asleep
PATIENCE_PER_S = 0.05  # ... and this much for every second of audio
ROOM_MB = 1000  # must be left free on the card when the model is back
CHECK_S = 20.0
CHECKS = 3  # there was room so many times in a row
AWAY_S, MAX_AWAY_S = 120.0, 3600.0  # stay away at least this long, twice as long every time


class _NotOnCard(Exception):
    """The card did not do it: too slow, or it failed."""


def out_of_memory(e: Exception) -> bool:
    text = str(e).lower()
    return any(t in text for t in ("out of memory", "failed to allocate memory", "smaller than requested"))


class _Stop:
    """The caller's Stop, which is also set when the card is too slow."""

    def __init__(self, stop: Any):
        self._stop, self._given_up, self._options = stop, False, None

    def give_up(self) -> None:
        self._given_up = True
        if self._options is not None:
            self._options.terminate = True

    def is_set(self) -> bool:
        return self._given_up or (self._stop is not None and self._stop.is_set())

    def attach(self, options: Any) -> None:
        self._options = options
        if self._stop is not None:
            self._stop.attach(options)
        if self._given_up:
            raise Stopped


class WithSpare:
    """Used like the engine on the card. `make_spare` makes the one for the processor, `free_mb` tells
    how much of the card's memory is free (None: cannot tell), and `need_mb` what the model takes."""

    def __init__(self, card: Any, make_spare: Callable[[], Any], free_mb: Callable[[], int | None], need_mb: int):
        self._card, self._make_spare, self._free_mb, self.need_mb = card, make_spare, free_mb, need_mb
        self._spare: Any = None
        self._away = False  # the processor does the work
        self._lock = threading.Lock()  # around changes of the above
        self._making = threading.Lock()
        self._moving = threading.Lock()  # the model is being taken off the card, or put back
        self._running: threading.Event | None = None  # set when the last run on the card is over
        self._round = 0  # goes up at unload, which ends the thread that waits for room
        self._stay_s = AWAY_S

    def __getattr__(self, name: str) -> Any:  # what does not depend on where it runs
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._card, name)

    def on_gpu(self) -> bool:
        return not self._away and self._card.on_gpu()

    def providers(self) -> dict[str, list[str]]:
        spare = self._spare
        return spare.providers() if self._away and spare is not None else self._card.providers()

    # ---------------------------------------------------------------- loading
    def load(self) -> None:
        free = self._free_mb()
        if free is not None and free < self.need_mb:
            log.info("only %d MB of the graphics card are free: speech recognition starts on the processor", free)
            self._get_spare()
            self._go_away()
            return
        try:
            self._card.load()
        except Exception as e:
            if not out_of_memory(e):
                raise
            log.warning("the graphics card has no room for the speech model, so it runs on the processor")
            e.__traceback__ = None  # its frames keep what was loaded already
            self._get_spare()
            self._go_away()

    def warmup(self) -> float:
        return (self._get_spare() if self._away else self._card).warmup()

    def unload(self) -> None:
        with self._lock:
            self._round += 1
            self._away = False
            spare, self._spare = self._spare, None
        self._wait_for_card()
        with self._moving:
            self._card.unload()
        if spare is not None:
            spare.unload()

    # ---------------------------------------------------------------- work
    def wake(self) -> None:
        if not self._away:
            try:
                self._on_card(self._card.wake, PATIENCE_S)
            except _NotOnCard:
                self._get_spare()  # while the user is still speaking

    def transcribe(self, audio: np.ndarray, stop: Any = None) -> str:
        if not self._away:
            own = _Stop(stop)
            try:
                return self._on_card(lambda: self._card.transcribe(audio, own),
                                     PATIENCE_S + PATIENCE_PER_S * audio.size / 16000, own)
            except _NotOnCard:
                if stop is not None and stop.is_set():
                    raise Stopped from None
        return self._get_spare().transcribe(audio, stop)

    def _on_card(self, work: Callable[[], Any], patience: float, stop: _Stop | None = None) -> Any:
        """The result of `work`, or _NotOnCard."""
        done, result = threading.Event(), {}

        def run() -> None:
            try:
                result["value"] = work()
            except Exception as e:  # noqa: BLE001 - raised below, where somebody waits for it
                result["error"] = e
            finally:
                done.set()

        self._running = done
        threading.Thread(target=run, name="speech-card", daemon=True).start()
        if not done.wait(patience):
            if stop is not None:
                stop.give_up()
            log.warning("the graphics card did not answer within %.1f s, probably because its memory is full: "
                        "speech recognition continues on the processor", patience)
            self._go_away()
            raise _NotOnCard
        error = result.get("error")
        if isinstance(error, Stopped):
            raise error
        if error is not None:
            log.warning("speech recognition failed on the graphics card (%s) and continues on the processor",
                        str(error).splitlines()[0][:160] if str(error) else type(error).__name__)
            error.__traceback__ = None  # its frames keep the broken model in memory
            self._go_away()
            raise _NotOnCard
        return result.get("value")

    def _get_spare(self) -> Any:
        with self._making:
            if self._spare is None:
                t = time.perf_counter()
                spare = self._make_spare()
                spare.load()
                self._spare = spare
                log.info("speech model for the processor loaded in %.0f ms", (time.perf_counter() - t) * 1000)
            return self._spare

    # ---------------------------------------------------------------- leaving the card and coming back
    def _go_away(self) -> None:
        with self._lock:
            if self._away:
                return
            self._away = True
            number = self._round
        threading.Thread(target=self._wait_for_room, args=(number,), name="speech-room", daemon=True).start()

    def _wait_for_card(self) -> None:
        if self._running is not None:
            self._running.wait(60)

    def _wait_for_room(self, number: int) -> None:
        self._wait_for_card()
        with self._moving:
            if number != self._round:
                return
            self._card.unload()  # the memory goes to whoever needs it
        left, good = time.monotonic(), 0
        while number == self._round:
            time.sleep(CHECK_S)
            free = self._free_mb()
            good = good + 1 if free is None or free >= self.need_mb + ROOM_MB else 0
            if good >= CHECKS and time.monotonic() - left >= self._stay_s and self._come_back(number):
                return

    def _come_back(self, number: int) -> bool:
        """Load the model on the card again, and use it if it is as fast there as it should be."""
        with self._moving:
            return number != self._round or self._try_card(number)

    def _try_card(self, number: int) -> bool:
        self._stay_s = min(MAX_AWAY_S, 2 * self._stay_s)
        try:
            self._card.load()
            self._card.warmup()
            t = time.perf_counter()
            self._card.wake()
            good = time.perf_counter() - t < PATIENCE_S / 2
        except Exception as e:  # noqa: BLE001 - it stays where it works
            log.warning("the speech model could not go back to the graphics card (%s)", type(e).__name__)
            good = False
        with self._lock:
            if good and number == self._round:
                self._away = False
                self._spare = None  # a transcription that uses it keeps it until it is done
        if good:  # if it was unloaded meanwhile, `unload` is waiting to do that
            log.info("there is room on the graphics card again: speech recognition is back on it")
        else:
            self._card.unload()
        return good
