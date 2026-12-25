"""Transcribing while the user is still speaking. The speech here is made of tones, one level per word, and
the model of a decoder that, like a real one, starts with a capital, ends with a full stop whatever
comes next, and mishears a word that was cut in half."""
import random
import threading
import time

import pytest

np = pytest.importorskip("numpy")

from localflow import ahead  # noqa: E402
from localflow.ahead import Ahead, Stitcher, Stopped, Timed, join  # noqa: E402

SR = 16000
STEP = 1 / 4096
WORD = int(0.24 * SR)


CPU = dict(once=True, min_s=3.0, rest=0.5, overlap_s=3.0, trust_s=0.7)


class Speech:
    """`script` spoken: a word takes 0.24 s, then comes a gap (0.02 s, or a longer one after "|")."""

    def __init__(self, script: str, gap: float = 0.02, pause: float = 0.5):
        self.words = [w for w in script.split() if w != "|"]
        parts = [np.zeros(SR // 4, np.float32)]
        i = 0
        for w in script.split():
            if w == "|":
                ended = i and self.words[i - 1].endswith(".")
                parts.append(np.zeros(int((pause if ended else min(pause, 0.4)) * SR), np.float32))
            else:
                parts += [np.full(WORD, 0.1 + i * STEP, np.float32), np.zeros(int(gap * SR), np.float32)]
                i += 1
        self.audio = np.concatenate(parts)
        self.runs: list[float] = []

    def decode(self, audio, stop=None) -> str:
        self.runs.append(audio.size / SR)
        level = np.round((np.asarray(audio, np.float64) - 0.1) / STEP).astype(int)
        level[np.asarray(audio) < 0.05] = -1
        edges = np.flatnonzero(np.diff(np.concatenate(([-1], level, [-1]))))
        out, times = [], []
        for a, b in zip(edges[:-1], edges[1:]):
            if level[a] >= 0:
                out.append(self.words[level[a]] if b - a > WORD * 0.7 else "mumble")
                times.append(a / SR)
        if out:
            out[0] = out[0][0].upper() + out[0][1:]
            out[-1] = out[-1].rstrip(".,") + "."
        text = Timed(" ".join(out))
        text.times = times
        return text

    @property
    def text(self) -> str:
        return " ".join(self.words)


def long_script(seed: int, sentences: int = 40, breaks: float = 0.2) -> str:
    """Sentences of different words, with a pause after each and now and then one in the middle."""
    rnd = random.Random(seed)
    out, n = [], 0
    for _ in range(sentences):
        words = [f"w{n + i}" for i in range(rnd.randint(3, 14))]
        n += len(words)
        words[0], words[-1] = words[0].capitalize(), words[-1] + "."
        for i, w in enumerate(words):
            out.append(w)
            if i < len(words) - 1 and rnd.random() < breaks:
                out.append("|")
        out.append("|")
    return " ".join(out)


def live(speech: Speech, until: float | None = None, cost: float = 0.03, **pace):
    """Run Ahead through the recording in audio time. Returns it, with what was recorded."""
    size = speech.audio.size if until is None else int(until * SR)
    blocks = [speech.audio[i: i + 320] for i in range(0, size, 320)]
    now = [0.0]
    a = Ahead(lambda n: blocks[n: int(now[0] / 0.02)], speech.decode, stop=Flag, cost_s=lambda s: cost, **pace)
    while now[0] < size / SR:
        if a.step(now[0]):
            a._next = now[0] + cost * (1 + a.rest)
            now[0] += cost
        now[0] += 0.03
    return a, speech.audio[:size]


def plain(text):
    return [w.lower().strip(".,") for w in text.split()]


class Flag:
    def __init__(self):
        self.on = False

    def set(self):
        self.on = True

    def is_set(self):
        return self.on


# ---------------------------------------------------------------- text
@pytest.mark.parametrize("seed", range(6))
def test_a_long_recording_reads_as_if_transcribed_in_one_go(seed):
    s = Speech(long_script(seed))
    assert Stitcher(s.decode).finish(s.audio) == s.text
    assert max(s.runs) <= ahead.MAX_WINDOW_S


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("pace", [dict(keep_s=12.0, min_s=0.6), CPU], ids=["card", "cpu"])
def test_the_text_made_during_the_recording_is_the_same(seed, pace):
    s = Speech(long_script(seed))
    a, audio = live(s, **pace)
    s.runs.clear()
    assert a.finish(audio) == s.text
    assert sum(s.runs) <= ahead.MAX_WINDOW_S  # however long the recording was


@pytest.mark.parametrize("seed", range(4))
def test_speech_without_a_pause_is_joined_where_two_windows_agree(seed):
    rnd = random.Random(seed)
    s = Speech(" ".join(f"w{i}" for i in range(rnd.randint(150, 300))))
    text = Stitcher(s.decode).finish(s.audio)
    assert text.lower().rstrip(".") == s.text
    a, audio = live(Speech(s.text))
    assert a.finish(audio).lower().rstrip(".") == s.text


@pytest.mark.parametrize("phrase", ["one two", "no", "five five five one", "call me now and then"])
def test_words_said_again_and_again_are_all_kept(phrase):
    said = " | ".join([phrase] * (400 // len(phrase.split()) // 2))
    s = Speech(said, pause=0.12)
    want = said.replace("| ", "").split()
    for text in (Stitcher(s.decode).finish(s.audio), (lambda a: a[0].finish(a[1]))(live(s))):
        assert [w.lower().strip(".,") for w in text.split()] == want


def test_join():
    a, b = "the quick brown fox jumps over the lazy".split(), "Brown fox jumps over the lazy dog.".split()
    assert " ".join(join(a, b, 6)) == "the quick brown fox jumps over the lazy dog."
    assert join(a, b, 7) == join(a, b, 6) and join(a, b, 8) is None  # one off is possible, two is not
    assert " ".join(join(a, ["mumble", *b], 6)) == "the quick brown fox jumps over the lazy dog."
    assert join("a b c d e f".split(), "u v w x y z".split(), 6) is None
    same = "one two one two one two one two".split()
    assert join(same, same, 8) is None  # it would fit two words further on as well
    assert join([], ["a"], 1) is None and join(["a"], [], 1) is None
    misheard = join("p q r s t u v w x".split(), "q r s t you v w x y".split(), 8)
    assert misheard is not None and len(misheard) == 10
    said = "on monday from nine to five on tuesday from nine to five".split()
    assert join(said, said[7:] + ["on"], 5) == said + ["on"]


@pytest.mark.parametrize("seed", range(4))
def test_one_long_sentence_with_pauses_is_not_kept_for_the_end(seed):
    rnd = random.Random(seed)
    s = Speech(" ".join(f"w{i}" + (" |" if rnd.random() < 0.2 else "") for i in range(160)) + ". |")
    a, audio = live(s, cost=0.4, **CPU)
    s.runs.clear()
    assert a.finish(audio).lower() == s.text.replace(" .", ".").lower()
    assert sum(s.runs) < 16


def test_a_full_stop_at_a_pause_counts_only_if_the_model_keeps_it():
    s = Speech("I think | we should go. | Then we eat | and sleep. |")
    a, audio = live(s, keep_s=0.0)
    assert a.finish(audio) == s.text and a._text.done[:5] == "I think we should go.".split()


def test_an_engine_without_word_times_gets_clean_cuts():
    for seed in range(4):
        s = Speech(long_script(seed))
        for pace in (CPU, dict(keep_s=12.0, min_s=0.6)):
            a, audio = live(Speech(long_script(seed)), **pace)
            speech = Speech(long_script(seed))
            a, audio = live(speech, **pace)
            speech_text = a.finish(audio)
            assert plain(speech_text) == plain(s.text)


# ---------------------------------------------------------------- how much is left at the end
def test_nothing_is_left_to_do_when_the_user_had_paused():
    s = Speech("Send it | to Sarah. |")
    a, audio = live(s)
    s.runs.clear()
    assert a.finish(audio) == s.text and s.runs == []


def test_a_word_after_the_last_pause_is_never_missed():
    for loudness in (1.0, 0.2, 0.05):
        s = Speech("Send it to Sarah. | please.")
        s.audio[-WORD - 320:] *= loudness
        a, audio = live(s, until=s.audio.size / SR - 0.3)
        assert a._heard
        s.runs.clear()
        a.finish(s.audio)
        assert s.runs


def test_noise_is_not_taken_for_silence():
    s = Speech("Send it to Sarah. |")
    a, audio = live(s)
    noise = np.random.default_rng(1).normal(0, 0.05, SR // 2).astype(np.float32)
    s.runs.clear()
    a.finish(np.concatenate([audio, noise]))
    assert s.runs


def test_a_sentence_that_ended_at_a_clear_pause_is_not_heard_again():
    script = " ".join(f"a{i}" for i in range(12)) + ". | " + " ".join(f"b{i}" for i in range(10)) + "."
    for pause, again in ((0.8, False), (0.3, True)):  # a short pause is no end yet, so the next window starts earlier
        s = Speech(script, pause=pause)
        a, audio = live(s, **CPU)
        s.runs.clear()
        assert a.finish(audio).lower() == s.text and len(s.runs) == 1
        assert (s.runs[0] > 10 * 0.26 + 1.0) == again


def test_when_two_windows_do_not_agree_both_are_heard_as_one():
    """The first one guessed a word that was still being said when it ended."""
    said = [f"w{i}" for i in range(24)]
    s = Speech(" ".join(said) + ".", pause=0.3)
    windows = []

    def decode(audio):
        text = s.decode(audio)
        words = text.split()
        if not windows:
            words[-4:] = ["three", "wrong", "words", "here"]
        windows.append(audio.size)
        out = Timed(" ".join(words))
        out.times = text.times
        return out

    t = Stitcher(decode, once=True, overlap_s=2.0)
    first = s.audio[: int(SR * (0.25 + 18 * 0.26))]
    t.hear(first, at_pause=True)
    assert t.start > 0 and t.needs == 0
    assert t.finish(s.audio[t.start:]).lower() == s.text and windows[-1] == s.audio.size
    assert t.start == 0


def test_a_busy_processor_starts_later():
    s = Speech(" ".join(f"w{i}" + (" |" if i % 7 == 6 else "") for i in range(40)))
    busy = [True]
    a, audio = live(s, until=6.5, **{**CPU, "min_s": lambda: 8.0 if busy[0] else 4.0})
    assert s.runs == []
    busy[0] = False
    a, audio = live(s, until=6.5, **{**CPU, "min_s": lambda: 8.0 if busy[0] else 4.0})
    assert len(s.runs) == 1


def test_a_short_dictation_on_the_cpu_costs_nothing_extra():
    s = Speech("Send it | to Sarah. |")
    a, audio = live(s, **CPU)
    assert s.runs == [] and a.finish(audio) == s.text and len(s.runs) == 1


def test_the_cpu_does_nothing_twice_but_the_overlap():
    for seed in range(4):
        s = Speech(long_script(seed))
        a, audio = live(s, cost=0.6, **CPU)
        during = sum(s.runs)
        assert a.finish(audio) == s.text
        # a pause every second is the dearest case; ordinary speech takes about 1.5 times its length
        assert during < 2.1 * audio.size / SR and sum(s.runs) - during <= ahead.MAX_WINDOW_S


def test_long_silence_moves_on():
    quiet = np.random.default_rng(1).normal(0, 1e-4, 60 * SR).astype(np.float32)
    s = Speech("Now it goes on. |")
    s.audio = np.concatenate([quiet, s.audio])
    a, audio = live(s)
    assert a.finish(audio) == s.text and a._text.start > 40 * SR


def test_levels():
    x = np.concatenate([np.full(SR, 0.1), np.zeros(SR), np.full(SR, 0.001), np.full(SR, 0.1)]).astype(np.float32)
    lv = ahead.levels(x, SR)
    assert lv.size == 200 and lv[0] == pytest.approx(0.1) and lv[60] == 0
    assert ahead.silence_level(lv[:0]) == 0 and ahead.pause_level(lv[:0]) == 0
    noisy = np.random.default_rng(1).uniform(0.03, 0.1, 200)
    assert ahead.silence_level(noisy) == 0.0
    assert 0.5 < ahead.quietest(x, SR, 0.5, 4) / SR < 2.0


# ---------------------------------------------------------------- threads
class Slow:
    """A decoder that takes its time and can be stopped."""

    def __init__(self, text="hello there."):
        self.text, self.started, self.calls, self.fail = text, threading.Event(), 0, None
        self.release = threading.Event()

    def __call__(self, audio, stop=None):
        self.calls += 1
        self.started.set()
        while stop is not None and not self.release.is_set():
            if stop.is_set():
                raise Stopped
            time.sleep(0.002)
        if self.fail is not None:
            raise self.fail
        return self.text


def recording(decode, seconds=2.0, **kw):
    s = Speech("a b c d e |")
    blocks = [s.audio[i: i + 320] for i in range(0, s.audio.size, 320)]
    a = Ahead(lambda n: blocks[n:], decode, stop=Flag, **kw).start()
    return a, s.audio


def test_cancel_stops_a_running_transcription():
    d = Slow()
    a, _ = recording(d)
    assert d.started.wait(5)
    t = time.perf_counter()
    a.cancel()
    assert a._busy.acquire(timeout=5) and time.perf_counter() - t < 0.5
    time.sleep(0.1)
    assert d.calls == 1 and a._heard is None


def test_the_end_waits_for_a_transcription_that_has_heard_everything():
    d = Slow()
    a, audio = recording(d)
    assert d.started.wait(5)
    threading.Timer(0.1, d.release.set).start()
    assert a.finish(audio) == "hello there." and d.calls == 1


def test_the_end_does_not_wait_for_one_that_has_not():
    d = Slow()
    a, audio = recording(d)
    assert d.started.wait(5)
    assert a.finish(np.concatenate([audio, audio])) == "hello there."  # `release` is never set
    assert d.calls == 2


def test_the_end_waits_for_one_that_is_nearly_done_if_nothing_is_done_twice():
    s = Speech(" ".join(f"w{i}" for i in range(40)) + " | " + " ".join(f"w{i}" for i in range(40, 60)))
    started, go_on = threading.Event(), threading.Event()

    def decode(audio, stop=None):
        started.set()
        while stop is not None and not go_on.is_set():
            if stop.is_set():
                raise Stopped
            time.sleep(0.002)
        return s.decode(audio)

    upto = int((40 * 0.26 + 0.25 + 0.3) * SR)
    blocks = [s.audio[i: i + 320] for i in range(0, upto, 320)]
    for cost, tries in ((0.001, 2), (1.0, 1)):  # nearly done; only just begun
        started.clear(), go_on.clear(), s.runs.clear()
        a = Ahead(lambda n: blocks[n:], decode, stop=Flag, cost_s=lambda sec: cost * sec, **CPU).start()
        assert started.wait(5)
        time.sleep(0.05)
        threading.Timer(0.1, go_on.set).start()
        assert a.finish(s.audio).lower().rstrip(".") == s.text and len(s.runs) == tries


def test_an_engine_that_cannot_stop_is_not_told_to():
    s = Speech(" ".join(f"w{i}" for i in range(40)) + " | " + " ".join(f"w{i}" for i in range(40, 60)))
    told = []

    class Told(Flag):
        def set(self): told.append(1)

    started = threading.Event()

    def decode(audio, stop=None):
        started.set()
        time.sleep(0.2)
        return s.decode(audio)

    blocks = [s.audio[i: i + 320] for i in range(0, int(10.95 * SR), 320)]
    a = Ahead(lambda n: blocks[n:], decode, stop=Told, stoppable=False, cost_s=lambda sec: sec, **CPU).start()
    assert started.wait(5)
    assert a.finish(s.audio).lower().rstrip(".") == s.text and told == [] and len(s.runs) == 2


def test_the_cpu_does_not_wait_for_a_long_pause():
    s = Speech(" ".join(f"w{i}" + (" |" if i % 9 == 8 else "") for i in range(80)), pause=0.25)
    a, audio = live(s, cost=0.6, **CPU)
    s.runs.clear()
    assert a.finish(audio).lower().rstrip(".") == s.text and sum(s.runs) < 16


def test_an_engine_that_fails_leaves_everything_for_the_end():
    d = Slow()
    d.fail = RuntimeError("CUDA failure 999")
    d.release.set()
    a, audio = recording(d)
    assert d.started.wait(5)
    deadline = time.monotonic() + 5
    while a.failed is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert a.failed is d.fail and d.fail.__traceback__ is None
    with pytest.raises(RuntimeError):
        a.finish(audio)
    d.fail = None  # the engine was loaded again
    assert a.finish(audio) == "hello there." and d.calls == 3


def test_a_failed_engine_is_loaded_again_while_the_user_speaks():
    d, repaired = Slow(), []
    d.fail = RuntimeError("CUDA failure 999")
    d.release.set()

    def repair():
        repaired.append(1)
        d.fail = None

    a, audio = recording(d, repair=repair)
    deadline = time.monotonic() + 5
    while a._heard is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert repaired == [1] and a.failed is None and d.calls == 2
    assert a.finish(audio) == "hello there." and d.calls == 2


def test_a_long_recording_keeps_the_card_awake_with_less():
    woke = []
    a = Ahead(lambda n: [], None, stop=Flag, wake=lambda: woke.append(time.monotonic()) or 0.0)
    a.BRISK_S, a.SELDOM_S, began = 0.4, 0.2, time.monotonic()
    a.start()
    time.sleep(1.2)
    a.cancel()
    assert sum(t - began < 0.4 for t in woke) >= 5 > sum(t - began > 0.45 for t in woke) >= 2


def test_the_card_may_rest_when_nothing_is_said_for_long():
    woke = []
    a = Ahead(lambda n: [], None, stop=Flag, wake=lambda: woke.append(1) or 0.02)
    a.AWAKE_S = 0.2
    a.start()
    time.sleep(0.5)
    n = len(woke)
    time.sleep(0.2)
    assert n >= 2 and len(woke) == n
    a.cancel()


def test_a_failure_at_the_end_does_not_lose_or_repeat_what_was_final():
    s = Speech(long_script(9))
    broken = [False]

    def decode(audio, stop=None):
        if broken[0]:
            broken[0] = False
            raise RuntimeError("CUDA failure 999")
        return s.decode(audio)

    blocks = [s.audio[i: i + 320] for i in range(0, s.audio.size // 2, 320)]
    a = Ahead(lambda n: blocks[n:], decode, stop=Flag)
    for t in range(3):
        a.step(100.0 * t)
    broken[0] = True
    with pytest.raises(RuntimeError):
        a.finish(s.audio)
    assert a.finish(s.audio) == s.text


def test_the_card_is_kept_awake_while_recording_and_not_after():
    woke = []
    a, audio = recording(None, wake=lambda: woke.append(time.monotonic()) or 0.05)
    time.sleep(0.4)
    a.cancel()
    n = len(woke)
    assert n >= 3 and not a.transcribes
    time.sleep(0.2)
    assert len(woke) <= n + 1


def test_the_engine_is_left_alone_while_somebody_else_needs_it():
    d = Slow()
    d.release.set()
    a, audio = recording(d, free=lambda: False)
    time.sleep(0.2)
    assert d.calls == 0 and a.finish(audio) == "hello there."


def test_no_full_stop_before_a_small_letter_where_two_windows_meet():
    from localflow.ahead import meet

    assert meet("limit it to 10 requests.".split(), "make that 5".split()) == "limit it to 10 requests, make that 5".split()
    for before, after in (("We are done.", "The rest can wait"), ("We sell more.", "iPhone sales are up"), ("Ask Dr.", "med school"),
                          ("It ends at 5 p.m.", "on Friday"), ("Is it", "done"), ("", "so be it"), ("That is it.", "")):
        assert meet(before.split(), after.split()) == before.split() + after.split()
