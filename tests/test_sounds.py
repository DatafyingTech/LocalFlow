"""The sounds of the dot: soft, short, and as loud as chosen."""
import io
import struct
import wave

import pytest

from localflow import sounds


def samples(kind, level):
    with wave.open(io.BytesIO(sounds.tone(kind, level))) as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, sounds.RATE)
        return struct.unpack(f"<{f.getnframes()}h", f.readframes(f.getnframes()))


@pytest.mark.parametrize("kind", list(sounds.NOTES))
def test_a_sound_is_short_starts_and_ends_softly_and_follows_the_volume(kind):
    peaks = []
    for _, level in sounds.VOLUMES:
        s = samples(kind, level)
        assert len(s) < 0.5 * sounds.RATE and abs(s[0]) < 50 and abs(s[-1]) < 50
        peaks.append(max(map(abs, s)))
    assert 500 < peaks[0] < peaks[1] / 2 < peaks[2] / 4 and peaks[1] < 32767 * 0.1


@pytest.mark.parametrize("cfg, volume", [
    ({}, 40), ({"sounds": True}, 40), ({"sounds": False, "sound_volume": 80}, 0), ({"sound_volume": 15}, 15),
    ({"sound_volume": 900}, 100), ({"sound_volume": "loud"}, 40),
])
def test_the_volume_setting(cfg, volume):
    assert sounds.volume(cfg) == volume


def test_silence_plays_nothing(monkeypatch):
    monkeypatch.setattr(sounds.threading, "Thread", lambda **k: pytest.fail("a sound was played"))
    sounds.play("start", 0)
    sounds.play("unknown", 40)
