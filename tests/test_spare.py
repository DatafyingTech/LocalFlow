"""The processor stands in for a graphics card that is full, slow or broken."""
import threading
import time

import pytest

np = pytest.importorskip("numpy")

from localflow import asr, gpu, spare  # noqa: E402
from localflow.ahead import Stopped  # noqa: E402
from localflow.spare import WithSpare  # noqa: E402

AUDIO = np.zeros(16000, np.float32)


class Model:
    in_pieces = can_stop = True
    window_s = 20.0
    name, quant = "parakeet", None

    def __init__(self, text, card):
        self.text, self.card, self.loaded, self.loads, self.runs = text, card, False, 0, 0
        self.block, self.error, self.load_error, self.stopped = None, None, None, False

    def load(self):
        self.loads += 1
        if self.load_error:
            raise self.load_error
        self.loaded = True

    def unload(self): self.loaded = False
    def warmup(self): return 1.0
    def on_gpu(self): return self.card
    def providers(self): return {"encoder": ["CUDA" if self.card else "CPU"]}
    def wake(self): self.transcribe(AUDIO)

    def transcribe(self, audio, stop=None):
        assert self.loaded
        self.runs += 1
        while self.block is not None and not self.block.is_set():
            if stop is not None and stop.is_set():
                self.stopped = True
                raise Stopped
            time.sleep(0.002)
        if self.error:
            raise self.error
        return self.text


@pytest.fixture
def pair(monkeypatch):
    for name, value in dict(PATIENCE_S=0.1, PATIENCE_PER_S=0.0, CHECK_S=0.01, AWAY_S=0.05, MAX_AWAY_S=0.2,
                            AGAIN_S=(0.05, 0.05, 0.05)).items():
        monkeypatch.setattr(spare, name, value)
    made = []

    def make_spare():
        made.append(Model("from the processor", False))
        return made[-1]

    e = WithSpare(Model("from the card", True), make_spare, lambda: e.free, 3000)
    e._stay_s, e.free, e.made = 0.05, 8000, made
    yield e
    e._round += 1  # ends its thread


def until(true):
    deadline = time.monotonic() + 5
    while not true() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert true()


def test_the_card_does_the_work_while_it_is_well(pair):
    pair.load()
    assert pair.warmup() == 1.0 and pair.transcribe(AUDIO) == "from the card"
    assert pair.on_gpu() and pair.made == [] and pair.window_s == 20.0 and pair.quant is None and pair.can_stop
    assert pair.providers() == {"encoder": ["CUDA"]}


def test_a_card_that_hangs_costs_a_moment_and_no_words(pair):
    pair.load()
    pair.free = 100
    pair._card.block = threading.Event()  # never set
    t = time.perf_counter()
    assert pair.transcribe(AUDIO) == "from the processor"
    assert time.perf_counter() - t < 1 and not pair.on_gpu()
    until(lambda: not pair._card.loaded)  # its memory is free for the game
    assert pair._card.stopped and pair._card.runs == 1
    assert pair.transcribe(AUDIO) == "from the processor" and len(pair.made) == 1


def test_a_card_that_is_late_but_first_is_kept(pair):
    pair.load()
    slow = threading.Event()

    def make():
        slow.wait(5)  # the other model is still loading
        pair.made.append(Model("from the processor", False))
        return pair.made[-1]

    pair._make_spare = make
    pair._card.block = threading.Event()
    threading.Timer(0.2, pair._card.block.set).start()
    assert pair.transcribe(AUDIO) == "from the card" and pair.on_gpu() and pair._card.loaded
    slow.set()
    until(lambda: pair._spare is None)  # and the other one does not stay in memory
    assert pair.transcribe(AUDIO) == "from the card"


def test_a_late_card_at_the_key_press_is_kept_too(pair):
    pair.load()
    pair._card.block = threading.Event()
    slow = threading.Event()
    make = pair._make_spare
    pair._make_spare = lambda: (slow.wait(5), make())[1]
    threading.Timer(0.2, pair._card.block.set).start()
    pair.wake()
    slow.set()
    assert pair.on_gpu() and pair.transcribe(AUDIO) == "from the card"


def test_it_is_noticed_at_the_key_press(pair):
    pair.load()
    pair.free = 100
    pair._card.block = threading.Event()
    pair.wake()
    assert len(pair.made) == 1 and pair.made[0].loaded and not pair.on_gpu()
    pair._card.block.set()
    assert pair.transcribe(AUDIO) == "from the processor"


