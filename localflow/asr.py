"""ASR engines.

ParakeetEngine: NVIDIA parakeet-tdt-0.6b-v2 via onnx-asr on ONNX Runtime CUDA EP (primary).
WhisperEngine:  faster-whisper large-v3-turbo via CTranslate2 CUDA (fallback / multilingual).

Both engines log the execution providers they actually got at load time. If the CUDA provider
silently fell back to CPU, ParakeetEngine raises unless cfg.asr.allow_cpu_fallback is True.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import cpu, gpu, voice
from .ahead import Stopped, Timed
from .config import resolve_path
from .spare import WithSpare

log = logging.getLogger("localflow.asr")


# Most threads on the CPU, so that a call or another program next to it stays usable: 4 for a file
# (`cpu_only`), and 3 in the app, because live captions use a fourth. Fewer with fewer fast cores.
CPU_ONLY_THREADS = 4
CPU_APP_THREADS = 3


def cpu_threads(cpu_only: bool) -> int:
    """Threads for an engine that runs on the CPU, or 0 for the library's own choice."""
    if cpu_only:
        return cpu.threads(CPU_ONLY_THREADS)
    return 0 if gpu.speech_on_nvidia() else cpu.threads(CPU_APP_THREADS)


# On the card, clips are padded to this length. ONNX Runtime then sees one shape only: any other one
# costs it about 45 ms, and more memory for every new length until the limit is reached.
CUDA_WINDOW_S = 20.0
QUIET_S = 0.5  # around what is heard again
AT_ONCE = 6  # so many pieces of words that begin at the same moment were never said


class CudaNotActiveError(RuntimeError):
    pass


class Stop:
    """Ends one transcription from another thread, within a few milliseconds."""

    def __init__(self) -> None:
        self._set = False
        self._options: list[Any] = []  # more than one when the processor stands in for the card

    def set(self) -> None:
        self._set = True
        for options in self._options:
            options.terminate = True

    def is_set(self) -> bool:
        return self._set

    def attach(self, options: Any) -> None:
        """`options.terminate` is set to True when the time comes."""
        self._options.append(options)
        if self._set:
            raise Stopped


class Engine:
    """What the app needs from a speech model: load, warmup, transcribe, unload, and these limits."""

    name = "base"
    in_pieces = False  # may be given a recording piece by piece, cut at pauses
    can_stop = False  # transcribe() takes a Stop
    stops_soon = True  # ... and ends within milliseconds of it
    window_s = 0.0  # longest piece, 0 = any

    def load(self) -> None:
        raise NotImplementedError

    def transcribe(self, audio: np.ndarray, stop: Stop | None = None) -> str:
        """audio: float32 mono 16 kHz in [-1, 1]. Returns text ('' for silence)."""
        raise NotImplementedError

    def wake(self) -> None:
        """Do a little work, so that a card that was resting is fast when it is needed."""

    def warmup(self) -> float:
        """Run one dummy inference; returns ms."""
        t = time.perf_counter()
        self.transcribe(np.zeros(16000, dtype=np.float32))
        return (time.perf_counter() - t) * 1000

    def providers(self) -> dict[str, list[str]]:
        return {}

    def unload(self) -> None:
        """Drop the model / sessions so the GPU memory is released (Pause)."""
        self.model = None
        import gc

        gc.collect()

    def on_gpu(self) -> bool:
        provs = self.providers()
        return bool(provs) and all(p[0].startswith(("CUDA", "cuda")) for p in provs.values() if p)


# The default model, at a fixed revision: the repository's main branch gets new files under the same
# names, and its history has been rewritten before.
PARAKEET_MODEL = "nemo-parakeet-tdt-0.6b-v2"
PARAKEET_REPO = "istupakov/parakeet-tdt-0.6b-v2-onnx"
PARAKEET_REVISION = "adf8a747f5575a5305f17542fba5c695b2adea18"

