"""The Cohere speech model: which engine is used where, its guards, and Parakeet as the way back."""
import hashlib
import sys
import time
import types

import pytest

np = pytest.importorskip("numpy")
yaml = pytest.importorskip("yaml")

from localflow import asr, cohere, config, modelfetch  # noqa: E402
from localflow.ahead import Stopped, Timed  # noqa: E402
from localflow.cohere import CohereEngine, Unsure, WithParakeet  # noqa: E402
from localflow.spare import WithSpare  # noqa: E402

SPEECH = np.full(32000, 0.1, np.float32)


def cfg(tmp_path, engine="auto"):
    return {"asr": {**config.DEFAULTS["asr"], "engine": engine, "models_dir": str(tmp_path)}}


@pytest.fixture
def disk(monkeypatch, tmp_path):
    """Which models are on disk, and whether the package is installed."""
    have = types.SimpleNamespace(cohere=True, parakeet=True, package=True, fetched=[])
    monkeypatch.setattr(cohere, "installed", lambda: have.package)
    monkeypatch.setattr(asr, "parakeet_is_cached", lambda c: have.parakeet)
    monkeypatch.setattr(modelfetch, "find", lambda c, m: tmp_path if m is not modelfetch.COHERE or have.cohere else None)
    return have


# ---------------------------------------------------------------- which engine
def test_auto_is_cohere_with_a_card_and_parakeet_without(disk, nvidia, tmp_path):
    assert asr.engine_name(cfg(tmp_path)) == "cohere"
    nvidia(False)
    assert asr.engine_name(cfg(tmp_path)) == "parakeet"
    assert asr.engine_name(cfg(tmp_path, "cohere")) == "cohere"


def test_one_constant_decides_for_computers_without_a_card(disk, nvidia, tmp_path, monkeypatch):
    nvidia(False)
    monkeypatch.setattr(asr, "AUTO_WITHOUT_CARD", "cohere")
    assert asr.engine_name(cfg(tmp_path)) == "cohere"
    assert isinstance(asr.create_engine(cfg(tmp_path)), WithParakeet)


@pytest.mark.parametrize("package, model, parakeet, want", [
    (True, True, True, "cohere"),
    (True, False, True, "parakeet"),  # an update, offline: it goes on working
    (True, False, False, "cohere"),  # a new install downloads it
    (False, False, True, "parakeet"),
    (False, True, False, "parakeet"),
])
def test_parakeet_stands_in_until_cohere_is_there(disk, tmp_path, package, model, parakeet, want):
    disk.package, disk.cohere, disk.parakeet = package, model, parakeet
    assert asr.engine_name(cfg(tmp_path)) == want
    assert (modelfetch.COHERE in modelfetch.missing(cfg(tmp_path))) == (package and not model)


@pytest.mark.parametrize("engine", ["parakeet", "whisper"])
def test_a_choice_is_respected_and_nothing_is_downloaded_for_it(disk, tmp_path, engine):
    disk.cohere = False
    assert asr.engine_name(cfg(tmp_path, engine)) == engine and modelfetch.missing(cfg(tmp_path, engine)) == []


def test_how_the_engine_is_put_together(disk, nvidia, tmp_path):
    e = asr.create_engine(cfg(tmp_path))
    assert isinstance(e, WithParakeet) and isinstance(e._first, WithSpare) and e.name == "cohere" and e.in_pieces
    assert e._first._make_spare().cpu_only and e._first.need_mb < 1000
    assert e._make(False).name == "parakeet" and isinstance(e._make(False), WithSpare)
    assert e._make(True).cpu_only  # to help out it takes no memory of the card
    assert isinstance(asr.create_engine(cfg(tmp_path), cpu_only=True)._first, CohereEngine)


# ---------------------------------------------------------------- the config file of an older version
OLD = """# LocalFlow configuration.
asr:
  engine: parakeet
  parakeet_model: nemo-parakeet-tdt-0.6b-v2
cleanup:
  level: medium
"""