def test_back_on_the_card_when_there_is_room_for_a_while(pair):
    pair.load()
    pair.free = 100
    pair._card.block = threading.Event()
    pair.transcribe(AUDIO)
    pair._card.block.set()
    until(lambda: not pair._card.loaded)
    pair.free = 3500  # it would fit, with too little left for others
    time.sleep(0.3)
    assert not pair.on_gpu() and pair._card.loads == 1
    pair.free = 6000
    until(pair.on_gpu)
    assert pair.transcribe(AUDIO) == "from the card" and pair._spare is None and pair._card.loads == 2


def test_a_card_that_is_no_better_is_left_again_and_for_longer(pair):
    pair.load()
    pair._card.error = RuntimeError("CUDA failure 999")
    assert pair.transcribe(AUDIO) == "from the processor"
    until(lambda: pair._card.loads >= 3)
    assert not pair.on_gpu() and pair._stay_s == 0.2
    pair._card.error = None
    until(pair.on_gpu)


def test_a_failure_goes_to_the_processor_with_the_same_audio(pair):
    pair.load()
    pair._card.error = error = RuntimeError("CUDA failure 999")
    pair.free = None  # the driver does not say
    assert pair.transcribe(AUDIO) == "from the processor" and error.__traceback__ is None


def test_when_both_fail_the_caller_hears_of_it(pair):
    pair.load()
    pair._card.error = RuntimeError("CUDA failure 999")

    def broken():
        raise OSError("no model")

    pair._make_spare = broken
    with pytest.raises(OSError):
        pair.transcribe(AUDIO)


def test_a_caller_who_stops_is_not_sent_to_the_processor(pair):
    pair.load()
    pair._card.block = threading.Event()
    stop = asr.Stop()
    threading.Timer(0.03, stop.set).start()
    with pytest.raises(Stopped):
        pair.transcribe(AUDIO, stop)
    assert pair.on_gpu() and pair.made == []


def test_a_full_card_at_the_start(pair):
    pair.free = 500
    pair.load()
    assert pair._card.loads == 0 and not pair.on_gpu() and pair.warmup() == 1.0
    assert pair.transcribe(AUDIO) == "from the processor"
    pair.free = 9000
    until(pair.on_gpu)


def test_a_card_without_room_while_loading(pair):
    pair._card.load_error = RuntimeError("BFCArena: Available memory of 1 is smaller than requested bytes of 2")
    pair.free = 4500
    pair.load()
    assert pair.transcribe(AUDIO) == "from the processor"


def test_a_missing_model_is_still_reported(pair):
    pair._card.load_error = FileNotFoundError("offline")
    with pytest.raises(FileNotFoundError):
        pair.load()


def test_pause_frees_both_and_nothing_comes_back_by_itself(pair):
    pair.load()
    pair.free = 100
    pair._card.error = RuntimeError("x")
    pair.transcribe(AUDIO)
    pair._card.error = None
    pair.unload()
    pair.free = 8000
    loads = pair._card.loads
    time.sleep(0.3)
    assert not pair._card.loaded and pair._card.loads == loads and not pair.made[0].loaded
    pair.load()
    assert pair.transcribe(AUDIO) == "from the card"


def test_pause_while_the_model_is_on_its_way_back(pair):
    pair.load()
    loading, go_on, load = threading.Event(), threading.Event(), pair._card.load
    pair._card.load = lambda: (loading.set(), go_on.wait(5), load())
    pair._card.error = RuntimeError("x")
    pair.transcribe(AUDIO)
    pair._card.error = None
    assert loading.wait(5)
    threading.Timer(0.05, go_on.set).start()
    pair.unload()
    time.sleep(0.1)
    assert not pair._card.loaded


def slow_once(pair, seconds=0.3):
    """The card is busy with something else for a moment, and the processor wins."""
    pair._card.block = threading.Event()
    threading.Timer(seconds, pair._card.block.set).start()
    assert pair.transcribe(AUDIO) == "from the processor" and not pair.on_gpu()


