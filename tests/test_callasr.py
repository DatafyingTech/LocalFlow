"""Who gets the speech engine, and when: dictation, finished call segments, live text."""
import queue
import threading
import time
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")

from localflow import __main__ as main_mod  # noqa: E402
from localflow import callasr  # noqa: E402
from localflow.callaudio import RATE, Segment  # noqa: E402


class FakeEngine:
    own_thread = False

    def __init__(self):
        self.held = False
        self.calls, self.is_ready, self.waiting, self.recording, self.fail = [], True, False, False, 0

    def prepare(self): pass
    def ready(self): return self.is_ready
    def dictation_waiting(self): return self.waiting
    def dictating(self): return self.recording
    def key_held(self): return self.held

    def partial(self, seg_id, audio):
        self.calls.append(("partial", seg_id))
        return "live"

    def final(self, seg_id, audio):
        if self.fail:
            self.fail -= 1
            raise RuntimeError("secret words")
        self.calls.append(("final", seg_id))
        return "text"


class FakeCall:
    def __init__(self):
        self.open, self.done, self.lost, self.stopped, self.shown = [], [], [], [], []

    def open_segments(self): return self.open
    def finished(self, seg, text, took): self.done.append((seg.id, text))
    def give_up(self, seg, why): self.lost.append(seg.id)
    def engine_stopped(self, stopped): self.stopped.append(stopped)
    def live(self, seg_id, kind, t0, text): self.shown.append((seg_id, text))


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def seg(ident, seconds=2.0, t1=2.0, kind="caller"):
    return Segment(ident, kind, "s", t1 - seconds, t1, np.zeros(int(seconds * RATE), np.int16))


def opened(ident, seconds):
    return (ident, "caller", 0.0, np.zeros(int(seconds * RATE), np.float32))


@pytest.fixture
def decoder():
    """A decoder whose steps the test takes itself."""
    d = callasr.Decoder(FakeEngine(), clock=Clock())
    d.call = FakeCall()
    d._live = d.call
    return d


def test_segments_are_decoded_in_order_and_none_is_skipped(decoder):
    for i in range(5):
        decoder.put(decoder.call, seg(f"s-{i}"))
    decoder.call.open = [opened("o-1", 5)]
    while decoder._queue:
        assert decoder._step()
    assert decoder.engine.calls == [("final", f"s-{i}") for i in range(5)]  # and no live text meanwhile
    assert decoder._step() and decoder.engine.calls[-1] == ("partial", "o-1")


def test_a_waiting_dictation_goes_first(decoder):
    decoder.put(decoder.call, seg("s-1"))
    decoder.engine.waiting = True
    assert not decoder._step() and decoder.engine.calls == []
    decoder.engine.waiting = False
    assert decoder._step()


def test_a_segment_waits_for_the_dictation_key_but_not_for_ever(decoder, monkeypatch):
    monkeypatch.setattr(callasr, "KEY_WAIT_S", 8.0)
    decoder.put(decoder.call, seg("a"))
    decoder._clock.now += 5
    decoder.put(decoder.call, seg("b"))
    decoder.engine.held = True
    assert not decoder._step()
    decoder._clock.now += 4  # "a" has waited 9 s, "b" 4 s
    assert decoder._step() and not decoder._step()
    decoder.engine.held = False
    assert decoder._step() and [d[0] for d in decoder.call.done] == ["a", "b"]


def test_failures_are_counted_per_segment(decoder):
    for ident in "ab":
        decoder.put(decoder.call, seg(ident))
        decoder.engine.fail = 2
        for _ in range(3):
            decoder._step()
            decoder._clock.now += 61
    assert decoder.call.lost == [] and [d[0] for d in decoder.call.done] == ["a", "b"]


def test_segments_wait_until_the_engine_is_loaded(decoder):
    decoder.put(decoder.call, seg("s-1"))
    decoder.engine.is_ready = False
    assert not decoder._step() and decoder.oldest_waiting(decoder.call) == 2.0


def test_live_text_needs_a_second_of_speech_and_rests_in_between(decoder):
    decoder.call.open = [opened("a", 0.5)]
    assert not decoder._step()
    decoder.call.open = [opened("a", 2), opened("b", 2)]
    assert decoder._step() and not decoder._step()
    decoder._clock.now += 1.6
    assert decoder._step()
    assert [c[1] for c in decoder.engine.calls] == ["a", "b"]


def test_no_live_text_while_a_dictation_is_recorded(decoder):
    decoder.call.open = [opened("a", 2)]
    decoder.engine.recording = True
    assert not decoder._step()


def test_a_stopped_engine_keeps_the_segment_and_retries_after_a_minute(decoder, caplog):
    decoder.put(decoder.call, seg("s-1"))
    decoder.engine.fail = 1
    assert not decoder._step() and decoder.call.stopped == [True]
    assert not decoder._step()
    decoder._clock.now += 61
    assert decoder._step() and decoder.call.done == [("s-1", "text")] and decoder.call.stopped[-1] is False
    assert "secret" not in caplog.text


