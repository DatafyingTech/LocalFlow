"""Parakeet sometimes writes nothing for clear speech, or makes a sentence up: then it hears the audio again."""
import sys
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")

from localflow import asr, callaudio, voice  # noqa: E402

THREE = np.full(48000, 0.1, np.float32)
GOOD = ["▁so", "▁this", "▁is", "▁all"], [0.2, 0.9, 1.6, 2.4]


@pytest.fixture
def hear(monkeypatch):
    """hear(first answer, second answer) -> (text, how often the model was asked)"""
    monkeypatch.setattr(voice, "_detector", lambda a: (np.abs(a.reshape(-1, callaudio.FRAME)).max(axis=1) > 0.01).astype(np.float32))

    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(RunOptions=SimpleNamespace))  # it is not needed for a made-up model

    def run(*answers, audio=THREE):
        asked = []

        def recognize(batch, sizes):
            asked.append(int(sizes[0]))
            tokens, times = answers[len(asked) - 1]
            return iter([SimpleNamespace(tokens=[t.replace("▁", " ") for t in tokens], timestamps=times, text="")])

        engine = asr.ParakeetEngine.__new__(asr.ParakeetEngine)
        engine.model = SimpleNamespace(asr=SimpleNamespace(recognize_batch=recognize))
        engine.window_s, engine._running = 0.0, SimpleNamespace()
        text = engine.transcribe(audio)
        assert asked[1:] in ([], [audio.size + 16000])  # half a second of quiet on both sides
        return text, len(asked)

    return run


def later(answer):
    return answer[0], [t + asr.QUIET_S for t in answer[1]]


def test_an_ordinary_answer_is_not_heard_again(hear):
    assert hear(GOOD) == ("so this is all", 1)


def test_nothing_for_clear_speech_is_heard_again(hear):
    text, asked = hear(([], []), later(GOOD))
    assert (text, asked) == ("so this is all", 2)
    assert text.times == pytest.approx(GOOD[1])


def test_a_missing_beginning_is_heard_again(hear):
    assert hear((["▁all"], [2.4]), later(GOOD)) == ("so this is all", 2)


def test_the_first_answer_stays_when_the_second_is_no_better(hear):
    assert hear((["▁all"], [2.0]), (["▁oh"], [2.9])) == ("all", 2)


def test_silence_is_not_heard_again(hear):
    assert hear(([], []), audio=0 * THREE) == ("", 1)


def test_a_made_up_sentence_goes(hear):
    invented = [*"▁and ▁the ▁water ▁was ▁a ▁good ▁thing".split()], [2.5] * 7
    made_up = GOOD[0] + invented[0], GOOD[1] + invented[1]
    assert hear(made_up, later(GOOD)) == ("so this is all", 2)
    assert hear(made_up, later(made_up)) == ("so this is all", 2)
