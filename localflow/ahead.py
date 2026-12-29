"""Speech to text while the user is still speaking, with any engine that turns audio into text.

`Stitcher` keeps the text of a growing recording. The part that is not final yet is transcribed again
at each pause, so the model always hears whole sentences. A sentence becomes final when the model,
having heard what follows, still ends it at the same pause; the audio is then cut there. A window
that grows long without such a place is cut inside a sentence, at a pause up to which two passes heard
the same words if there is one: the next window starts a few seconds earlier, and the words that both
heard join the two, if it is known how many those are, and they agree. Otherwise it is a clean cut. A processor is spared the second pass (`once`): every window is cut that way.

`Ahead` runs a Stitcher beside a recording, so that at most the last sentences are left to do when
the key is released, and nothing if the user had paused first.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable

import numpy as np

log = logging.getLogger("localflow.ahead")

FRAME_S = 0.02
PAUSE_S = 0.2  # quiet for this long counts as a pause
OVERLAP_S = 4.0  # said again to the model after a cut inside a sentence, at least; and up to half as much more
OVERLAP_WORDS = 7  # ... and so many words, however slowly they were said
LEAD_S = 0.3  # silence kept before the first word after a clean cut
FIRST_S = 1.5  # a cut must get at least this much further
JOIN_WORDS = 3  # so many words at least must agree where two windows are joined
MAX_WINDOW_S = 20.0


class Timed(str):
    """A text that knows when each of its words began, in seconds."""

    times: list[float] | None = None


class Stopped(Exception):
    """The transcription was told to stop."""


# -------------------------------------------------------------------------------- loudness
def levels(audio: np.ndarray, sr: int) -> np.ndarray:
    """Loudness (RMS) of every 20 ms."""
    n = int(FRAME_S * sr)
    k = audio.size // n
    blocks = audio[: k * n].reshape(k, n)
    return np.sqrt(np.einsum("ij,ij->i", blocks, blocks) / n)


def pause_level(lv: np.ndarray) -> float:
    """Below this, somebody who was speaking has probably paused. A wrong guess costs time only."""
    return max(2.5 * float(np.percentile(lv, 5)), 0.06 * float(np.percentile(lv, 90))) if lv.size else 0.0


def silence_level(lv: np.ndarray) -> float:
    """Up to this, nothing is said, not even quietly: hardly louder than the quietest fifth of a
    second, or 40 dB below the speech. 0 when there is too much noise to tell."""
    n = int(PAUSE_S / FRAME_S)
    if lv.size < n:
        return 0.0
    calm = float(np.convolve(lv, np.ones(n) / n, "valid").min())
    loud = float(np.percentile(lv, 90))
    return max(1.5 * calm, 0.01 * loud) if calm < 0.1 * loud else 0.0


def longest_quiet(lv: np.ndarray, below: float) -> tuple[int, int]:
    """Start and end of the longest run of frames up to that level."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], (lv <= below).astype(np.int8), [0]))))
    if not edges.size:
        return 0, 0
    i = int(np.argmax(edges[1::2] - edges[::2]))
    return int(edges[2 * i]), int(edges[2 * i + 1])


def quietest(audio: np.ndarray, sr: int, first_s: float, last_s: float) -> int:
    """The middle of the quietest tenth of a second between those times."""
    lv = levels(audio[int(first_s * sr): int(last_s * sr)], sr)
    n = 5
    if lv.size < n:
        return min(audio.size, int(last_s * sr))
    return int((first_s + (int(np.convolve(lv, np.ones(n), "valid").argmin()) + n / 2) * FRAME_S) * sr)


# -------------------------------------------------------------------------------- words
def _plain(word: str) -> str:
    return re.sub(r"\W", "", word).lower()


def _ends_sentence(word: str) -> bool:
    return word.rstrip("\"')").endswith((".", "?", "!"))


def meet(before: list[str], after: list[str]) -> list[str]:
    """Both, one after the other. A window often ends with a full stop only because its audio ended there;
    when the next one goes on with a small letter, a comma is meant."""
    if before and after and after[0].islower() and re.fullmatch(r"[^.]{2,}[.?!]", before[-1]) \
            and before[-1][:-1].lower() not in ("mr", "mrs", "ms", "dr", "st", "vs", "etc", "no", "prof", "approx"):
        return [*before[:-1], before[-1][:-1] + ",", *after]
    return [*before, *after]


