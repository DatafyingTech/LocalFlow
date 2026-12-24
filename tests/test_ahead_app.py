"""The app transcribes a recording while it is made: key down to text, cancelling, failing engines."""
import threading
import time
import types

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("pynput")
pytest.importorskip("sounddevice")

import localflow.__main__ as lf  # noqa: E402
from localflow.audio import Recorder  # noqa: E402

from .test_ahead import Speech, long_script  # noqa: E402
from .test_load_failure import FakeRecorder, app  # noqa: E402,F401


class Engine:
    name = "parakeet"
    in_pieces = can_stop = True
    window_s = 0.0

    def __init__(self, speech, card=True):
        self.speech, self.card, self.fail, self.calls = speech, card, 0, []
        self.woke, self.gate = 0, None

    def on_gpu(self): return self.card
    def load(self): pass
    def warmup(self): return 0.0
    def unload(self): pass
    def wake(self): self.woke += 1

    def transcribe(self, audio, stop=None):
        self.calls.append((threading.current_thread().name, audio.size / 16000))
        while self.gate is not None and not self.gate.is_set() and stop is not None:
            if stop.is_set():
                raise lf.Stopped
            time.sleep(0.002)
        if self.fail:
            self.fail -= 1
            raise RuntimeError("CUDA failure 999")
        return self.speech.decode(audio)


@pytest.fixture
def talk(app, monkeypatch, tmp_path):  # noqa: F811
    """`talk.hold(speech)` feeds it to the recorder, ten times as fast as it was spoken."""
    rec = app.recorder = Recorder({**app.cfg["audio"], "normalize": False, "preroll_ms": 20})
    rec.ensure_open = lambda: None
    rec.on_chunk, rec.on_max_duration = app._on_chunk, app._on_max_duration
    monkeypatch.setattr(lf, "FAILED_AUDIO_DIR", tmp_path / "failed")
    monkeypatch.setattr(lf.sounds, "play", lambda *a: None)
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "Notes")
    monkeypatch.setattr(lf.inject, "resolve_method", lambda *a, **k: "paste")
    monkeypatch.setattr(lf.inject, "inject", lambda text, **k: app.pasted.append(text.strip()) or True)
    app.cfg["cleanup"].update(level="none", handsfree_level="none", rules=False)
    app._start_level_feed = lambda: None
    app.ready, app.state, app.pasted = True, "idle", []

    def play(audio, speed=10):
        for i in range(0, audio.size - 319, 320):
            rec._callback(audio[i: i + 320, None], 320, None, None)
            if i % (320 * speed) == 0:
                time.sleep(0.02)

    app.play = play
    app.use = lambda speech, **k: setattr(app, "engine", Engine(speech, **k)) or app.engine
    return app


def done(app):  # noqa: F811
    app._queue.join()
    return app.pasted


def test_a_long_dictation_is_mostly_done_when_the_key_is_released(talk):
    s = Speech(long_script(1, sentences=20))
    engine = talk.use(s)
    talk.start_recording()
    talk.play(s.audio)
    time.sleep(0.1)
    before = len(engine.calls)
    talk.stop_recording()
    assert done(talk) == [s.text]
    assert before >= 2 and sum(sec for _, sec in engine.calls[before:]) <= 20
    assert engine.woke >= 1 and talk._ahead is None and talk.state == "done"


def test_hands_free_too(talk):
    s = Speech(long_script(2, sentences=20))
    engine = talk.use(s)
    talk.toggle_handsfree()
    talk.play(s.audio)
    talk.toggle_handsfree()
    assert done(talk) == [s.text] and "ahead" in {n for n, _ in engine.calls}


def test_a_held_key_that_becomes_hands_free_goes_on(talk):
    s = Speech(long_script(4, sentences=12))
    talk.use(s)
    talk.start_recording()
    talk.play(s.audio[: 16000 * 5])
    talk.toggle_handsfree()
    talk.play(s.audio[16000 * 5:])
    talk.toggle_handsfree()
    assert done(talk) == [s.text]