def test_a_segment_that_always_fails_is_skipped_after_three_tries(decoder):
    real = decoder.engine.final

    def final(seg_id, audio):
        if seg_id == "a":
            raise RuntimeError("this one never works")
        return real(seg_id, audio)

    decoder.engine.final = final
    for ident in "abc":
        decoder.put(decoder.call, seg(ident))
    for _ in range(3):
        assert decoder.call.done == []
        decoder._step()
        decoder._clock.now += 61
    decoder._step()
    decoder._step()
    assert decoder.call.lost == ["a"] and [d[0] for d in decoder.call.done] == ["b", "c"]
    assert decoder.call.stopped[-1] is False


@pytest.mark.parametrize("own_thread", [False, True])
def test_errors_are_logged_once_a_minute_and_without_the_text(caplog, own_thread):
    """The message of an error could hold what was said."""
    engine, call = FakeEngine(), FakeCall()
    engine.own_thread = own_thread
    call.open = [] if own_thread else [opened("a", 2)]
    call.finished = engine.partial = lambda *a: {}["secret words"]
    d = callasr.Decoder(engine, clock=Clock())
    d.begin(call)
    if own_thread:
        d.put(call, seg("b"))
    time.sleep(0.5)
    d.end(call)
    assert caplog.text.count("call decoding failed: KeyError") == 1 and "secret" not in caplog.text


def test_an_error_that_keeps_coming_back_is_logged_once_a_minute(caplog):
    engine, call, clock = FakeEngine(), FakeCall(), Clock()
    engine.ready = lambda: {}["secret words"]
    d = callasr.Decoder(engine, clock=clock)
    d.begin(call)
    time.sleep(0.3)
    assert caplog.text.count("call decoding failed: KeyError") == 1
    clock.now += 61
    time.sleep(0.3)
    d.end(call)
    assert caplog.text.count("call decoding failed: KeyError") == 2 and "secret" not in caplog.text


def test_waiting_audio_is_capped_per_side(decoder, monkeypatch):
    monkeypatch.setattr(callasr, "MAX_WAITING_S", 5)
    decoder.put(decoder.call, seg("m-1", kind="me"))
    for i in range(3):
        decoder.put(decoder.call, seg(f"c-{i}"))
    assert decoder.call.lost == ["c-0"]
    assert decoder.abandon(decoder.call) == 6.0 and not decoder._queue


def test_live_text_from_its_own_thread():
    engine = FakeEngine()
    engine.own_thread = True
    d, call = callasr.Decoder(engine), FakeCall()
    call.open = [opened("a", 0.2)]
    d.begin(call)
    deadline = time.time() + 5
    while not call.shown and time.time() < deadline:
        time.sleep(0.01)
    d.end(call)
    assert call.shown == [("a", "live")]


# ---------------------------------------------------------------- the dictation engine
class Speech:
    name = "parakeet"

    def __init__(self, broken=False):
        self.broken, self.unloaded = broken, False

    def load(self): pass
    def unload(self): self.unloaded = True

    def transcribe(self, audio):
        if self.broken:
            raise RuntimeError("CUDA failure 999")
        return "hello"


@pytest.fixture
def app(monkeypatch, tmp_path):
    app = main_mod.App.__new__(main_mod.App)
    app.cfg, app.engine = {"asr": {}}, Speech()
    app.ready, app.paused, app.state, app._queue = True, False, "idle", queue.Queue()
    monkeypatch.setattr(main_mod, "create_engine", lambda cfg: Speech())
    monkeypatch.setattr(main_mod, "FAILED_AUDIO_DIR", tmp_path / "failed")
    app._recover_engine_and_retry = lambda *a: pytest.fail("a call must not use the dictation recovery")
    return app


AUDIO = np.zeros(RATE, np.float32)


def test_a_failed_engine_is_reloaded_once_and_the_segment_retried(app, tmp_path):
    broken = app.engine = Speech(broken=True)
    shared = callasr.SharedEngine(app)
    assert shared.final("s-1", AUDIO) == "hello"
    assert broken.unloaded and app.engine is not broken
    assert not (tmp_path / "failed").exists()


def test_an_engine_that_fails_again_raises(app, monkeypatch, tmp_path):
    app.engine = Speech(broken=True)
    monkeypatch.setattr(main_mod, "create_engine", lambda cfg: Speech(broken=True))
    with pytest.raises(RuntimeError):
        callasr.SharedEngine(app).final("s-1", AUDIO)
    assert not (tmp_path / "failed").exists()


def test_an_engine_that_was_already_replaced_is_not_reloaded_again(app):
    current = app.engine
    app.replace_engine(failed=Speech())
    assert app.engine is current