def join(before: list[str], after: list[str], overlap: int) -> list[str] | None:
    """One text from two that overlap: the last `overlap` words of `before` were heard again as the first
    ones of `after`, give or take one, when the later window began inside a word. That number comes from
    the audio. The words only confirm it: taken from the words alone, something said twice looks the same
    as something heard twice, and one of them would be lost. None when they do not agree there, or would
    agree nearly as well at another place close by."""
    inside = range(1, overlap - 1)  # the first and the last word were at the edge of a window
    if len(inside) < JOIN_WORDS or len(before) < overlap:
        return None
    a, b = [_plain(w) for w in before[-overlap:]], [_plain(w) for w in after[: overlap + 4]]
    wrong = {shift: sum(not 0 <= i + shift < len(b) or a[i] != b[i + shift] for i in inside) for shift in range(-4, 5)}
    shift = min((-1, 0, 1), key=lambda k: (wrong[k], abs(k)))
    allowed = len(inside) // 6
    if wrong[shift] > allowed or any(n <= allowed + 1 for k, n in wrong.items() if k != shift):
        return None
    same = [i for i in inside if i + shift >= 1 and a[i - 1: i + 1] == b[i + shift - 1: i + shift + 1]]
    if not same:
        return None
    seam = min(same, key=lambda i: abs(i - overlap / 2))  # each window is surest in its middle
    return meet(before[: len(before) - overlap + seam], after[seam + shift:])


