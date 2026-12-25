"""A speech engine on the graphics card, with one on the processor to stand in for it.

When a game or a video editor needs the card's memory, Windows moves the speech model out to normal
memory and back, and a clip that takes 0.1 s takes 20. The free memory does not show this reliably,
the time does: when a run is not back after about a second, the processor starts on the same audio,
and whoever is first wins. After that the processor does the work. If the card was only busy, it is
tried again within seconds, while nobody waits for it. If it stays slow, has no memory left, or failed
(the PC was asleep, the display driver was reset), its memory is handed to the program that wants it,
and the model goes back when there has been room for a while.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

import numpy as np

from .ahead import Stopped

log = logging.getLogger("localflow.spare")

PATIENCE_S = 1.0  # then the processor starts as well. Normal is 0.03-0.1 s, up to 0.3 s when the card was asleep
PATIENCE_PER_S = 0.05  # ... and this much for every second of audio
ROOM_MB = 1000  # must be left free on the card when the model is back
CHECK_S = 20.0
CHECKS = 3  # there was room so many times in a row
AWAY_S, MAX_AWAY_S = 120.0, 3600.0  # stay away at least this long, twice as long every time
AGAIN_S = (3.0, 6.0, 12.0)  # a card that was only slow is tried again after this long, then after this long, ...
FULL_MB = 300  # with less free memory than this the card is full, not busy


def out_of_memory(e: Exception) -> bool:
    text = str(e).lower()
    return any(t in text for t in ("out of memory", "failed to allocate memory", "smaller than requested"))


class _Stop:
    """The caller's Stop, which is also set for the one that lost the race."""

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


class _Run:
    """One piece of work in a thread of its own."""

    def __init__(self, work: Callable[[Any], Any], stop: Any, name: str):
        self.stop, self.over, self.value, self.error = _Stop(stop), threading.Event(), None, None
        threading.Thread(target=self._do, args=(work,), name=name, daemon=True).start()

    def _do(self, work: Callable[[Any], Any]) -> None:
        try:
            self.value = work(self.stop)
        except Exception as e:  # noqa: BLE001 - whoever waits for it looks at `error`
            self.error = e.with_traceback(None)  # its frames would keep a broken model in memory
        finally:
            self.over.set()

    def well(self) -> bool:
        return self.over.is_set() and self.error is None


class WithSpare:
    """Used like the engine on the card. `make_spare` makes the one for the processor, `free_mb` tells
    how much of the card's memory is free (None: cannot tell), and `need_mb` what the model takes."""

    def __init__(self, card: Any, make_spare: Callable[[], Any], free_mb: Callable[[], int | None], need_mb: int):
        self._card, self._make_spare, self._free_mb, self.need_mb = card, make_spare, free_mb, need_mb
        self.not_its_fault: tuple[type[Exception], ...] = (Stopped,)  # errors that say nothing about the card
        self._spare: Any = None
        self._away = False  # the processor does the work
        self._lock = threading.Lock()  # around changes of the above
        self._making = threading.Lock()
        self._moving = threading.Lock()  # the model is being taken off the card, or put back
        self._running: threading.Event | None = None  # set when the last run on the card is over
        self._round = 0  # goes up at unload, which ends the thread that waits for room
        self._stay_s = AWAY_S
        self._back_at = -1e9  # when the card was last found to be quick again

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
            self._race(lambda stop: self._card.wake(), lambda stop: self._get_spare(), PATIENCE_S)

    def transcribe(self, audio: np.ndarray, stop: Any = None) -> str:
        if self._away:
            return self._get_spare().transcribe(audio, stop)
        return self._race(lambda own: self._card.transcribe(audio, own),
                          lambda own: self._get_spare().transcribe(audio, own),
                          PATIENCE_S + PATIENCE_PER_S * audio.size / 16000, stop)

    def _race(self, on_card: Callable[[Any], Any], on_spare: Callable[[Any], Any], patience: float, stop: Any = None) -> Any:
        """The result of `on_card`, or of `on_spare`, which starts when the card fails or is not back in
        time. The other one is stopped."""
        card, spare = _Run(on_card, stop, "speech-card"), None
        self._running = card.over
        card.over.wait(patience)
        if card.over.is_set() and card.error is None:
            return card.value
        if isinstance(card.error, self.not_its_fault):
            raise card.error
        if card.error is None:
            log.info("the graphics card has not answered for %.1f s: the processor starts as well", patience)
        spare = _Run(on_spare, stop, "speech-spare")
        while not (card.well() or spare.well() or card.over.is_set() and spare.over.is_set()):
            time.sleep(0.005)
        if card.well():
            spare.stop.give_up()
            self._keep_spare_for_now()
            return card.value
        error = card.error  # before it is told to stop, which ends it with an error as well
        card.stop.give_up()
        if stop is not None and stop.is_set():
            raise Stopped
        if error is not None:
            log.warning("speech recognition failed on the graphics card (%s)",
                        str(error).splitlines()[0][:160] if str(error) else type(error).__name__)
        if spare.error is not None:
            raise spare.error
        log.warning("speech recognition continues on the processor%s",
                    "" if error else ": the graphics card is too slow, probably because its memory is full")
        self._go_away(busy=error is None)
        return spare.value

    def _keep_spare_for_now(self) -> None:
        """The card was slow, but quicker. Should it happen again soon, the processor is ready."""
        def drop() -> None:
            with self._lock:
                if not self._away:
                    self._spare = None

        timer = threading.Timer(AWAY_S, drop)
        timer.daemon = True
        timer.start()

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
    def _go_away(self, busy: bool = False) -> None:
        """The processor does the work from now on. `busy`: the card was slow, but nothing went wrong."""
        with self._lock:
            if self._away:
                return
            self._away = True
            number = self._round
        threading.Thread(target=self._stay_away, args=(number, busy), name="speech-room", daemon=True).start()

    def _stay_away(self, number: int, busy: bool) -> None:
        free = self._free_mb()
        soon_again = time.monotonic() - self._back_at < AWAY_S  # it was quick only for a moment
        if busy and not soon_again and (free is None or free >= FULL_MB) and self._quick_again(number):
            return
        self._wait_for_room(number)

    def _quick_again(self, number: int) -> bool:
        """Try the card, with the model still on it, until it is quick or was slow too often. Nobody waits
        for this: the processor transcribes meanwhile."""
        self._wait_for_card()
        if self._running is not None and not self._running.is_set():
            return False  # the slow run never came back
        for pause in AGAIN_S:
            time.sleep(pause)
            with self._moving:
                if number != self._round:
                    return True
                if not self._is_quick():
                    continue
                with self._lock:
                    if number == self._round:
                        self._away, self._back_at = False, time.monotonic()
                log.info("the graphics card is quick again: speech recognition is back on it")
                self._keep_spare_for_now()
                return True
        return False

    def _is_quick(self) -> bool:
        """Twice in a row, because the first run may only have woken it."""
        try:
            for _ in range(2):
                t = time.perf_counter()
                self._card.wake()
            return time.perf_counter() - t < PATIENCE_S / 4
        except Exception as e:  # noqa: BLE001 - then it is not
            log.warning("the graphics card failed (%s)", type(e).__name__)
            return False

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