def test_the_mode_that_pastes_at_each_pause_works_as_before(talk):
    s = Speech("one two. | three four. |", pause=1.0)
    talk.cfg["audio"]["handsfree_mode"] = "chunked"
    engine = talk.use(s)
    talk.start_recording()
    talk.toggle_handsfree()
    assert talk._ahead is None
    talk.play(s.audio)
    talk.toggle_handsfree()
    assert [t.lower() for t in done(talk)] == ["one two.", "three four."]
    assert {n for n, _ in engine.calls} == {"pipeline"}


def test_a_short_dictation_on_the_processor_is_left_for_the_end(talk):
    s = Speech("Send it | to Sarah. |")
    engine = talk.use(s, card=False)
    talk.start_recording()
    talk.play(s.audio)
    talk.stop_recording()
    assert done(talk) == [s.text] and [n for n, _ in engine.calls] == ["pipeline"] and engine.woke == 0


def test_cancel_drops_the_recording_and_what_was_transcribed_of_it(talk):
    s = Speech(long_script(5, sentences=6))
    engine = talk.use(s)
    engine.gate = threading.Event()  # a transcription never ends by itself
    talk.start_recording()
    talk.play(s.audio)
    assert engine.calls
    t = time.perf_counter()
    talk.cancel()
    assert time.perf_counter() - t < 0.1 and talk.state == "idle"
    engine.gate = None
    after = Speech("Next one. |")
    engine.speech = after
    talk.start_recording()
    talk.play(after.audio)
    talk.stop_recording()
    assert done(talk) == ["Next one."]
    assert not talk.engine_lock().locked()


def test_a_recording_that_waits_its_turn_hears_nothing_of_the_next_one(talk):
    s = Speech(long_script(5, sentences=10))
    talk.use(s)
    half = s.audio.size // 640 * 320
    with talk._pipe_lock:  # something else is being worked on
        for part in (s.audio[:half], s.audio[half:]):
            talk.start_recording()
            talk.play(part, speed=40)
            talk.stop_recording()
    first, second = done(talk)
    assert " ".join([first, second]).lower().replace("mumble", "").count("w") == len(s.words)
    assert first.split()[:9] == s.words[:9] and second.split()[-9:] == s.words[-9:]


def test_a_tap_leaves_nothing_behind(talk):
    talk.use(Speech("a |"))
    talk.start_recording()
    ahead = talk._ahead
    talk.stop_recording(held_ms=100)
    assert talk._ahead is None and ahead._closed.is_set() and talk.recorder.blocks(0, talk.recorder.number) == []


def test_an_engine_that_dies_during_the_recording_costs_no_words(talk, monkeypatch):
    s = Speech(long_script(6, sentences=15))
    engine = talk.use(s)
    monkeypatch.setattr(lf, "create_engine", lambda cfg: Engine(s))
    engine.fail = 99
    talk.start_recording()
    talk.play(s.audio)
    talk.stop_recording()
    assert done(talk) == [s.text] and talk.engine is not engine


def test_the_processor_takes_over_when_the_card_is_gone(talk, monkeypatch):
    s = Speech(long_script(7, sentences=15))
    talk.use(s).fail = 99

    def create(cfg, cpu_only=False):
        engine = Engine(s, card=not cpu_only)
        engine.fail = 0 if cpu_only else 99
        return engine

    monkeypatch.setattr(lf, "create_engine", create)
    talk.start_recording()
    talk.play(s.audio)
    talk.stop_recording()
    assert done(talk) == [s.text]


def test_the_user_is_told_when_it_takes_long(talk, monkeypatch):
    monkeypatch.setattr(lf, "PATIENCE_S", 0.1)
    s = Speech("Hello there. |")
    engine = talk.use(s)
    decode = s.decode
    s.decode = lambda audio, stop=None: time.sleep(0.3) or decode(audio)
    talk.start_recording()
    talk.play(s.audio)
    talk.stop_recording()
    assert done(talk) == ["Hello there."] and "Still working" in talk.tray.notes[-1][1]
    s.decode, talk.tray.notes = decode, []
    talk.start_recording()
    talk.play(s.audio)
    talk.stop_recording()
    done(talk)
    time.sleep(0.2)
    assert talk.tray.notes == [] and engine.calls


def test_a_phone_request_goes_first(talk):
    s = Speech(long_script(8, sentences=4))
    engine = talk.use(s)
    with talk._pipe_lock:
        talk.start_recording()
        talk.play(s.audio)
        assert engine.calls == [] and engine.woke == 0
    time.sleep(0.2)
    assert engine.calls
    talk.stop_recording()
    assert done(talk) == [s.text]