# The files onnx-asr actually asks the Hugging Face hub for, per quantization. Listing them
# here (rather than importing onnx_asr, which drags in onnxruntime) keeps the startup check
# cheap, and - the point of the list - keeps it QUANTIZATION-AWARE. The fp32 and int8 weights
# are different files in the same repo, so a cache holding only the fp32 pair is not a cache
# for int8: reporting it as one would switch HF_HUB_OFFLINE on and make the int8 download
# impossible ("cached snapshot ... is incomplete: 2 file(s) are missing").
PARAKEET_FILES: dict[str | None, tuple[str, ...]] = {
    None: ("encoder-model.onnx", "encoder-model.onnx.data", "decoder_joint-model.onnx", "vocab.txt"),
    "int8": ("encoder-model.int8.onnx", "decoder_joint-model.int8.onnx", "vocab.txt"),
}
# Download sizes, for the one-line message the user sees on a fresh machine.
PARAKEET_DOWNLOAD_GB: dict[str | None, str] = {None: "about 2.5 GB", "int8": "about 0.7 GB"}
# Measured on an RTX 4070 SUPER over four real dictations: fp32 3,019 MB / 74 ms median,
# int8 625 MB / 429 ms median, with identical transcripts. --doctor reports these.
PARAKEET_VRAM_MB: dict[str | None, int] = {None: 3019, "int8": 625}
# ... rounded the way the README and the menu say it, so every surface agrees
PARAKEET_VRAM_LABEL: dict[str | None, str] = {None: "about 3.0 GB", "int8": "about 0.6 GB"}


# faster-whisper resolves a friendly model name to a Hugging Face repo id (faster_whisper.utils.
# _MODELS). The map is copied here rather than imported so the startup cache check stays cheap -
# importing faster_whisper drags in ctranslate2 - and so the check can name the exact repo the
# engine will ask for. A name containing "/" is already a repo id and is used as-is.
WHISPER_REPOS: dict[str, str] = {
    "tiny.en": "Systran/faster-whisper-tiny.en",
    "tiny": "Systran/faster-whisper-tiny",
    "base.en": "Systran/faster-whisper-base.en",
    "base": "Systran/faster-whisper-base",
    "small.en": "Systran/faster-whisper-small.en",
    "small": "Systran/faster-whisper-small",
    "medium.en": "Systran/faster-whisper-medium.en",
    "medium": "Systran/faster-whisper-medium",
    "large-v1": "Systran/faster-whisper-large-v1",
    "large-v2": "Systran/faster-whisper-large-v2",
    "large-v3": "Systran/faster-whisper-large-v3",
    "large": "Systran/faster-whisper-large-v3",
    "distil-large-v2": "Systran/faster-distil-whisper-large-v2",
    "distil-medium.en": "Systran/faster-distil-whisper-medium.en",
    "distil-small.en": "Systran/faster-distil-whisper-small.en",
    "distil-large-v3": "Systran/faster-distil-whisper-large-v3",
    "distil-large-v3.5": "distil-whisper/distil-large-v3.5-ct2",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}
# Download sizes for the one-line "this happens once" message. `turbo` is measured (1.5 GB on
# disk after the download); the rest are the published CTranslate2 weight sizes, rounded.
WHISPER_DOWNLOAD_GB: dict[str, str] = {
    "tiny.en": "about 0.1 GB", "tiny": "about 0.1 GB",
    "base.en": "about 0.2 GB", "base": "about 0.2 GB",
    "small.en": "about 0.5 GB", "small": "about 0.5 GB",
    "medium.en": "about 1.5 GB", "medium": "about 1.5 GB",
    "large-v1": "about 3.1 GB", "large-v2": "about 3.1 GB", "large-v3": "about 3.1 GB",
    "large": "about 3.1 GB",
    "distil-large-v2": "about 1.5 GB", "distil-large-v3": "about 1.5 GB",
    "distil-large-v3.5": "about 1.5 GB",
    "distil-medium.en": "about 0.8 GB", "distil-small.en": "about 0.4 GB",
    "large-v3-turbo": "about 1.5 GB", "turbo": "about 1.5 GB",
}
WHISPER_DEFAULT_GB = "about 1.5 GB"
# The one file that proves a Whisper snapshot is really on disk. Everything else in the repo is
# a few kB of JSON, and an interrupted download leaves the blob as "<hash>.incomplete" with no
# link in snapshots/, so "model.bin resolves to a real file" is the honest test.
WHISPER_WEIGHT_FILE = "model.bin"
# Measured on an RTX 4070 SUPER over the same four clips as the Parakeet numbers above:
# large-v3-turbo holds 2,323 MB and takes 135-151 ms per clip, against Parakeet's 3,009 MB and
# 41-46 ms. Whisper is the multilingual option, not the fast one. README says so in full.
WHISPER_VRAM_MB: dict[str, int] = {"turbo": 2323, "large-v3-turbo": 2323}