def test_a_dictation_that_waits_for_the_engine_is_seen(app):
    shared = callasr.SharedEngine(app)
    assert shared.ready() and not shared.dictation_waiting()
    with app.engine_lock():
        t = threading.Thread(target=app._transcribe, args=(AUDIO,), daemon=True)
        t.start()
        deadline = time.time() + 5
        while not shared.dictation_waiting() and time.time() < deadline:
            time.sleep(0.01)
        assert shared.dictation_waiting()
    t.join(5)
    app._queue.put(SimpleNamespace())
    assert shared.dictation_waiting()


@pytest.mark.parametrize("engine, state, waits", [
    (callasr.StreamingEngine, "listening", True),
    (callasr.StreamingEngine, "handsfree", False),  # it can go on for minutes
    (callasr.SharedEngine, "listening", False),  # an NVIDIA card is fast enough
])
def test_when_a_finished_segment_waits_for_the_dictation_key(app, engine, state, waits):
    app.state = state
    d, call = callasr.Decoder(engine(app), clock=Clock()), FakeCall()
    d.put(call, seg("a"))
    assert d._step() is not waits and call.done == ([] if waits else [("a", "hello")])


# ---------------------------------------------------------------- the streaming model
class Recognizer:
    """Hears one letter per 0.1 s."""

    broken = False

    def create_stream(self):
        s = SimpleNamespace(heard=0, waiting=0, peak=0.0)

        def accept(rate, x):
            s.waiting += x.size
            s.peak = float(np.abs(x).max(initial=0))

        s.accept_waveform = accept
        return s

    def is_ready(self, s): return s.waiting >= RATE // 10

    def decode_stream(self, s):
        if self.broken:
            raise RuntimeError("secret words")
        s.waiting -= RATE // 10
        s.heard += 1

    def get_result(self, s): return "x" * s.heard


@pytest.fixture
def streaming(monkeypatch):
    app = SimpleNamespace(cfg={}, _transcribe=lambda audio: "from the dictation engine")
    engine = callasr.StreamingEngine(app)
    monkeypatch.setattr(engine, "_load", Recognizer)
    return engine


def test_streaming_hears_only_what_is_new_and_keeps_segments_apart(streaming):
    streaming.prepare()
    assert streaming.own_thread
    audio = np.zeros(RATE, np.float32)
    assert streaming.partial("a", audio[:3200]) == "xx"
    assert streaming.partial("b", audio[:1600]) == "x"
    assert streaming.partial("a", audio[:4000]) == "xx"
    assert streaming.partial("a", audio[:4800]) == "xxx"
    for i in range(20):
        streaming.partial(f"s{i}", audio[:1600])
    assert len(streaming._streams) == streaming.KEEP
    streaming.prepare()  # the next call starts from nothing, even where segment names repeat
    assert streaming.partial("s19", audio[:1600]) == "x"


@pytest.mark.parametrize("peak, fed", [(0.005, 0.5), (0.9, 0.9), (1e-6, 1e-4)])
def test_quiet_speech_is_raised_for_the_streaming_model(streaming, peak, fed):
    streaming.prepare()
    streaming.partial("a", np.full(1600, peak, np.float32))
    assert streaming._streams["a"][0].peak == pytest.approx(fed, rel=0.01)


def test_without_the_model_live_text_comes_from_the_dictation_engine(streaming, monkeypatch, caplog):
    caplog.set_level("INFO")

    def missing():
        raise FileNotFoundError("not downloaded")

    load, streaming._load = streaming._load, missing
    streaming.prepare()
    streaming.prepare()
    assert not streaming.own_thread and streaming.partial("a", np.zeros(RATE)) == "from the dictation engine"
    assert caplog.text.count("not downloaded") == 1
    streaming._load = load  # downloaded since
    streaming.prepare()
    assert streaming.own_thread


def test_a_failing_streaming_model_hands_over_without_logging_text(streaming, caplog):
    caplog.set_level("DEBUG")
    streaming.prepare()
    streaming._recognizer.broken = True
    assert streaming.partial("a", np.zeros(RATE, np.float32)) == "" and not streaming.own_thread
    assert streaming.partial("a", np.zeros(RATE, np.float32)) == "from the dictation engine"
    assert "RuntimeError" in caplog.text and "secret" not in caplog.text


def test_the_live_thread_of_the_next_call_waits_for_the_last_one(streaming):
    busy, release, order = threading.Event(), threading.Event(), []

    def partial(seg_id, audio):
        order.append(seg_id)
        if seg_id == "first":
            busy.set()
            release.wait(10)
            order.append("first done")
        return "text"

    streaming.partial = partial
    streaming.ready = lambda: False
    decoder = callasr.Decoder(streaming)
    first, second = FakeCall(), FakeCall()
    first.open = [("first", "me", 0.0, np.zeros(RATE))]
    second.open = [("second", "me", 0.0, np.zeros(RATE))]
    decoder.begin(first)
    assert busy.wait(10)
    decoder.end(first)
    decoder.begin(second)
    time.sleep(0.1)
    assert order == ["first"]
    release.set()
    deadline = time.time() + 10
    while not second.shown and time.time() < deadline:
        time.sleep(0.01)
    decoder.end(second)
    assert order[:3] == ["first", "first done", "second"]