class Stitcher:
    """The text of a recording that may still be growing. `decode(audio)` transcribes one window.

    `hear` and `finish` take the audio from `self.start` on, where the text that is not final begins.
    """

    def __init__(self, decode: Callable[[np.ndarray], str], sr: int = 16000, max_s: float = MAX_WINDOW_S,
                 keep_s: float = 0.0, long_s: float = MAX_WINDOW_S, once: bool = False,
                 overlap_s: float = OVERLAP_S, trust_s: float = 0.0):
        self.decode, self.sr, self.max_s, self.overlap_s = decode, sr, max_s, overlap_s
        self.trust_s = trust_s  # a sentence that ends at a pause as long as this has ended; 0 = never sure
        self._ended: tuple[list[str], int] | None = None  # words, and the sample where their sentence ended
        self.keep_s = keep_s  # shorter windows are left whole
        self.long_s = long_s  # longer ones are cut inside a sentence too
        self.once = once  # do not transcribe anything twice to be sure of it, except the overlap
        self.start = 0  # sample
        self.done: list[str] = []  # final words
        self._before: list[str] = []  # after a cut inside a sentence: the words of the last window
        self._earlier = np.zeros(0, np.float32)  # the audio of that window before `start`
        self._clean: tuple[list[str], int] = [], 0  # words and sample for a cut without joining
        self._joint = self._before, 0, self._clean  # the same for the window before this one
        self._overlap = 0  # how many of those words the next window hears again
        self._times: list[float] | None = None  # when each word of the last window began, in seconds, if the engine tells
        self._pauses: list[tuple[int, list[str]]] = []  # what was heard up to earlier pauses: (samples from `start`, words)

    def hear(self, audio: np.ndarray, at_pause: bool = False) -> list[str]:
        """The words after `done`. Moves `start` forward if the model confirms the end of a sentence."""
        words, audio = self._words(audio)
        size = audio.size
        ended = at_pause and self.trust_s and words and _ends_sentence(words[-1])
        self._ended = (words, self.start + size) if ended else None
        if at_pause and self.once:
            if words and size > self.sr * (self.overlap_s + FIRST_S) \
                    and self._go_on(audio, words, size) is False:
                self._final(words, size)
                return []
        elif at_pause:
            sure = [(upto, len(heard), heard) for upto, heard in reversed(self._pauses) if self._same(words, heard, upto)]
            for upto, n, heard in sure if size > self.keep_s * self.sr else ():
                if n < len(words) and _ends_sentence(heard[-1]) and _ends_sentence(words[n - 1]):
                    self._final(words[:n], upto)
                    return words[n:]
            if words:
                self._pauses.append((size, words))
            if sure and size > self.long_s * self.sr and sure[0][1] < len(words):
                upto, n, _ = sure[0]
                self._go_on(audio, words[:n], upto, later=len(words) - n)
        return words

    def _same(self, words: list[str], heard: list[str], upto: int, later: int = 0) -> bool:
        """An earlier pass heard the same words up to there. If that one had missed the last word before the
        pause, this would look the same: then more words than expected began before the pause."""
        if len(heard) > len(words) or any(_plain(a) != _plain(b) for a, b in zip(words, heard)):
            return False
        return self._times is None or len(words) + later - len(heard) == sum(t >= upto / self.sr - PAUSE_S / 2 for t in self._times)

    def _trusted(self, audio: np.ndarray) -> np.ndarray:
        """If the last pass ended with a sentence, and the pause there has become a long one by now, that is a
        clean cut. Returns the audio after it."""
        if self._ended is None:
            return audio
        words, at = self._ended
        at -= self.start
        lv = levels(audio, self.sr)
        quiet = lv <= pause_level(lv)
        first = last = min(int(at / self.sr / FRAME_S), lv.size - 1)
        while first > 0 and quiet[first - 1]:
            first -= 1
        while last < lv.size and quiet[last]:
            last += 1
        if last == lv.size or (last - first) * FRAME_S < self.trust_s:
            self._ended = None if last < lv.size else self._ended
            return audio
        self._final(words, max(at, int((last * FRAME_S - LEAD_S) * self.sr)))
        return audio[max(at, int((last * FRAME_S - LEAD_S) * self.sr)):]

    @property
    def needs(self) -> int:
        """The audio from this sample on may be asked for again."""
        return self.start - (self._earlier.size if self._before else 0)

    def _words(self, audio: np.ndarray, sure: bool = True) -> tuple[list[str], np.ndarray]:
        """The words from `start` on, and the audio from there: `start` may move, back as well."""
        audio = self._trusted(audio)
        words = self._heard(audio)
        if not self._before:
            return words, audio
        both = join(self._before, words, self._overlap)
        if both is not None:
            return both, audio
        whole = np.concatenate([self._earlier, audio])
        if sure and self._earlier.size and whole.size <= self.max_s * self.sr:
            # one of the two is wrong: hear both windows as one, which joins on where the first of them did
            self.start -= self._earlier.size
            self._before, self._overlap, self._clean = self._joint
            self._earlier = np.zeros(0, np.float32)
            return self._words(whole, sure=False)
        words, at = self._clean  # too long for that: a clean cut then
        self._final(words, at)
        rest = audio[at:]
        return self._heard(rest) if rest.size else [], rest

    def _heard(self, audio: np.ndarray) -> list[str]:
        text = self.decode(audio)
        words = text.split()
        times = getattr(text, "times", None)
        self._times = times if times is not None and len(times) == len(words) else None
        return words

    def _final(self, words: list[str], size: int) -> None:
        self.done = meet(self.done, words)
        self.start += size
        self._before, self._pauses, self._ended = [], [], None

    def cut(self, audio: np.ndarray) -> None:
        """Move `start` forward in any case. `audio` is as long as a window may get."""
        end = audio.size / self.sr
        words, audio = self._words(audio[: quietest(audio, self.sr, end * 0.7, end)], sure=False)
        at = audio.size
        if not words or not self._go_on(audio, words, at):
            self._final(words, at)

    def _go_on(self, audio: np.ndarray, words: list[str], at: int, later: int = 0) -> bool | None:
        """`words` were heard up to `at`, inside a sentence: the next window starts a little earlier, with
        enough words before `at` to join on. None when that is hardly any progress, False when nobody knows
        how many words lie in between. `later`: so many more words were heard after `at`."""
        again, seek = at / self.sr - self.overlap_s, self.overlap_s / 2
        if self._times is not None:
            before = self._times[: len(self._times) - later][-OVERLAP_WORDS:]
            again = min(again, before[0] if len(before) == OVERLAP_WORDS else 0.0)
        if again < FIRST_S:
            return None
        for upto, heard in reversed(self._pauses):  # an earlier pass that ended there tells it
            if again - seek <= upto / self.sr <= again + 1.0 and upto >= FIRST_S * self.sr \
                    and len(words) - len(heard) >= OVERLAP_WORDS and self._same(words, heard, upto, later):
                back, overlap = upto, len(words) - len(heard)
                break
        else:
            if self._times is None:
                return False
            back = quietest(audio, self.sr, max(1.0, again - seek), again)
            overlap = sum(t >= back / self.sr - 0.05 for t in self._times) - later
        if overlap < 1 or overlap > len(words):
            return False
        self._joint = self._before, self._overlap, self._clean
        self._before, self._pauses = words, []
        self._earlier, self._overlap = audio[:back].copy(), overlap
        self._clean = words, at - back
        if self._times is not None:  # the longest pause among the words of the overlap, if there is a longer one than at its end
            lv = levels(audio[back:at], self.sr)
            calm = pause_level(levels(audio[:at], self.sr))
            first, last = longest_quiet(lv, calm)
            if last < lv.size and (last - first) * FRAME_S >= PAUSE_S:  # word times are not exact
                middle = back + int((first + last) / 2 * FRAME_S * self.sr)
                after = sum(t >= middle / self.sr for t in self._times) - later
                if 0 <= after < len(words):
                    self._clean = words[: len(words) - after], middle - back
        self.start += back
        return True

    def finish(self, audio: np.ndarray) -> str:
        """The whole text. `audio` is everything from `start` to the end of the recording."""
        n = int(self.max_s * self.sr)
        while audio.size > n:
            start = self.start
            self.cut(audio[:n])
            audio = audio[self.start - start:]
        return self.text(self._words(audio)[0] if audio.size else self._before)

    def text(self, words: list[str]) -> str:
        return " ".join(meet(self.done, words))