def parakeet_quantization(cfg: dict[str, Any]) -> str | None:
    """The precision to load: "int8", or None for full precision (fp32).

    asr.parakeet_quantization decides. Unset, it is fp32 with an NVIDIA card and int8 without one.
    """
    q = _quantization_setting(cfg)
    if q:
        return None if q in ("none", "fp32", "full") else q
    return None if gpu.speech_on_nvidia() or waiting_for_int8(cfg) else "int8"


def _quantization_setting(cfg: dict[str, Any]) -> str:
    q = str(cfg["asr"].get("parakeet_quantization") or "").strip().lower()
    return "" if q == "null" else q


def waiting_for_int8(cfg: dict[str, Any]) -> bool:
    """int8 is the right choice here but only fp32 is on disk. fp32 is used until int8 is there,
    so that an update never leaves somebody without internet without a speech model."""
    if engine_name(cfg) != "parakeet" or _quantization_setting(cfg) or gpu.speech_on_nvidia():
        return False
    return _files_cached(cfg, PARAKEET_FILES[None]) and not _files_cached(cfg, PARAKEET_FILES["int8"])


# What `asr.engine: auto` means. Cohere makes fewer mistakes, and needs 0.6 GB of a card instead of 3.
# Without a card Parakeet's int8 model is the faster one.
AUTO_WITH_CARD = "cohere"
AUTO_WITHOUT_CARD = "parakeet"


def engine_wanted(cfg: dict[str, Any]) -> str:
    """The configured engine: cohere, parakeet or whisper."""
    name = str(cfg["asr"].get("engine") or "auto").strip().lower()
    return name if name != "auto" else AUTO_WITH_CARD if gpu.speech_on_nvidia() else AUTO_WITHOUT_CARD


def engine_name(cfg: dict[str, Any]) -> str:
    """The engine to load now: the wanted one, but Parakeet instead of Cohere as long as Cohere's package
    is missing, or its model while Parakeet's is there. So an update works at once, and offline."""
    name = engine_wanted(cfg)
    if name != "cohere":
        return name
    from . import cohere, modelfetch

    if not cohere.installed():
        return "parakeet"
    ready = modelfetch.find(cfg, modelfetch.COHERE) is not None
    return "cohere" if ready or not parakeet_is_cached(cfg) else "parakeet"


def parakeet_is_cached(cfg: dict[str, Any]) -> bool:
    return any(_files_cached(cfg, files) for files in PARAKEET_FILES.values())


def required_model_files(cfg: dict[str, Any]) -> tuple[str, ...]:
    """Filenames this configuration needs in the cache, or () when we cannot say."""
    if engine_name(cfg) != "parakeet":
        return ()
    return PARAKEET_FILES.get(parakeet_quantization(cfg), ())


def whisper_model_repo(cfg: dict[str, Any]) -> str:
    """The Hugging Face repo faster-whisper will ask for, or "" when the name is unknown."""
    name = str(cfg["asr"].get("whisper_model") or "turbo").strip()
    if "/" in name:
        return name
    return WHISPER_REPOS.get(name.lower(), "")