def test_a_choice_nobody_made_becomes_auto_once(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(OLD, encoding="utf-8")
    c = config.load(path)
    assert c["asr"]["engine"] == "auto" and c["cleanup"]["level"] == "medium"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# LocalFlow configuration.") and "  engine: auto" in text
    path.write_text(text.replace("engine: auto", "engine: parakeet"), encoding="utf-8")  # now it is one
    assert config.load(path)["asr"]["engine"] == "parakeet"
    config.save(config.load(path), path)
    assert config.load(path)["asr"]["engine"] == "parakeet"


@pytest.mark.parametrize("asr_part, want", [
    ("  engine: whisper\n", "whisper"),
    ("  engine: parakeet\n  parakeet_model: nemo-parakeet-tdt-0.6b-v3\n", "parakeet"),  # another language model
    ("  engine: 'parakeet'\n", "auto"),
    ("  language: en\n", "auto"),
])
def test_what_an_update_does_to_the_engine(tmp_path, asr_part, want):
    path = tmp_path / "config.yaml"
    path.write_text("asr:\n" + asr_part, encoding="utf-8")
    for _ in range(2):
        assert config.load(path)["asr"]["engine"] == want


def test_an_unusual_layout_is_updated_too(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("{asr: {engine: parakeet}, cleanup: {level: none}}", encoding="utf-8")
    assert config.load(path)["asr"]["engine"] == "auto"
    again = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert again["asr"]["engine"] == "auto" and again["cleanup"] == {"level": "none"} and again["config_version"] == 2


def test_a_config_that_cannot_be_written_still_loads(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text(OLD, encoding="utf-8")

    def refuse(*a):
        raise PermissionError

    monkeypatch.setattr(config.os, "replace", refuse)
    assert config.load(path)["asr"]["engine"] == "auto" and path.read_text(encoding="utf-8") == OLD


# ---------------------------------------------------------------- the engine, with a stand-in for the package
class Aborted(RuntimeError): pass
class OutputTruncated(RuntimeError): pass
class OutputRepetition(OutputTruncated): pass


@pytest.fixture
def package(monkeypatch, disk, tmp_path):
    lib = types.ModuleType("transcribe_cpp")
    lib.__version__, lib.vulkan, lib.runs, lib.models = "0.6.0", True, [], []
    lib.answer, lib.during, lib.aligned = "Hello there.", None, None

    class Session:
        def __init__(self, n_threads): self.n_threads, self.cancelled, self.closed = n_threads, False, False
        def cancel(self): self.cancelled = True
        def close(self): self.closed = True

        def run(self, audio, **options):
            lib.runs.append((audio.size, options))
            if lib.during:
                lib.during(self)
            if isinstance(lib.answer, Exception):
                raise lib.answer
            words = [types.SimpleNamespace(text=w, t0_ms=100 * i) for i, w in enumerate(lib.answer.split())]
            return types.SimpleNamespace(text=lib.answer, words=words[: lib.aligned])

    class Model:
        def __init__(self, path, backend, device):
            self.path, self.backend, self.device, self.closed = path, backend, device, False
            lib.models.append(self)

        def session(self, n_threads): return Session(n_threads)
        def close(self): self.closed = True

    def device(name, kind): return types.SimpleNamespace(name=name, description=name, kind=kind)

    lib.Model, lib.backend_available = Model, lambda name: lib.vulkan
    lib.backends = lambda: [device("Intel(R) UHD Graphics", "vulkan"), device("NVIDIA GeForce RTX 4070", "vulkan"), device("CPU", "cpu")]
    lib.errors = types.SimpleNamespace(Aborted=Aborted, OutputTruncated=OutputTruncated)
    monkeypatch.setitem(sys.modules, "transcribe_cpp", lib)
    monkeypatch.setattr(cohere, "setup_hf_cache", lambda c: None)
    return lib


def test_on_the_right_card(package, tmp_path):
    e = CohereEngine(cfg(tmp_path))
    e.load()
    model = package.models[0]
    assert model.backend == "vulkan" and model.device.name.startswith("NVIDIA") and e.on_gpu() and e.warmup() >= 0
    assert e.transcribe(SPEECH) == "Hello there."
    assert package.runs[-1] == (32000, {"language": "en", "transcript_style": "verbatim", "timestamps": "word"})
    session = e._session
    e.unload()
    assert model.closed and session.closed and not e.on_gpu()


def test_word_times_come_with_the_text(package, tmp_path):
    e = CohereEngine(cfg(tmp_path))
    e.load()
    package.answer = "Meet me at 4.30 p.m. today."
    said = e.transcribe(SPEECH)
    assert said == "Meet me at 4:30 p.m. today." and said.times == [0.0, 0.1, 0.2, 0.3, 0.4, 0.5]
    package.aligned = 3  # the package could not place every word
    assert e.transcribe(SPEECH).times is None


def test_on_the_processor(package, nvidia, tmp_path, monkeypatch):
    monkeypatch.setattr(cohere.cpu, "cores", lambda: (2, 10))
    e = CohereEngine(cfg(tmp_path), cpu_only=True)
    e.load()
    assert package.models[0].backend == "cpu" and e._session.n_threads == 2 and not e.on_gpu()
    before = len(package.runs)
    e.wake()
    assert len(package.runs) == before


def test_silence_is_never_given_to_the_model(package, tmp_path):
    e = CohereEngine(cfg(tmp_path))
    e.load()
    for audio in (np.zeros(48000, np.float32), np.full(48000, 5e-4, np.float32), np.full(800, 0.5, np.float32),
                  np.zeros(0, np.float32)):
        assert e.transcribe(audio) == ""
    assert package.runs == []


@pytest.mark.parametrize("answer", [OutputRepetition("the the the"), OutputTruncated("cap"), "the " * 60, "word " * 20])
def test_an_answer_that_cannot_be_right(package, tmp_path, answer):
    package.answer = answer
    e = CohereEngine(cfg(tmp_path))
    e.load()
    with pytest.raises(Unsure):
        e.transcribe(SPEECH)


def test_fast_speech_and_repeated_words_are_let_through(package, tmp_path):
    e = CohereEngine(cfg(tmp_path))
    e.load()
    for said in ("no no no no no no no no no no", "five five five one two three four"):
        package.answer = said
        assert e.transcribe(SPEECH) == said


def test_stopping(package, tmp_path):
    e = CohereEngine(cfg(tmp_path))
    e.load()
    stop = asr.Stop()

    def during(session):
        stop.set()
        assert session.cancelled
        raise Aborted

    package.during = during
    with pytest.raises(Stopped):
        e.transcribe(SPEECH, stop)
    package.during, late = None, asr.Stop()
    package.during = lambda session: late.set()  # too late to have an effect: still not an answer
    with pytest.raises(Stopped):
        e.transcribe(SPEECH, late)


def test_a_stop_does_not_reach_the_run_after_its_own(package, tmp_path):
    e, stop = CohereEngine(cfg(tmp_path)), asr.Stop()
    e.load()
    assert e.transcribe(SPEECH, stop) == "Hello there."
    seen = []

    def during(session):
        stop.set()  # Escape, when the last piece is long done
        seen.append(session.cancelled)

    package.during = during
    e.wake()
    assert e.transcribe(SPEECH, asr.Stop()) == "Hello there."
    assert seen == [False, False]


def test_escape_during_a_wake_up_run_does_not_cost_the_card_its_place(package, tmp_path):
    processor = Other("From the processor.")
    e = WithSpare(CohereEngine(cfg(tmp_path)), lambda: processor, lambda: 8000, 650)
    e.load()

    def during(session):
        raise Aborted

    package.during = during
    e.wake()
    package.during = None
    assert e.transcribe(SPEECH) == "Hello there."
    assert e.on_gpu() and not processor.loaded


@pytest.mark.parametrize("said, want", [
    ("Meet me at 4.30 p.m. today.", "Meet me at 4:30 p.m. today."),
    ("at 11.05 AM", "at 11:05 AM"), ("It costs 4.30 per item.", "It costs 4.30 per item."),
    ("version 4.30 pmx", "version 4.30 pmx"), ("4.75 p.m.", "4.75 p.m."),
])
def test_times(said, want):
    assert cohere.tidy(said) == want


# ---------------------------------------------------------------- Parakeet as the way back
class Other:
    name = "parakeet"

    def __init__(self, text="From Parakeet."): self.text, self.loaded, self.error = text, False, None
    def load(self): self.loaded = True
    def unload(self): self.loaded = False
    def warmup(self): return 0.0
    def on_gpu(self): return True

    def transcribe(self, audio, stop=None):
        assert self.loaded
        if self.error:
            raise self.error
        return self.text


@pytest.fixture
def both():
    first, made = Other("From Cohere."), []
    first.name = "cohere"
    e = WithParakeet(first, lambda help_out: made.append(Other()) or made[-1], lambda: e.has)
    e.has, e.made, e.first = True, made, first
    return e


def test_cohere_does_the_work(both):
    both.load()
    assert both.name == "cohere" and both.transcribe(SPEECH) == "From Cohere." and both.made == []


@pytest.mark.parametrize("where", ["load", "warmup"])
def test_a_model_that_cannot_be_used_is_replaced(both, where):
    def broken():
        raise OSError("vulkan-1.dll was not found")

    setattr(both.first, where, broken)
    both.load()
    assert both.name == "parakeet" and both.transcribe(SPEECH) == "From Parakeet." and not both.first.loaded
    both.unload()
    assert not both.made[0].loaded and both.name == "cohere"  # the next load tries it again


def test_a_piece_it_is_not_sure_of_goes_to_parakeet(both, monkeypatch):
    monkeypatch.setattr(cohere, "KEEP_S", 0.3)
    both.load()
    both.first.error = Unsure("OutputRepetition")
    assert both.transcribe(SPEECH) == "From Parakeet." == both.transcribe(SPEECH)
    assert len(both.made) == 1 and both.made[0].loaded  # it is not loaded for every piece
    both.first.error = None
    assert both.transcribe(SPEECH) == "From Cohere."
    deadline = time.monotonic() + 5
    while both._parakeet is not None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not both.made[0].loaded and both._parakeet is None  # and does not stay for ever
    both.first.error = Unsure("again")
    assert both.transcribe(SPEECH) == "From Parakeet." and len(both.made) == 2
    both.unload()  # Pause
    assert not both.made[1].loaded


def test_two_halves_are_tried_first(both):
    both.load()
    audio = np.concatenate([np.full(24000, 0.1, np.float32), np.zeros(8000, np.float32), np.full(24000, 0.2, np.float32)])
    heard = []

    def transcribe(part, stop=None):
        heard.append(part.size)
        if part.size == audio.size:
            raise Unsure("OutputRepetition")
        text = Timed("One two." if part.max() < 0.15 else "Three.")
        text.times = [0.1, 0.5] if part.max() < 0.15 else [0.3]
        return text

    both.first.transcribe = transcribe
    said = both.transcribe(audio)
    assert said == "One two. Three." and both.made == [] and sum(heard[1:]) == audio.size
    cut = heard[1] / 16000
    assert 1.5 <= cut <= 2.0 and said.times == pytest.approx([0.1, 0.5, cut + 0.3])


def test_where_a_piece_is_divided():
    loud, quiet = np.full(16000, 0.1, np.float32), np.zeros(3200, np.float32)
    assert 16000 <= cohere.in_two(np.concatenate([loud, quiet, loud])) <= 19200
    rng = np.random.default_rng(1)
    steady = rng.normal(0, 0.1, 64000).astype(np.float32)
    assert 16000 <= cohere.in_two(steady) <= 48000
    assert cohere.together(["", "a b"], 1.0) == "a b" and cohere.together(["a", "b"], 1.0).times is None


def test_without_parakeet_the_piece_is_left_out_and_the_user_told(both):
    told = []
    both.load()
    both.has, both.on_drop, both.first.error = False, lambda: told.append(1), Unsure("too long")
    assert both.transcribe(SPEECH) == "" and told == [1] and both.made == []


def test_other_errors_are_not_hidden(both):
    both.load()
    both.first.error = RuntimeError("device lost")
    with pytest.raises(RuntimeError):
        both.transcribe(SPEECH)


def test_an_unsure_answer_does_not_cost_the_card_its_place():
    card, processor = Other(), Other("From the processor.")
    e = WithSpare(card, lambda: processor, lambda: 8000, 650)
    e.not_its_fault = (Stopped, Unsure)
    e.load()
    card.error = Unsure("too long")
    with pytest.raises(Unsure):
        e.transcribe(SPEECH)
    assert e.on_gpu() and not processor.loaded


# ---------------------------------------------------------------- the download
def test_a_file_that_is_not_the_expected_one_is_deleted(monkeypatch, tmp_path):
    good = b"the model"
    model = modelfetch.Model("a/b", "1", ("model.gguf",), "small", (hashlib.sha256(good).hexdigest(),))
    file = tmp_path / "model.gguf"
    monkeypatch.setattr(modelfetch, "USER_OFFLINE", False)
    monkeypatch.setattr(modelfetch, "find", lambda c, m: tmp_path if file.is_file() else None)
    monkeypatch.setattr(modelfetch.subprocess, "run", lambda *a, **k: file.write_bytes(content) and types.SimpleNamespace(stderr=""))
    content = good
    assert modelfetch.fetch(cfg(tmp_path), model) and file.is_file()
    content = b"something else"
    assert not modelfetch.fetch(cfg(tmp_path), model) and not file.exists()


def test_the_model_is_pinned():
    m = modelfetch.COHERE
    assert len(m.revision) == 40 and len(m.sha256) == len(m.files) == 1 and len(m.sha256[0]) == 64
