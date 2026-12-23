"""Echo of the caller in the microphone is dropped; the user's own voice is kept."""
import pytest

np = pytest.importorskip("numpy")

from localflow import callecho  # noqa: E402
from localflow.callaudio import RATE, Segment, Source, energy_detector  # noqa: E402


def speech(seed, seconds):
    """Noise with the loudness pattern of speech: syllables at 3-6 Hz with pauses between words."""
    rng = np.random.default_rng(seed)
    level, out = 0.0, []
    while sum(x.size for x in out) < seconds * RATE:
        n = int(rng.uniform(0.08, 0.3) * RATE)
        target = 0.0 if rng.random() < 0.25 else rng.uniform(0.02, 0.2)
        out.append(rng.standard_normal(n) * np.linspace(level, target, n))
        level = target
    return np.concatenate(out)[: int(seconds * RATE)].astype(np.float32)


def room(x, db=-14, delay_ms=60, distorted=False):
    """What a microphone hears of the speakers: delayed, quieter, with reverberation."""
    rng = np.random.default_rng(9)
    if distorted:
        x = np.tanh(6 * x) / 6
    ir = rng.standard_normal(4000) * np.exp(-np.arange(4000) / 800)
    ir[0] = 4
    ir /= np.sqrt((ir**2).sum())
    d = int(delay_ms * 16)
    wet = np.concatenate([np.zeros(d), np.convolve(x, ir)])[: x.size] * 10 ** (db / 20)
    return (wet + rng.standard_normal(x.size) * 0.0015).astype(np.float32)


def heard(kind, audio):
    src = Source(kind, kind, energy_detector)
    src.add(0.0, audio)
    return src


CALLER = speech(1, 12)
WINDOWS = [(a, a + 4) for a in range(1, 8)]


def scores(mic_audio, windows=WINDOWS):
    mic, caller = heard("me", mic_audio), heard("caller", CALLER)
    return [callecho.score(mic, [caller], a, b) for a, b in windows]


def test_echo_is_recognised():
    assert min(scores(room(CALLER))) >= callecho.CERTAIN
    assert min(scores(room(CALLER, delay_ms=300))) >= callecho.CERTAIN


def test_distorted_echo_is_recognised():
    assert min(scores(room(CALLER, db=-10, delay_ms=180, distorted=True))) >= callecho.CERTAIN


def test_another_voice_is_kept():
    assert max(scores(speech(2, 12))) < callecho.SUSPECT


def test_both_talking_is_kept():
    assert max(scores(room(CALLER) + speech(2, 12))) < callecho.CERTAIN


def test_silence_on_the_speakers_is_not_echo():
    assert callecho.score(heard("me", CALLER), [heard("caller", np.zeros(12 * RATE, np.float32))], 1, 5) == -1


def test_short_speech_is_left_to_the_text_test():
    assert scores(room(CALLER), [(2, 2.8)]) == [-1]


def line(t0, t1, echo=-1.0):
    return Segment("m-1", "me", "mic", t0, t1, np.zeros(0, np.int16), echo=echo)


SAID = [(10.0, 14.0, "Can you send me the invoice by Friday?")]


@pytest.mark.parametrize("seg,text,expected", [
    (line(10.2, 14.2), "can you send me the invoice by Friday", True),
    (line(10.2, 14.2), "send me an invoice by Friday", True),
    (line(10.2, 14.2), "yes I will do that today", False),
    (line(11.0, 11.7), "the invoice", True),  # under a second, any number of words counts
    (line(10.5, 12.0), "the invoice", False),
    (line(14.8, 17.0), "send me the invoice by Friday", False),  # he repeats it afterwards
])
def test_repeated_text(seg, text, expected):
    assert callecho.own_words(seg, text, SAID) == ("" if expected else text)


def test_a_line_that_also_sounded_like_the_caller_needs_fewer_matching_words():
    text = "can you sent the invoices by Friday"
    assert callecho.own_words(line(10.2, 14.2), text, SAID) == text
    assert callecho.own_words(line(10.2, 14.2, echo=0.75), text, SAID) == ""
    other = "yes I will do that today"
    assert callecho.own_words(line(10.2, 14.2, echo=0.75), other, SAID) == other


@pytest.mark.parametrize("echo", [0.75, 0.9])
@pytest.mark.parametrize("text,own", [
    ("Can you send me the invoice Yes, I'll do it. by Friday?", "Yes, I'll do it."),
    ("Wait a moment. Can you send me the invoice by Friday? Sure I can.", "Wait a moment. Sure I can."),
    ("Can you send me the voice buy Friday?", ""),  # two words in a row were misheard
    ("Can you send me the in voice buy Friday?", ""),  # three, but they sound like his
])
def test_words_said_over_the_caller_are_kept_without_the_echo(echo, text, own):
    assert callecho.own_words(line(10.2, 14.2, echo), text, SAID) == own


def test_sure_echo_without_the_callers_text_is_dropped():
    assert callecho.own_words(line(10.2, 14.2, echo=0.9), "can you send me the invoice", []) == ""
    assert callecho.own_words(line(10.2, 11.7, echo=0.9), "can you send me", []) == "can you send me"  # too short to be sure