def _hub_cache_dirs(models_dir: Path) -> list[Path]:
    """Where a `models--org--name` folder can live for this config.

    `setup_hf_cache` points HF_HUB_CACHE at <models_dir>/hub, so that is the answer; the bare
    models_dir is checked too for caches written before that layout. An HF_HUB_CACHE the user
    set themselves is deliberately NOT consulted: guessing "cached" wrongly is what switches
    the hub offline and breaks the download, while guessing "not cached" only costs one extra
    online look-up that finds the files anyway.
    """
    return [models_dir / "hub", models_dir]


def whisper_is_cached(cfg: dict[str, Any]) -> bool:
    """True when the configured Whisper model is really on disk.

    A wrong "yes" sets HF_HUB_OFFLINE=1, and faster-whisper can then never fetch its weights. A
    snapshot folder alone is not enough - an interrupted download leaves the JSON files and a
    `<hash>.incomplete` blob behind - so the test is that `model.bin` inside the snapshot
    resolves to a real, non-empty file.
    """
    repo = whisper_model_repo(cfg)
    if not repo:
        return False
    folder = "models--" + repo.replace("/", "--")
    models_dir = resolve_path(cfg["asr"].get("models_dir", "models"))
    for base in _hub_cache_dirs(models_dir):
        snaps = base / folder / "snapshots"
        if not snaps.is_dir():
            continue
        for snap in snaps.iterdir():
            weights = snap / WHISPER_WEIGHT_FILE
            try:
                if weights.is_file() and weights.stat().st_size > 1_000_000:
                    return True
            except OSError:  # a dangling link into blobs/, or a file being written right now
                continue
    return False


def download_size(cfg: dict[str, Any]) -> str:
    if engine_name(cfg) == "cohere":
        from .modelfetch import COHERE

        return COHERE.size
    if engine_name(cfg) == "whisper":
        name = str(cfg["asr"].get("whisper_model") or "turbo").strip().lower()
        return WHISPER_DOWNLOAD_GB.get(name, WHISPER_DEFAULT_GB)
    return PARAKEET_DOWNLOAD_GB.get(parakeet_quantization(cfg), "about 2.5 GB")


def model_is_cached(cfg: dict[str, Any]) -> bool:
    """True when the ASR model this config asks for already lives in the local cache.

    Used to decide whether this run needs the network at all, so it has to be engine-aware:
    a cache full of Parakeet weights says nothing about Whisper, and vice versa. For Parakeet
    the check names the exact weight files for the configured precision; for Whisper it looks
    for that model's own snapshot; for anything else it falls back to a loose test (any
    .onnx under models_dir), so a partially downloaded cache still reports True and the hub
    fetches only what is missing.
    """
    models_dir = resolve_path(cfg["asr"].get("models_dir", "models"))
    if not models_dir.is_dir():
        return False
    if engine_name(cfg) == "whisper":
        return whisper_is_cached(cfg)
    if engine_name(cfg) == "cohere":
        from . import modelfetch

        return modelfetch.find(cfg, modelfetch.COHERE) is not None
    wanted = required_model_files(cfg)
    if not wanted:
        return any(models_dir.rglob("*.onnx"))
    return _files_cached(cfg, wanted)


def _files_cached(cfg: dict[str, Any], names: tuple[str, ...]) -> bool:
    models_dir = resolve_path(cfg["asr"].get("models_dir", "models"))
    return all(any(models_dir.rglob(name)) for name in names)


def parakeet_folder(cfg: dict[str, Any], quant: str | None) -> Path | None:
    """A complete copy of the default model in this precision, of whatever revision it is."""
    if cfg["asr"].get("parakeet_model") != PARAKEET_MODEL or quant not in PARAKEET_FILES:
        return None
    names = (*PARAKEET_FILES[quant], "config.json")
    bases = _hub_cache_dirs(resolve_path(cfg["asr"].get("models_dir", "models")))
    if os.environ.get("HF_HUB_CACHE"):
        bases.insert(0, Path(os.environ["HF_HUB_CACHE"]))
    for base in bases:
        for snapshot in (base / ("models--" + PARAKEET_REPO.replace("/", "--")) / "snapshots").glob("*"):
            if all((snapshot / name).is_file() for name in names):
                return snapshot
    return None


