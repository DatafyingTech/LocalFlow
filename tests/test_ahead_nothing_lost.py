"""No word that was said may be missing, whatever is said: words, phrases, sentences and whole passages
said again, and sentences that are almost the same. The decoder here hears every word, except that it
mishears some near the edges of a window, as real models do."""
import random

import pytest

np = pytest.importorskip("numpy")

from localflow import ahead  # noqa: E402
from localflow.ahead import Ahead, Stitcher, Timed  # noqa: E402

SR = 16000
STEP = 1 / 8192

DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
NUMBERS = "one two three four five six seven eight nine ten".split()


def hours(rnd):
    out = []
    for day in DAYS[: rnd.randint(4, 7)]:
        out += f"on {day} we are open from {rnd.choice(['eight', 'nine'])} in the morning until five in the afternoon |".split()
    return out


def recipe(rnd):
    things = "eggs flour milk butter sugar salt water cream".split()
    return [w for _ in range(rnd.randint(8, 20)) for w in f"add {rnd.choice(NUMBERS)} cups of {rnd.choice(things)} |".split()]


def prices(rnd):
    return [w for _ in range(rnd.randint(6, 14)) for w in
            f"the {rnd.choice(['red', 'blue', 'green'])} one costs {rnd.choice(NUMBERS)} dollars and {rnd.choice(NUMBERS)} cents |".split()]


def addresses(rnd):
    return [w for _ in range(rnd.randint(5, 10)) for w in
            f"send it to number {rnd.choice(NUMBERS)} {rnd.choice(NUMBERS)} {rnd.choice(['oak', 'elm'])} street in springfield |".split()]


def few_words(rnd):
    words = "no yes and the a five five very".split()
    return [rnd.choice(words) for _ in range(rnd.randint(40, 200))]


def digits(rnd):
    return [rnd.choice(NUMBERS) for _ in range(rnd.randint(30, 150))]


