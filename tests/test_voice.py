"""Words that a speech model makes up for a breath or a bump are not typed; real short answers are."""
import numpy as np
import pytest

from localflow import callaudio, voice

SECOND = np.full(16000, 0.1, np.float32)


@pytest.fixture
def detector(monkeypatch):
    heard = {"voice": 0.0, "asked": 0}

    def judge(audio):
        assert audio.size % callaudio.FRAME == 0
        heard["asked"] += 1
        if isinstance(heard["voice"], Exception):
            raise heard["voice"]
        out = np.zeros(audio.size // callaudio.FRAME, np.float32)
        out[3] = heard["voice"]
        return out

    monkeypatch.setattr(voice, "_detector", None)
    monkeypatch.setattr(callaudio, "load_detector", lambda: judge)
    return heard


@pytest.mark.parametrize("text", ["Okay.", "Mm.", "Thank you.", "Um... Yeah.", "Clear."])
def test_a_few_words_need_a_voice(detector, text):
    assert voice.made_up(text, SECOND)
    detector["voice"] = 0.6
    assert not voice.made_up(text, SECOND)


def test_a_whisper_that_is_not_a_typical_invention_is_typed(detector):
    detector["voice"] = 0.2
    assert not voice.made_up("Clear.", SECOND) and voice.made_up("Thank you.", SECOND)


def test_longer_answers_and_recordings_are_not_asked_about(detector):
    assert not voice.made_up("Please call me back.", SECOND)
    assert not voice.made_up("Okay.", np.tile(SECOND, 11))
    assert not detector["asked"]


def test_without_a_detector_everything_is_typed(detector, monkeypatch):
    detector["voice"] = RuntimeError("broken")
    assert not voice.made_up("Okay.", SECOND)
    monkeypatch.setattr(voice, "_detector", None)
    monkeypatch.setattr(callaudio, "load_detector", lambda: callaudio.energy_detector)
    assert not voice.made_up("Okay.", 0 * SECOND)
