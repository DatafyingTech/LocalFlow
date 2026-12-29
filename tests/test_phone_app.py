"""The Python side of the phone app, with a made-up speech model."""
import json
import sys
import time
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "android/app/src/main"
sys.path.insert(0, str(APP / "python"))

import phone  # noqa: E402

from localflow import voice  # noqa: E402

RATE = 16000


class Heard:
    def __init__(self, text):
        self.text = text

    def getText(self):
        return self.text

    def getStarts(self):
        return None


class Model:
    """Speech is a tone whose loudness says which word it is; a voice wherever it is loud."""

    def __init__(self, answer, sure=0.9):
        self.answer, self.sure, self.calls = answer, sure, []

    def transcribe(self, data):
        audio = np.frombuffer(data, np.float32)
        self.calls.append(audio.size / RATE)
        return Heard(self.answer(audio) if callable(self.answer) else self.answer)

    def voice(self, data):
        frames = np.frombuffer(data, np.float32).reshape(-1, 512)
        return np.where(np.abs(frames).max(axis=1) > 0.1, self.sure, 0.0).astype(np.float32).tobytes()


class Source:
    def __init__(self, audio):
        self.pcm, self.end = (np.asarray(audio) * 32767).astype("<i2"), None

    def since(self, first):
        return self.pcm[first: self.end].tobytes()


@pytest.fixture(autouse=True)
def detector():
    before = voice._detector
    yield
    voice._detector = before


def tone(seconds, loud=0.5):
    return loud * np.sin(np.arange(int(seconds * RATE)) * 0.3)


def dictate(model, audio, app="com.example.notes", line_breaks=True, cfg=None):
    phone.setup(model, json.dumps(cfg if cfg is not None else json.loads((APP / "assets/cleanup.json").read_text())))
    return json.loads(phone.Listener(Source(audio)).finish(app, line_breaks))


def test_the_rules_are_those_of_the_pc():
    config = pytest.importorskip("localflow.config")
    # but not its example of a snippet, which says "<your name>" and could not be changed on the phone
    assert json.loads((APP / "assets/cleanup.json").read_text(encoding="utf-8")) == {**config.DEFAULTS["cleanup"], "snippets": {}}


def test_text_is_cleaned():
    out = dictate(Model("Um, see you on Tuesday, no, Wednesday press enter"), tone(3))
    assert out["text"].startswith("See you on Wednesday") and out["press_enter"] and not out["empty"]


def test_a_noise_does_not_become_a_word():
    out = dictate(Model("Thank you.", sure=0.05), tone(1))
    assert out["empty"] and out["text"] == "" and out["why"] == "no voice"


def test_silence_never_reaches_the_model():
    model = Model("Thank you.")
    out = dictate(model, np.zeros(RATE))
    assert out["empty"] and out["why"] == "silence" and not model.calls


def test_speech_without_an_answer_is_told():
    assert dictate(Model(""), tone(3))["why"] == "not understood"


def test_a_model_that_repeats_itself_is_not_believed():
    model = Model(lambda audio: "again " * 80 if audio.size > 3 * RATE else "It was fine.")
    out = dictate(model, np.concatenate([tone(2), np.zeros(RATE // 2), tone(2)]))
    assert out["text"].count("again") == 0 and "fine" in out["text"]


def test_only_the_bad_part_of_a_long_piece_is_left_out_and_that_is_told():
    """The loud middle makes the model repeat itself, whatever is cut around it."""
    def answer(audio):
        return "again " * 200 if np.mean(np.sign(audio[1:]) != np.sign(audio[:-1])) > 0.2 else "All fine here."

    bad = 0.5 * np.sin(np.arange(4 * RATE) * 3.0)  # a much higher tone
    out = dictate(Model(answer), np.concatenate([tone(6), np.zeros(RATE), bad, np.zeros(RATE), tone(6)]))
    assert "fine" in out["text"] and "again" not in out["text"] and out["lost_s"] > 0


def test_all_is_well_when_nothing_is_lost():
    assert dictate(Model("All fine here."), tone(3))["lost_s"] == 0


def test_next_to_nothing_is_not_made_loud_enough_to_mean_something():
    model = Model("I never said any of these words.")
    out = dictate(model, np.random.default_rng(1).normal(0, 0.0003, 3 * RATE))
    assert out["empty"] and out["why"] == "silence" and not model.calls


def test_a_slow_phone_never_gets_too_much_at_once():
    class Slow(Model):
        def transcribe(self, data):
            time.sleep(len(data) / 4 / RATE * 0.05)
            return super().transcribe(data)

    model = Slow("Some words that were said.")
    phone.setup(model, "{}")
    source = Source(np.concatenate([np.concatenate([tone(4), np.zeros(RATE // 3)]) for _ in range(22)]))
    source.end = 0
    listener = phone.Listener(source)
    while source.end < len(source.pcm):  # 20 times as fast as life: the model is only just as fast
        source.end += RATE
        time.sleep(0.05)
    listener.finish("", True)
    assert max(model.calls) <= phone.MAX_WINDOW_S + 0.1


def test_rules_that_fail_leave_what_was_heard(monkeypatch):
    monkeypatch.setattr(phone.cleanup, "clean", lambda *a, **k: 1 / 0)
    assert dictate(Model("hello there everybody"), tone(2))["text"] == "hello there everybody"


def test_most_is_done_when_the_recording_ends():
    """Four sentences with pauses, recorded four times as fast as life. (That none gets lost: test_ahead*.py.)"""
    said = ["One is here.", "Two is there.", "Three is gone.", "Four is late."]
    loud = [0.2, 0.35, 0.5, 0.65]
    audio = np.concatenate([np.concatenate([tone(5, v), np.zeros(int(0.9 * RATE))]) for v in loud])

    def answer(window):  # counts on the loudness of each second relative to the loudest
        top, words = np.abs(window).max(), []
        for i in range(0, window.size - RATE // 2, RATE // 4):
            level = np.abs(window[i: i + RATE // 4]).max() / top
            words.append(round(level, 2))
        seen = [w for i, w in enumerate(words) if w > 0.05 and (i == 0 or abs(words[i - 1] - w) > 0.02)]
        return " ".join(said[len(said) - len(seen):]) if len(seen) == len(said) else " ".join(f"{w}." for w in seen)

    model = Model(answer)
    phone.setup(model, "{}")
    source = Source(audio)
    source.end = 0
    listener = phone.Listener(source)
    while source.end < len(source.pcm):
        source.end += RATE // 5
        time.sleep(0.05)
    before = len(model.calls)
    out = json.loads(listener.finish("", True))
    assert before >= 2, "nothing was done while recording"
    assert not out["empty"] and out["runs"] >= 2
    assert all(c <= phone.MAX_WINDOW_S + 0.1 for c in model.calls)


def test_cancel_ends_it():
    phone.setup(Model("x"), "{}")
    listener = phone.Listener(Source(tone(2)))
    listener.cancel()
    time.sleep(0.2)
    assert listener._ahead._closed.is_set()