def passage(rnd):
    n = rnd.randint(4, 60)
    return [f"w{rnd.randint(0, 400)}" for _ in range(n)] * rnd.randint(2, max(2, 200 // n))


def sentences_again(rnd):
    out = []
    while len(out) < 160:
        sentence = [f"w{rnd.randint(0, 60)}" for _ in range(rnd.randint(3, 15))] + ["|"]
        out += sentence * rnd.choice([1, 1, 2, 3])
    return out


def one_word(rnd):
    return ["no"] * rnd.randint(20, 120)


def anything(rnd):
    return [f"w{i}" for i in range(rnd.randint(30, 250))]


TEXTS = [hours, recipe, prices, addresses, few_words, digits, passage, sentences_again, one_word, anything]


class Speaker:
    """Says the words at a rate of 2 to 5 a second, with pauses after "|" and anywhere else."""

    def __init__(self, words, rnd, times=True, mishears=0.25, misses=0.0, bad=0.0):
        self.said = [w for w in words if w != "|"]
        self.rnd, self.times, self.mishears, self.misses = rnd, times, mishears, misses
        self.bad = bad  # how many windows are heard badly everywhere
        length = int(SR / rnd.uniform(2, 5))
        gap = int(length * rnd.uniform(0.05, 0.2))
        self.word = length - gap
        stray = rnd.choice([0, 0.05, 0.3])
        parts, i = [np.zeros(SR // 5, np.float32)], 0
        for w in words:
            if w == "|" or rnd.random() < stray:
                parts.append(np.zeros(int(rnd.uniform(0.15, 1.2) * SR), np.float32))
            if w != "|":
                parts += [np.full(self.word, 0.05 + i * STEP, np.float32), np.zeros(gap, np.float32)]
                i += 1
        self.audio = np.concatenate(parts)

    def decode(self, audio, stop=None):
        audio = np.asarray(audio, np.float64)
        level = np.round((audio - 0.05) / STEP).astype(int)
        level[audio < 0.03] = -1
        edges = np.flatnonzero(np.diff(np.concatenate(([-1], level, [-1]))))
        out, times = [], []
        bad = self.rnd.random() < self.bad
        for a, b in zip(edges[:-1], edges[1:]):
            if level[a] < 0:
                continue
            near = bad and self.rnd.random() < 0.7 or min(a, audio.size - b) < 0.5 * SR
            whole = b - a > 0.8 * self.word
            if self.misses and audio.size - b < 0.5 * SR and self.rnd.random() < self.misses:
                continue  # the last word before the end of a window is the one that gets missed
            out.append(self.said[level[a]] if whole and not (near and self.rnd.random() < self.mishears) else "?")
            times.append(max(0.0, a / SR + self.rnd.uniform(-0.04, 0.12)))
        if out and out[-1] != "?" and self.rnd.random() < 0.7:
            out[-1] += "."  # a sentence always seems to end where the audio does
        text = Timed(" ".join(out))
        text.times = times if self.times else None
        return text


def distance(said, got):
    row = list(range(len(got) + 1))
    for i, w in enumerate(said, 1):
        before, row[0] = row[0], i
        for j, g in enumerate(got, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (w != g))
    return row[-1]


def check(speaker, text):
    got = text.replace(".", "").replace(",", "").split()
    missing = len(speaker.said) - len(got)
    assert missing <= 0, f"{missing} of {len(speaker.said)} words are missing"
    # what is different is what was misheard, or cut in two where there was no pause
    assert distance(speaker.said, got) <= got.count("?"), "words are missing, and others came twice"


def live(speaker, **pace):
    blocks = [speaker.audio[i: i + 320] for i in range(0, speaker.audio.size, 320)]
    now = [0.0]
    a = Ahead(lambda n: blocks[n: int(now[0] / 0.02)], speaker.decode, stop=lambda: None, **pace)
    while now[0] < speaker.audio.size / SR:
        if a.step(now[0]):
            now[0] += speaker.rnd.uniform(0.02, 0.4)
            a._next = now[0] * (1 if pace.get("once") else 0)
        now[0] += 0.03
    return a.finish(speaker.audio)


CARD = dict(keep_s=12.0, long_s=15.0, min_s=0.6, rest=0.5)
CPU = dict(once=True, min_s=3.0, rest=0.5, overlap_s=3.0, trust_s=0.7)


@pytest.mark.parametrize("times", [True, False], ids=["with word times", "text only"])
@pytest.mark.parametrize("text", TEXTS, ids=lambda t: t.__name__)
def test_nothing_is_missing(text, times):
    for seed in range(3):
        for way in (lambda s: Stitcher(s.decode).finish(s.audio), lambda s: live(s, **CARD), lambda s: live(s, **CPU)):
            rnd = random.Random(seed)
            speaker = Speaker(text(rnd), rnd, times)
            check(speaker, way(speaker))


def test_a_word_missed_at_a_pause_comes_back_with_the_next_pass():
    lost = 0
    for seed in range(30):
        rnd = random.Random(seed)
        s = Speaker(rnd.choice([anything, sentences_again, prices])(rnd), rnd, mishears=0, misses=0.3)
        got = live(s, **CARD).replace(".", "").replace(",", "").split()
        lost += max(0, len(s.said) - 2 - len(got))  # after the last half second there is no next pass
    assert lost == 0


@pytest.mark.parametrize("pace", [CARD, CPU, dict(CPU, overlap_s=4.0, min_s=4.0)], ids=["card", "cpu", "cpu, more overlap"])
def test_windows_that_were_heard_badly(pace):
    """Then two windows do not agree, and their audio is heard again: nothing may go missing in between."""
    for seed in range(40):
        rnd = random.Random(seed)
        s = Speaker(rnd.choice([anything, sentences_again, prices, few_words])(rnd), rnd, mishears=0.1, bad=0.4)
        check(s, live(s, **pace))


def test_the_check_would_notice():
    rnd = random.Random(1)
    s = Speaker("one two three four five six".split(), rnd, mishears=0)
    check(s, "one two three four five six")
    for wrong in ("one two three four five", "one two four five six six", "one two three three four five six seven"):
        with pytest.raises(AssertionError):
            check(s, wrong)


def test_with_word_times_most_windows_are_joined_not_cut(monkeypatch):
    results = []
    real = ahead.join
    monkeypatch.setattr(ahead, "join", lambda *a: results.append(real(*a)) or results[-1])
    for seed in range(20):
        rnd = random.Random(seed)
        s = Speaker(anything(rnd), rnd, mishears=0.1)
        check(s, live(s, **CPU))
    assert len(results) > 40 and sum(r is not None for r in results) > 0.7 * len(results)