def _download_parakeet(quant: str | None) -> str:
    from huggingface_hub import snapshot_download

    return snapshot_download(PARAKEET_REPO, revision=PARAKEET_REVISION,
                             allow_patterns=[*PARAKEET_FILES[quant], "config.json"])


class _NoTokenNag(logging.Filter):
    localflow_hf_token_nag = True

    def filter(self, record: logging.LogRecord) -> bool:
        return "unauthenticated requests" not in record.getMessage()


def _quiet_hub_logging() -> None:
    """Keep the one-time model download readable.

    huggingface_hub talks to the Hub over httpx, and both log every single request at INFO -
    about 80 lines of URLs with long signed tokens - plus an "unauthenticated requests" notice
    that means nothing here: LocalFlow only ever reads a public model. It is turned down to
    WARNING. The download progress bar is untouched.
    """
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("huggingface_hub").setLevel(logging.WARNING)
    os.environ.setdefault("HF_HUB_VERBOSITY", "warning")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    # The hub also nags about anonymous downloads ("set a HF_TOKEN for higher rate limits"),
    # twice, at WARNING. LocalFlow only ever reads one public model and never wants an account,
    # so that one message is dropped while every other hub warning still gets through.
    _http = logging.getLogger("huggingface_hub.utils._http")
    if not any(getattr(f, "localflow_hf_token_nag", False) for f in _http.filters):
        _http.addFilter(_NoTokenNag())


def setup_hf_cache(cfg: dict[str, Any]) -> None:
    """Point Hugging Face at .\\models and go offline *only once the model is actually there*.

    Going offline any earlier would stop the app from downloading the model after an install
    with -SkipSmoke. Setting HF_HUB_OFFLINE yourself still wins.
    """
    models_dir = resolve_path(cfg["asr"].get("models_dir", "models"))
    models_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(models_dir))
    os.environ.setdefault("HF_HUB_CACHE", str(models_dir / "hub"))
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    # Links need administrator rights on most PCs. The library tries whether it may make them, but with several
    # files at once it uses the answer before it has it, and the download fails.
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")
    _quiet_hub_logging()
    if model_is_cached(cfg):
        # cached: never phone home again, and never stall on a flaky connection
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
    else:
        size = download_size(cfg)
        which = {"whisper": whisper_model_repo(cfg) or str(cfg["asr"].get("whisper_model")),
                 "cohere": "cohere"}.get(engine_name(cfg), f"parakeet {parakeet_quantization(cfg) or 'fp32'}")
        log.info("ASR model (%s) not in %s yet - allowing a one-time download (%s) from Hugging Face",
                 which, models_dir, size)
        try:
            print(f"Downloading the speech model ({size}). This happens once.", flush=True)
        except Exception:  # noqa: BLE001 - no console (pythonw): the progress bar is gone too
            pass


def _find_sessions(obj: Any, depth: int = 0, seen: set[int] | None = None) -> dict[str, Any]:
    """Recursively find onnxruntime InferenceSession objects hanging off `obj`."""
    import onnxruntime as ort

    seen = seen if seen is not None else set()
    found: dict[str, Any] = {}
    if depth > 4 or id(obj) in seen:
        return found
    seen.add(id(obj))
    try:
        items = list(vars(obj).items())
    except TypeError:
        return found
    for name, val in items:
        if isinstance(val, ort.InferenceSession):
            found[name.lstrip("_")] = val
        elif isinstance(val, (list, tuple)):
            for i, v in enumerate(val):
                if isinstance(v, ort.InferenceSession):
                    found[f"{name.lstrip('_')}[{i}]"] = v
        elif hasattr(val, "__dict__") and not isinstance(val, (str, bytes, np.ndarray, dict)):
            sub = _find_sessions(val, depth + 1, seen)
            for k, v in sub.items():
                found[f"{name.lstrip('_')}.{k}"] = v
    return found


