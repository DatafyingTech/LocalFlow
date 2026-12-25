"""Dictations made faster than the speech engine can follow: each one is kept, in order."""
import time
import types

import pytest

from .test_load_failure import app  # noqa: F401 - the fixture: a real App without hardware

np = pytest.importorskip("numpy")
lf = pytest.importorskip("localflow.__main__")


@pytest.fixture
def quick(app, monkeypatch):  # noqa: F811
    """An app whose nth recording is transcribed as "Word <n>.", in 0.15 s."""
    count = []

    def start(chunked=False):
        rec.recording = True
        count.append(1)

    def stop():
        rec.recording = False
        return np.full(16000, len(count), np.float32)

    def transcribe(audio):
        time.sleep(0.15)
        return f"Word {int(audio[0])}."

    rec = app.recorder
    rec.start, rec.stop, rec.cancel = start, stop, stop
    rec.is_usable, rec.prepare = lambda audio: (True, ""), lambda audio: audio
    app.engine = types.SimpleNamespace(name="whisper", transcribe=transcribe)
    app.cfg["cleanup"]["level"] = app.cfg["cleanup"]["handsfree_level"] = "none"
    app._start_level_feed = lambda: None
    app.ready, app.state, app.pasted = True, "idle", []
    monkeypatch.setattr(lf.sounds, "play", lambda *a: None)
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "Notes")
    monkeypatch.setattr(lf.inject, "resolve_method", lambda *a, **k: "paste")
    monkeypatch.setattr(lf.inject, "inject", lambda text, **k: app.pasted.append(text.strip()) or True)
    return app


def press(app):  # noqa: F811
    app.start_recording()
    assert app.state == "listening"
    time.sleep(0.02)
    app.stop_recording()


def settled(app):  # noqa: F811
    app._queue.join()
    return app.pasted


def test_five_dictations_in_a_row(quick):
    for _ in range(5):
        press(quick)
    assert settled(quick) == [f"Word {n}." for n in range(1, 6)] and quick.state == "done"


def test_a_dictation_finishing_while_the_next_is_recorded_leaves_it_recording(quick):
    press(quick)
    quick.start_recording()
    settled(quick)
    assert quick.state == "listening"
    quick.stop_recording()
    assert settled(quick) == ["Word 1.", "Word 2."]


def test_a_dictation_right_after_hands_free_and_the_other_way_round(quick):
    press(quick)
    quick.toggle_handsfree()
    assert quick.state == "handsfree"
    quick.toggle_handsfree()
    press(quick)
    press(quick)
    assert settled(quick) == ["Word 1.", "Word 2.", "Word 3.", "Word 4."] and quick.state == "done"


def test_the_recording_is_kept_when_something_unexpected_fails(quick, monkeypatch, tmp_path):
    monkeypatch.setattr(lf, "FAILED_AUDIO_DIR", tmp_path / "failed")
    real, left = quick.run_pipeline, [1, 1]

    def run(audio, **kw):
        if left:
            left.pop()
            raise MemoryError
        return real(audio, **kw)

    quick.run_pipeline = run
    for _ in range(3):
        press(quick)
    assert settled(quick) == ["Word 3."]
    kept = sorted((tmp_path / "failed").glob("*.wav"))
    assert len(kept) == 2 and all(p.stat().st_size > 32000 for p in kept)
    assert [str(p) in m for p, (_, m) in zip(kept, quick.tray.notes)] == [True, True]


def test_cancel_drops_only_the_recording_it_was_meant_for(quick):
    press(quick)
    press(quick)
    quick.start_recording()
    quick.cancel()
    press(quick)
    assert settled(quick) == ["Word 1.", "Word 2.", "Word 4."]


def test_a_word_made_up_for_a_noise_is_not_typed(quick, monkeypatch):
    monkeypatch.setattr(lf.voice, "made_up", lambda text, audio: text == "Word 2.")
    for _ in range(3):
        press(quick)
    assert settled(quick) == ["Word 1.", "Word 3."] and quick.state in ("idle", "done")