def test_a_card_that_was_only_busy_is_back_within_a_moment(pair, monkeypatch):
    monkeypatch.setattr(spare, "AWAY_S", 60.0)
    monkeypatch.setattr(spare, "AGAIN_S", (0.1,) * 20)
    pair._stay_s = 60.0
    pair.load()
    slow_once(pair)
    until(pair.on_gpu)
    assert pair._card.loads == 1 and pair._card.loaded  # it never left the card
    monkeypatch.setattr(spare, "PATIENCE_S", 5.0)
    assert pair.transcribe(AUDIO) == "from the card" and pair._spare is not None  # which is ready if it happens again


def test_a_card_that_stops_at_once_when_told_to_is_not_taken_for_broken(pair, monkeypatch):
    give_up, away = spare._Stop.give_up, []

    def and_wait(self):
        give_up(self)
        pair._running.wait(5)  # the run on the card is over before the next line of `_race`

    monkeypatch.setattr(spare._Stop, "give_up", and_wait)
    monkeypatch.setattr(pair, "_go_away", lambda busy=False: away.append(busy))
    pair.load()
    pair._card.block = threading.Event()
    assert pair.transcribe(AUDIO) == "from the processor" and away == [True]


def test_a_card_that_is_slow_again_at_once_is_left_for_long(pair, monkeypatch):
    monkeypatch.setattr(spare, "AWAY_S", 60.0)
    pair._stay_s = 60.0
    pair.load()
    slow_once(pair)
    until(pair.on_gpu)
    slow_once(pair)
    until(lambda: not pair._card.loaded)
    time.sleep(0.3)
    assert not pair.on_gpu() and pair._card.loads == 1


@pytest.mark.parametrize("trouble", ["full", "stays slow", "hangs", "fails"])
def test_a_card_in_real_trouble_is_left_alone(pair, monkeypatch, trouble):
    monkeypatch.setattr(spare, "AWAY_S", 60.0)
    pair._stay_s = 60.0
    pair.load()
    if trouble == "full":
        pair.free = 100
        slow_once(pair)
    elif trouble == "stays slow":
        slow_once(pair, 0.15)
        pair._card.wake = lambda: time.sleep(0.05)
    elif trouble == "hangs":
        pair._wait_for_card = lambda: None  # 60 s in real life
        pair._card.block = threading.Event()
        pair._card.transcribe = lambda audio, stop=None: pair._card.block.wait(20)
        assert pair.transcribe(AUDIO) == "from the processor"
    else:
        pair._card.error = RuntimeError("CUDA failure 999")
        assert pair.transcribe(AUDIO) == "from the processor"
    until(lambda: not pair._card.loaded)
    time.sleep(0.2)
    assert not pair.on_gpu() and pair._card.loads == 1
    if trouble == "hangs":
        pair._card.block.set()


def test_pause_while_a_busy_card_is_being_tried(pair, monkeypatch):
    monkeypatch.setattr(spare, "AGAIN_S", (0.2,))
    pair.load()
    slow_once(pair, 0.15)
    pair.unload()
    time.sleep(0.4)
    assert not pair._card.loaded and pair._card.loads == 1


def test_which_engine_is_made(nvidia, monkeypatch):
    from localflow import config

    cfg = {"asr": {**config.DEFAULTS["asr"], "engine": "parakeet"}}
    monkeypatch.setattr(asr, "model_is_cached", lambda c: True)
    e = asr.create_engine(cfg)
    assert isinstance(e, WithSpare) and e.name == "parakeet" and e.quant is None and e.need_mb > 2500
    small = e._make_spare()
    assert small.quant == "int8" and small.cpu_only
    monkeypatch.setattr(asr, "model_is_cached", lambda c: False)
    assert e._make_spare().quant is None  # nothing is downloaded for it
    assert isinstance(asr.create_engine(cfg, cpu_only=True), asr.ParakeetEngine)
    nvidia(False)
    assert isinstance(asr.create_engine(cfg), asr.ParakeetEngine)


def test_free_memory_is_a_number_or_unknown():
    free = gpu.free_mb()
    assert free is None or 0 <= free < 1_000_000


def test_a_stop_ends_both(pair):
    from types import SimpleNamespace

    stop = asr.Stop()
    card, processor = SimpleNamespace(terminate=False), SimpleNamespace(terminate=False)
    spare._Stop(stop).attach(card)
    spare._Stop(stop).attach(processor)
    stop.set()
    assert card.terminate and processor.terminate
    with pytest.raises(Stopped):
        spare._Stop(stop).attach(SimpleNamespace())