class ParakeetEngine(Engine):
    name = "parakeet"
    in_pieces = can_stop = True

    def __init__(self, cfg: dict[str, Any], cpu_only: bool = False):
        self.cfg = cfg
        self.model_name = cfg["asr"]["parakeet_model"]
        self.quant = parakeet_quantization(cfg)
        self.cpu_only = cpu_only
        self.allow_cpu = cpu_only or bool(cfg["asr"].get("allow_cpu_fallback", False))
        self.model = None
        self._providers: dict[str, list[str]] = {}
        self._running = threading.local()

    def load(self) -> None:
        gpu.register_cuda_dlls(cpu_mode=self.allow_cpu)
        setup_hf_cache(self.cfg)
        import onnxruntime as ort
        import onnx_asr

        avail = ["CPUExecutionProvider"] if self.cpu_only else ort.get_available_providers()
        log.info("onnxruntime %s available providers: %s", ort.__version__, avail)
        limit_mb = int(self.cfg["asr"].get("gpu_mem_limit_mb") or 0)
        cuda_opts: dict[str, Any] = {"arena_extend_strategy": "kSameAsRequested"}
        if limit_mb > 0:
            cuda_opts["gpu_mem_limit"] = str(limit_mb * 1024 * 1024)
        want: list = [("CUDAExecutionProvider", cuda_opts), "CPUExecutionProvider"]
        if "CUDAExecutionProvider" not in avail:
            msg = "CUDAExecutionProvider not available in this onnxruntime build (is onnxruntime-gpu installed?)"
            if not self.allow_cpu:
                raise CudaNotActiveError(msg)
            # The user chose CPU (allow_cpu_fallback). This is the configuration working as
            # asked, not a fault, so it must not look like one.
            log.info(gpu.CPU_MODE_NOTE)
            want = ["CPUExecutionProvider"]

        so = ort.SessionOptions()
        so.log_severity_level = 3  # errors only; a CPU fallback shows up in get_providers() anyway
        threads = cpu_threads(self.cpu_only)
        if threads:
            so.intra_op_num_threads = threads
            so.enable_cpu_mem_arena = False  # 280 MB less in use, for about 5 % more time
        else:
            # the card does the work, and one thread for every core would only wait for it; but parts of the
            # int8 model run on the processor
            so.intra_op_num_threads = 2 if self.quant is None else cpu.threads(CPU_ONLY_THREADS)
        so.add_session_config_entry("session.intra_op.allow_spinning", "0")  # waiting threads would burn CPU
        t = time.perf_counter()
        folder = parakeet_folder(self.cfg, self.quant)
        if folder is None and self.model_name == PARAKEET_MODEL and self.quant in PARAKEET_FILES:
            folder = _download_parakeet(self.quant)
        self.model = onnx_asr.load_model(
            self.model_name,
            folder,  # None: a model that only onnx-asr knows how to find
            quantization=self.quant,
            providers=want,
            sess_options=so,
        )
        where = f"CUDA arena: {cuda_opts}" if want != ["CPUExecutionProvider"] else "CPU"
        log.info("Loaded %s in %.0f ms (%s)", self.model_name, (time.perf_counter() - t) * 1000, where)

        self._providers = {k: list(s.get_providers()) for k, s in _find_sessions(self.model).items()}
        for k, p in self._providers.items():
            log.info("session %-28s providers=%s", k, p)
        if not self._providers:
            log.warning("Could not introspect onnx-asr sessions to verify providers")
        core = {k: p for k, p in self._providers.items() if "preprocess" not in k.lower() and "resampl" not in k.lower()}
        cpu_only = [k for k, p in core.items() if p and p[0] != "CUDAExecutionProvider"]
        if cpu_only and "CUDAExecutionProvider" in avail:
            msg = f"ONNX Runtime fell back to CPU for sessions {cpu_only} (cuDNN/cuBLAS DLLs missing?)"
            if not self.allow_cpu:
                raise CudaNotActiveError(msg)
            log.info("%s - %s", gpu.CPU_MODE_NOTE, msg)
        asr = getattr(self.model, "asr", None)
        if hasattr(asr, "_encoder"):
            self.window_s = CUDA_WINDOW_S if self.on_gpu() else 0.0
        for name in ("_encoder", "_decoder_joint"):
            if hasattr(asr, name):
                setattr(asr, name, _WithOptions(getattr(asr, name), self._running))

    def providers(self) -> dict[str, list[str]]:
        return dict(self._providers)

    def transcribe(self, audio: np.ndarray, stop: Stop | None = None) -> str:
        """The words. When the audio begins inside a word, the model sometimes leaves out a whole phrase or
        everything, or makes a sentence up. It shows: somebody speaks and no word begins, or many begin at
        the same moment. With some quiet around it, it is then heard again."""
        tokens, times, text = self._hear(audio, stop)
        if times is None:
            return text
        wrong = _wrong(audio, times)
        if wrong:
            quiet = np.zeros(int(QUIET_S * 16000), np.float32)
            more, at, _ = self._hear(np.concatenate([quiet, audio, quiet]), stop)
            at = [min(max(0.0, t - QUIET_S), audio.size / 16000) for t in at]
            better = _wrong(audio, at) < wrong
            log.info("%.1f s of speech without a word: heard again, %s", wrong, "better" if better else "no better")
            if better:
                tokens, times = more, at
            said = [i for i, t in enumerate(times) if times.count(t) < AT_ONCE]  # what is still made up goes
            tokens, times = [tokens[i] for i in said], [times[i] for i in said]
        return join_tokens(tokens, times)

    def _hear(self, audio: np.ndarray, stop: Stop | None) -> tuple[list[str], list[float] | None, str]:
        """The pieces of words and when they begin; only a text if the model does not tell."""
        assert self.model is not None, "call load() first"
        import onnxruntime as ort

        options = self._running.options = ort.RunOptions()
        try:
            if stop is not None:
                stop.attach(options)
            found = next(iter(self.model.asr.recognize_batch(*self._padded(audio))))
        except Exception as e:
            if stop is not None and stop.is_set():
                raise Stopped from None
            raise
        finally:
            self._running.options = None
        if found.tokens is None or found.timestamps is None:
            return [], None, join_tokens(found.tokens) if found.tokens is not None else (found.text or "").strip()
        return list(found.tokens), list(found.timestamps), ""

    def _padded(self, audio: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        size = max(1, audio.size)
        if self.window_s:
            window = int(self.window_s * 16000)
            size = -(-size // window) * window
        batch = np.zeros((1, size), np.float32)
        batch[0, : audio.size] = audio
        return batch, np.array([audio.size], np.int64)

    def wake(self) -> None:
        if self.window_s and self.model is not None:
            asr = self.model.asr
            asr._encode(*asr._preprocessor(*self._padded(np.zeros(1600, np.float32))))


def _wrong(audio: np.ndarray, times: list[float]) -> float:
    """Seconds of speech that the model wrote nothing for, or a made-up number for a made-up sentence."""
    if any(a == b for a, b in zip(times, times[AT_ONCE - 1:])):
        return 100.0
    return voice.unheard(audio, times)


def join_tokens(tokens: list[str], times: list[float] | None = None) -> Timed:
    """Text from the model's pieces of words. onnx-asr's own way loses the space in "by $2"."""
    text = Timed(re.sub(r"\s+(?=[.,?!:;%])", "", "".join(tokens)).strip())
    begin, space = [], True
    for token, at in zip(tokens, times or ()):
        for char in token:
            if not char.isspace() and space and (not begin or char not in ".,?!:;%"):
                begin.append(at)
            space = char.isspace()
    text.times = begin if times and len(begin) == len(text.split()) else None
    return text


class _WithOptions:
    """An ONNX Runtime session that runs with the options of the transcription it is part of."""

    def __init__(self, session: Any, running: threading.local):
        self._session, self._running = session, running

    def run(self, outputs: Any, inputs: Any) -> Any:
        return self._session.run(outputs, inputs, getattr(self._running, "options", None))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)


class WhisperEngine(Engine):
    name = "whisper"

    def __init__(self, cfg: dict[str, Any], cpu_only: bool = False):
        self.cfg = cfg
        self.cpu_only = cpu_only
        self.model_name = cfg["asr"]["whisper_model"]
        self.compute_type = cfg["asr"].get("whisper_compute_type", "float16")
        self.language = cfg["asr"].get("language") or None
        self.allow_cpu = cpu_only or bool(cfg["asr"].get("allow_cpu_fallback", False))
        self.model = None
        self._providers: dict[str, list[str]] = {}

    def load(self) -> None:
        gpu.register_cuda_dlls(cpu_mode=self.allow_cpu)
        setup_hf_cache(self.cfg)
        import ctranslate2
        from faster_whisper import WhisperModel

        cuda_n = 0 if self.cpu_only else ctranslate2.get_cuda_device_count()
        log.info("ctranslate2 %s cuda devices: %d", ctranslate2.__version__, cuda_n)
        device = "cuda" if cuda_n > 0 else "cpu"
        if device == "cpu":
            if not self.allow_cpu:
                raise CudaNotActiveError("CTranslate2 sees no CUDA device (CUDA/cuDNN DLLs missing?)")
            log.info(gpu.CPU_MODE_NOTE)
        t = time.perf_counter()
        self.model = WhisperModel(
            self.model_name,
            device=device,
            compute_type=self.compute_type if device == "cuda" else "int8",
            download_root=os.environ.get("HF_HUB_CACHE"),
            cpu_threads=cpu_threads(self.cpu_only),
        )
        log.info("Loaded whisper %s on %s in %.0f ms", self.model_name, device, (time.perf_counter() - t) * 1000)
        self._providers = {"whisper": ["CUDAExecutionProvider" if device == "cuda" else "CPUExecutionProvider"]}

    def providers(self) -> dict[str, list[str]]:
        return dict(self._providers)

    def transcribe(self, audio: np.ndarray, stop: Stop | None = None) -> str:
        assert self.model is not None
        audio = np.ascontiguousarray(audio, dtype=np.float32)
        segs, _info = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
            without_timestamps=True,
        )
        return " ".join(s.text.strip() for s in segs).strip()