def test_a_phone_request_does_not_wait_for_a_recording_in_progress(talk):
    s = Speech(long_script(8, sentences=4))
    engine = talk.use(s)
    engine.gate = threading.Event()
    talk.start_recording()
    talk.play(s.audio)
    assert engine.calls and talk.engine_lock().locked()
    phone = Speech("From the phone. |")
    gate, engine.gate = engine.gate, None  # what comes next is quick
    engine.speech = phone
    with talk._pipe_lock:
        t = time.perf_counter()
        assert talk.dictate_remote(phone.audio, "ptt", None, "Messages").text == "From the phone."
        assert time.perf_counter() - t < 1
    engine.speech = s
    gate.set()
    talk.stop_recording()
    assert done(talk) == [s.text]


def test_the_card_is_awake_when_the_phone_has_finished_recording(talk):
    s = Speech("From the phone. |")
    engine = talk.use(s)
    talk._llm_off = lambda: "a test"  # without Ollama, Windows takes two seconds to say that nobody answers
    talk.warm_remote()
    time.sleep(0.1)
    assert engine.woke >= 1
    awake = talk._awake
    talk.dictate_remote(s.audio, "ptt", None, "Messages")
    assert talk._awake is None and awake._closed.is_set()
    talk.use(s, card=False)
    talk.warm_remote()
    assert talk._awake is None


def test_the_card_is_pushed_until_it_is_awake(talk, monkeypatch):
    engine = talk.use(Speech("a |"))
    clock = [0.0]
    monkeypatch.setattr(lf.time, "perf_counter", lambda: clock[0])
    takes = []
    engine.wake = lambda: clock.__setitem__(0, clock[0] + takes.pop(0))
    takes[:] = [0.200] + [0.025] * 7
    talk._learn_quick()
    assert talk._quick_s == pytest.approx(0.025)
    takes[:] = [0.200, 0.150, 0.026, 0.040, 0.180, 0.025]
    assert [talk._wake_card() for _ in range(6)] == [0, 0, lf.WAKE_EVERY_S, lf.WAKE_EVERY_S, 0, lf.WAKE_EVERY_S]
    takes[:] = [0.4] * 6  # a game has the card: no use pushing
    assert [talk._wake_card() for _ in range(6)] == [0, 0, 0, lf.WAKE_EVERY_S, lf.WAKE_EVERY_S, lf.WAKE_EVERY_S]
    with talk.engine_lock():
        assert talk._wake_card() == lf.WAKE_EVERY_S
    engine.card = False  # the processor stands in: its zero seconds are no yardstick
    assert talk._wake_card() == lf.WAKE_EVERY_S and talk._quick_s == pytest.approx(0.025) and takes == []


def test_a_failed_reload_does_not_keep_the_old_engine_in_memory(talk, monkeypatch):
    seen = []

    class Broken(Engine):
        def transcribe(self, audio, stop=None):
            big = types.SimpleNamespace(model="3 GB")  # noqa: F841 - what a frame of the traceback would hold
            raise RuntimeError("CUDA failure 999")

    def create(cfg):
        import sys

        seen.append(sys.exc_info()[1].__traceback__ if sys.exc_info()[1] else None)
        return Engine(s)

    s = Speech("Hello there.")
    talk.engine = Broken(s)
    monkeypatch.setattr(lf, "create_engine", create)
    assert talk._speech_to_text(s.audio, None)[0] == "Hello there."
    assert seen == [None]


@pytest.mark.parametrize("card, ms, seconds, words", [
    (True, 1500, 5, "GPU"), (True, 900, 5, ""), (False, 1500, 30, ""), (False, 4000, 5, "processor")])
def test_what_the_log_says_about_a_slow_transcription(talk, caplog, card, ms, seconds, words):
    talk.use(Speech("Hello. |"), card=card)
    talk._speech_to_text = lambda audio, ahead: ("Hello.", float(ms))
    talk.run_pipeline(np.full(16000 * seconds, 0.1, np.float32))
    said = [r.getMessage() for r in caplog.records if "slow transcription" in r.getMessage()]
    assert (words in said[0] and ("GPU" in said[0]) == card) if words else not said
