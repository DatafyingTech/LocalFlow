"""A microphone that is unplugged, plugged in again, or slept with the computer. No real one is opened here."""
from __future__ import annotations

import time
import types

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sounddevice")

from localflow import audio  # noqa: E402


class Card:
    """PortAudio: it knows only the devices there were when it was started."""

    def __init__(self, monkeypatch):
        self.plugged, self.known, self.restarts, self.streams = {"Headset"}, {"Headset"}, 0, []
        card = self

        class Stream:
            def __init__(self, callback, **kw):
                if not card.known & card.plugged:
                    raise OSError("Error opening InputStream: Invalid device")
                self.callback, self.active, self.closed = callback, False, False
                card.streams.append(self)

            def start(self): self.active = True
            def stop(self): self.active = False
            def close(self): self.closed = True

            def deliver(self, n=1):
                for _ in range(n):
                    self.callback(np.full((320, 1), 0.1, np.float32), 320, None, None)

        def initialize():
            card.restarts += 1
            card.known = set(card.plugged)

        monkeypatch.setattr(audio, "sd", types.SimpleNamespace(
            InputStream=Stream, _terminate=lambda: None, _initialize=initialize, default=types.SimpleNamespace(device=(0, 0)),
            query_devices=lambda i=None: {"name": "Headset"} if i is not None else [{"name": n, "max_input_channels": 1} for n in card.known]))


@pytest.fixture
def card(monkeypatch):
    return Card(monkeypatch)


def recorder():
    return audio.Recorder({})


def test_a_working_microphone_is_not_opened_again(card):
    r = recorder()
    r.start()
    card.streams[0].deliver(10)
    assert len(r.stop()) == 3200
    card.streams[0].deliver()
    r.start()
    assert len(card.streams) == 1 and card.restarts == 0


def test_a_microphone_that_went_silent_is_opened_again(card):
    """After sleep, or when it was pulled out: the stream still says that it is active."""
    r = recorder()
    r.start()
    r.stop()
    r._last_block = time.monotonic() - 60
    assert card.streams[0].active and r.dead()
    r.start()
    assert len(card.streams) == 2 and card.streams[0].closed and card.restarts == 1 and not r.dead()
    card.streams[1].deliver(5)
    assert len(r.stop()) == 1600


def test_a_headset_plugged_in_later_is_found(card):
    card.known = {"Old one"}
    r = recorder()
    r.start()
    assert card.restarts == 1 and len(card.streams) == 1 and r.recording


def test_no_microphone_at_all_is_an_error_and_works_once_there_is_one(card):
    card.plugged = set()
    r = recorder()
    with pytest.raises(OSError):
        r.start()
    assert not r.recording
    card.plugged = {"New one"}
    r.start()
    assert r.recording


def test_the_user_is_told_once_when_it_is_pulled_out_while_talking(monkeypatch):
    pytest.importorskip("pynput")
    import localflow.__main__ as lf

    app = lf.App.__new__(lf.App)
    played, told = [], []
    monkeypatch.setattr(lf.sounds, "play", lambda name, *a: played.append(name))
    app._volume = lambda: 0
    app.tray = types.SimpleNamespace(notify=lambda text, *a: told.append(text))
    app.pill = types.SimpleNamespace(set_level=lambda level: None)
    app.recorder = types.SimpleNamespace(dead=lambda: True, level=0.3)
    app.state = "listening"
    app._start_level_feed()
    time.sleep(0.3)
    app.state = "processing"
    app._level_thread.join(2)
    assert played == ["error"] and len(told) == 1 and "disconnected" in told[0]