def _for_processor(cfg: dict[str, Any]) -> dict[str, Any]:
    """The same with the int8 weights, the faster ones on a processor, if they are on disk."""
    small = {**cfg, "asr": {**cfg["asr"], "parakeet_quantization": "int8"}}
    return small if cfg["asr"].get("parakeet_model") == PARAKEET_MODEL and model_is_cached(small) else cfg


def create_engine(cfg: dict[str, Any], cpu_only: bool = False) -> Engine:
    """The configured engine. `cpu_only` keeps it off the GPU even when CUDA is available."""
    name = engine_name(cfg)
    if name == "cohere":
        from . import cohere

        engine = cohere.CohereEngine(cfg, cpu_only)
        if not cpu_only and gpu.speech_on_nvidia():
            engine = WithSpare(engine, lambda: cohere.CohereEngine(cfg, cpu_only=True), gpu.free_mb, cohere.VRAM_MB)
            engine.not_its_fault = (Stopped, cohere.Unsure)
        other = {**cfg, "asr": {**cfg["asr"], "engine": "parakeet"}}
        return cohere.WithParakeet(
            engine, lambda help_out: ParakeetEngine(_for_processor(other), True) if help_out else create_engine(other, cpu_only),
            lambda: parakeet_is_cached(cfg))
    if name == "parakeet":
        engine = ParakeetEngine(cfg, cpu_only)
        if cpu_only or not gpu.speech_on_nvidia():
            return engine
        need = PARAKEET_VRAM_MB.get(engine.quant, PARAKEET_VRAM_MB[None])
        return WithSpare(engine, lambda: ParakeetEngine(_for_processor(cfg), cpu_only=True), gpu.free_mb, need)
    if name == "whisper":
        return WhisperEngine(cfg, cpu_only)
    raise ValueError(f"unknown asr.engine {name!r} (auto | cohere | parakeet | whisper)")
