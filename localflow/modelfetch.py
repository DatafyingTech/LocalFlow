"""Downloads models in the background.

These are the other precision of the speech model when the user switches, and, without an NVIDIA
card, the streaming model for live captions (NVIDIA, CC-BY-4.0) and the compact speech model on an
install that only has the full one. Each download runs in a Python process of its own:
the app works offline once its speech model is there (`asr.setup_hf_cache`), and the Hugging Face
library reads that setting only when it is imported.
"""
from __future__ import annotations

import hashlib
import importlib.util
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

from . import asr, cohere, gpu
from .config import resolve_path

log = logging.getLogger("localflow.modelfetch")

NO_WINDOW = 0x08000000
USER_OFFLINE = os.environ.get("HF_HUB_OFFLINE", "").upper() in ("1", "ON", "YES", "TRUE")
_FETCH = ("import sys; from huggingface_hub import snapshot_download; "
          "snapshot_download(sys.argv[1], revision=sys.argv[2], cache_dir=sys.argv[3], allow_patterns=sys.argv[4:])")


class Model(NamedTuple):
    repo: str
    revision: str
    files: tuple[str, ...]
    size: str
    sha256: tuple[str, ...] = ()  # of the first files


CAPTIONS = Model(
    "csukuangfj/sherpa-onnx-nemo-streaming-fast-conformer-transducer-en-480ms-int8",
    "df8ed95e44a70924450381e610770f9d656d1e15",
    ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"),
    "about 0.13 GB",
)


COHERE = Model(
    "handy-computer/cohere-transcribe-2.0-nano-gguf",
    "e964315c3683c5c767418452ccce0819f455ac11",
    ("cohere-transcribe-2.0-nano-Q8_0.gguf",),
    "about 0.5 GB",
    ("2afb16bce03e75f2c25aefc3dbc0eaba8734a98a6ddb3bba50147d6b6fcbcd89",),
)
SPEECH = {quant: Model(asr.PARAKEET_REPO, asr.PARAKEET_REVISION, (*files, "config.json"), asr.PARAKEET_DOWNLOAD_GB[quant])
          for quant, files in asr.PARAKEET_FILES.items()}


def _repo_dir(cfg: dict[str, Any], repo: str) -> Path:
    hub = os.environ.get("HF_HUB_CACHE") or resolve_path(cfg["asr"].get("models_dir", "models")) / "hub"
    return Path(hub) / ("models--" + repo.replace("/", "--"))


def find(cfg: dict[str, Any], model: Model) -> Path | None:
    """The folder with the model's files, or None when it is not downloaded."""
    folder = _repo_dir(cfg, model.repo) / "snapshots" / model.revision
    return folder if all((folder / name).is_file() for name in model.files) else None


def missing(cfg: dict[str, Any]) -> list[Model]:
    models = []
    if asr.engine_wanted(cfg) == "cohere" and cohere.installed() and find(cfg, COHERE) is None:
        models.append(COHERE)
    if gpu.speech_on_nvidia():
        return models
    if asr.waiting_for_int8(cfg) and cfg["asr"].get("parakeet_model") == asr.PARAKEET_MODEL:
        models.append(SPEECH["int8"])
    if importlib.util.find_spec("sherpa_onnx") is not None and find(cfg, CAPTIONS) is None:
        models.append(CAPTIONS)
    return models


def _right(folder: Path, model: Model) -> bool:
    """The files are the ones that were chosen. One that is not is deleted."""
    for name, wanted in zip(model.files, model.sha256):
        with open(folder / name, "rb") as f:
            found = hashlib.file_digest(f, "sha256").hexdigest()
        if found != wanted:
            log.error("%s is not the expected file and was deleted", name)
            (folder / name).resolve().unlink(missing_ok=True)
            (folder / name).unlink(missing_ok=True)
            return False
    return True


def fetch(cfg: dict[str, Any], model: Model) -> bool:
    if USER_OFFLINE:
        log.info("%s is not downloaded: HF_HUB_OFFLINE is set", model.repo)
        return False
    log.info("downloading %s (%s, one time)", model.repo, model.size)
    done = subprocess.run(
        [sys.executable, "-c", _FETCH, model.repo, model.revision, str(_repo_dir(cfg, model.repo).parent), *model.files],
        env={**os.environ, "HF_HUB_OFFLINE": "0", "HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_DISABLE_PROGRESS_BARS": "1",
             "HF_HUB_DISABLE_SYMLINKS": "1"},
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace",
        creationflags=NO_WINDOW if sys.platform == "win32" else 0,
    )
    if find(cfg, model) is None:
        why = (done.stderr or "").strip().splitlines()[-1:] or ["no reason given"]
        log.warning("%s could not be downloaded (%s)", model.repo, why[0][:200])
        return False
    if not _right(find(cfg, model), model):
        return False
    log.info("downloaded %s", model.repo)
    return True


def fetch_missing(cfg: dict[str, Any]) -> bool:
    """Returns True when something is there now that was not."""
    return any([fetch(cfg, model) for model in missing(cfg)])