# -------------------------------------------------------------------------------- beside a recording
class Ahead:
    """Transcribes a recording while it is made.

    `blocks(n)` gives the recorder's 20 ms blocks from the nth on. `decode(audio, stop)` transcribes;
    `free()` says whether the engine may be used now. It works when `min_s` of speech are new.
    `cost_s(seconds)` is how long a window of that length takes here, `rest` how many times as long as it worked the engine then rests. `wake()` keeps
    a graphics card fast and returns how many seconds it may be left alone. `stoppable`: a transcription ends soon after it is told to. `repair()` is tried once when the engine fails, while the user still speaks.
    """

    POLL_S = 0.03
    AWAKE_S = 30.0  # the card may rest when nothing was said for so long
    BRISK_S, SELDOM_S = 30.0, 0.25  # after so long a recording it is kept awake less: that takes fewer watts

    def __init__(self, blocks: Callable[[int], list[np.ndarray]], decode: Callable[[np.ndarray, Any], str] | None, *,
                 stop: Callable[[], Any], free: Callable[[], bool] = lambda: True, wake: Callable[[], float] | None = None,
                 repair: Callable[[], None] | None = None, sr: int = 16000, max_s: float = MAX_WINDOW_S,
                 keep_s: float = 12.0, long_s: float = 15.0, min_s: float | Callable[[], float] = 0.6, once: bool = False,
                 overlap_s: float = OVERLAP_S, trust_s: float = 0.0,
                 stoppable: bool = True, rest: float = 0.0, cost_s: Callable[[float], float] = lambda s: 0.0):
        self._blocks, self._decode, self._new_stop, self._free = blocks, decode, stop, free
        self._wake, self._repair, self._stoppable = wake, repair, stoppable
        self.sr, self.max_s, self.rest, self.cost_s = sr, max_s, rest, cost_s
        self._min_s = min_s if callable(min_s) else lambda: min_s
        self._text = Stitcher(self._run, sr, max_s, keep_s, long_s, once, overlap_s, trust_s)
        self._got: list[np.ndarray] = []  # blocks from `_first` on
        self._lv: list[float] = []  # their loudness
        self._first = 0  # sample
        self._seen = 0  # blocks taken from the recorder
        self._heard: tuple[int, list[str]] | None = None  # (sample, words after `done` up to there)
        self._running = 0  # sample up to which the transcription now running reaches; 0 = none
        self._began = 0.0  # when that started
        self._stop: Any = None
        self._next = 0.0  # not before this time
        self._closed = threading.Event()
        self._busy = threading.Lock()
        self.runs = 0
        self.failed: Exception | None = None

    @property
    def transcribes(self) -> bool:
        """False if it only keeps the card awake."""
        return self._decode is not None

    def start(self) -> "Ahead":
        threading.Thread(target=self._loop, name="ahead", daemon=True).start()
        return self

    def _run(self, audio: np.ndarray) -> str:
        return self._decode(audio, self._stop)

    # ---------------------------------------------------------------- while recording
    def _loop(self) -> None:
        began = worked = wake_at = time.monotonic()
        while not self._closed.is_set():
            now = time.monotonic()
            try:
                if self._decode is not None and self.failed is None and self.step(now):
                    worked = wake_at = time.monotonic()
                elif self._wake is not None and now >= wake_at and now - worked < self.AWAKE_S and self._free():
                    pause = self._wake()
                    wake_at = time.monotonic() + (pause if now - began < self.BRISK_S else max(pause, self.SELDOM_S))
            except Stopped:
                pass
            except Exception as e:  # noqa: BLE001 - at worst everything is transcribed when the recording is finished
                self._broken(e.with_traceback(None))  # frames in it would keep the engine's memory
            self._closed.wait(self.POLL_S)

    def _broken(self, e: Exception) -> None:
        log.warning("transcribing during the recording failed (%s)", str(e).splitlines()[0][:160] if str(e) else type(e).__name__)
        repair, self._repair = self._repair, None
        if repair is not None and not self._closed.is_set():
            try:
                repair()
                return
            except Exception as again:  # noqa: BLE001
                log.warning("the speech engine could not be loaded again (%s)", type(again).__name__)
        self.failed, self._wake = e, None

    def step(self, now: float) -> bool:
        """Look at what was recorded since, and transcribe if this is a good moment."""
        new = self._blocks(self._seen)
        self._seen += len(new)
        self._got += new
        self._lv += [float(np.sqrt(np.dot(b, b) / max(1, b.size))) for b in new]
        while self._got and self._first + self._got[0].size <= self._text.needs:
            self._first += self._got.pop(0).size
            self._lv.pop(0)
        if now < self._next or not self._got:
            return False
        what = self._due()
        if not what or not self._free():
            return False
        with self._busy:
            text, t = self._text, time.monotonic()
            window = np.concatenate(self._got)[text.start - self._first:]
            if what == "cut":  # a slow processor falls behind; what is too much for one window is for the next
                window = window[: int(self.max_s * self.sr)]
            end = text.start + window.size
            self._stop, self._running, self._began = self._new_stop(), end, t
            try:
                if self._closed.is_set():
                    return False
                if what == "cut":
                    self._heard = None
                    text.cut(window)
                else:
                    words = text.hear(window, at_pause=True)
                    self._heard = end, words
                self.runs += 1
            finally:
                self._running = 0
            took = time.monotonic() - t
            self._next = now + took * (1 + (0 if what == "cut" else self.rest))
        return True

    def _due(self) -> str:
        first = max(0, self._text.start - self._first) // int(FRAME_S * self.sr)  # a block with the start in it
        lv = np.array(self._lv[first:])
        first = self._first + first * int(FRAME_S * self.sr)
        length = lv.size * FRAME_S
        if length >= self.max_s - 0.5:
            return "cut"
        loud = np.flatnonzero(lv > pause_level(lv))
        if not loud.size:
            return ""
        last = int(loud[-1]) + 1  # the last block with speech in it
        heard = self._heard[0] if self._heard else self._text.start
        new = (first + last * FRAME_S * self.sr - heard) / self.sr
        if new <= 0:
            return ""
        least = self._min_s()
        if new < least and (self._text.once or length < least):
            return ""
        # work that may turn out useless is worth a wait as long as itself; `once`, none is useless
        need = PAUSE_S if self._text.once else min(max(PAUSE_S, self.cost_s(length)), 0.8)
        return "hear" if (lv.size - last) * FRAME_S >= need else ""

    # ---------------------------------------------------------------- when it is over
    def close(self) -> None:
        """The recording has ended. `finish` or `cancel` follows."""
        self._closed.set()

    def cancel(self) -> None:
        """Forget it, at once."""
        self._closed.set()
        stop = self._stop
        if stop is not None:
            stop.set()

    def make_way(self) -> None:
        """Somebody else is waiting for the engine: what is running now is done again later."""
        stop = self._stop
        if self._running and stop is not None:
            stop.set()

    def finish(self, audio: np.ndarray) -> str:
        """The text of the whole recording. May be called again if the engine failed."""
        self._closed.set()
        running, stop = self._running, self._stop
        if running and stop is not None and not self._only_silence_after(audio, running) and not self._nearly_done():
            stop.set()
        with self._busy:
            self._stop = None
            text = self._text
            if self._heard and self._only_silence_after(audio, self._heard[0]):
                return text.text(self._heard[1])
            return text.finish(audio[text.start:])

    def _nearly_done(self) -> bool:
        """`once`: waiting for it, and then for the overlap and the rest, is quicker than all of it again.
        So it is when the engine cannot stop in the middle."""
        return not self._stoppable or self._text.once and time.monotonic() - self._began > self.cost_s(self._text.overlap_s + 1) > 0

    def _only_silence_after(self, audio: np.ndarray, sample: int) -> bool:
        first = max(0, min(self._text.start, sample - self.sr))
        lv = levels(audio[first:], self.sr)
        return bool(np.all(lv[int((sample - first) / self.sr / FRAME_S):] <= silence_level(lv)))
