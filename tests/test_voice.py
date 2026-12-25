"""Words that a speech model makes up for a breath or a bump are not typed; real short answers are."""
import pytest

np = pytest.importorskip("numpy")

from localflow import callaudio, voice  # noqa: E402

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


@pytest.fixture
def speaks(monkeypatch):
    """A detector that takes everything above silence for a voice."""
    monkeypatch.setattr(voice, "_detector", lambda a: (np.abs(a.reshape(-1, callaudio.FRAME)).max(axis=1) > 0.01).astype(np.float32))


def test_speech_without_a_word_is_noticed(speaks):
    three = np.tile(SECOND, 3)
    assert voice.unheard(three, []) == pytest.approx(3 - voice.FIRST_GAP_S, abs=0.05)
    assert voice.unheard(three, [0.1, 0.8, 1.6, 2.4]) == 0
    assert voice.unheard(three, [2.0, 2.5]) == pytest.approx(2 - voice.FIRST_GAP_S, abs=0.05)  # the beginning is missing
    assert voice.unheard(three, [0.1, 0.5]) == pytest.approx(2.5 - voice.GAP_S, abs=0.05)  # and here the end
    assert voice.unheard(np.concatenate([SECOND, 0 * three, SECOND]), [0.1, 0.6, 4.1, 4.6]) == 0  # a pause is none
    assert voice.unheard(0 * three, []) == 0


def test_without_a_detector_nothing_counts_as_unheard(detector, monkeypatch):
    detector["voice"] = RuntimeError("broken")
    assert voice.unheard(SECOND, []) == 0
    monkeypatch.setattr(voice, "_detector", False)
    assert voice.unheard(SECOND, []) == 0
