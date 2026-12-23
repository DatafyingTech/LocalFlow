"""Downloads the models that a computer without an NVIDIA card uses, in the background.

These are the streaming model for live captions (NVIDIA, CC-BY-4.0) and, on an install that only
has the full speech model, the compact one. Each download runs in a Python process of its own:
the app works offline once its speech model is there (`asr._setup_hf_cache`), and the Hugging Face
library reads that setting only when it is imported.
"""
from __future__ import annotations

import importlib.util
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

from . import asr, gpu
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


CAPTIONS = Model(
    "csukuangfj/sherpa-onnx-nemo-streaming-fast-conformer-transducer-en-480ms-int8",
    "df8ed95e44a70924450381e610770f9d656d1e15",
    ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"),
    "about 0.13 GB",
)


def _repo_dir(cfg: dict[str, Any], repo: str) -> Path:
    hub = os.environ.get("HF_HUB_CACHE") or resolve_path(cfg["asr"].get("models_dir", "models")) / "hub"
    return Path(hub) / ("models--" + repo.replace("/", "--"))


def find(cfg: dict[str, Any], model: Model) -> Path | None:
    """The folder with the model's files, or None when it is not downloaded."""
    folder = _repo_dir(cfg, model.repo) / "snapshots" / model.revision
    return folder if all((folder / name).is_file() for name in model.files) else None


def _compact_speech_model(cfg: dict[str, Any]) -> Model | None:
    """The int8 speech model, when this install should move to it and does not have it."""
    if not asr.waiting_for_int8(cfg):
        return None
    name = str(cfg["asr"]["parakeet_model"])
    repo = name if "/" in name else f"istupakov/{name.removeprefix('nemo-')}-onnx"
    try:  # next to the full model, so that the engine finds both in one snapshot
        revision = (_repo_dir(cfg, repo) / "refs" / "main").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return Model(repo, revision, asr.PARAKEET_FILES["int8"], asr.PARAKEET_DOWNLOAD_GB["int8"])


def missing(cfg: dict[str, Any]) -> list[Model]:
    if gpu.nvidia_present():
        return []
    models = [_compact_speech_model(cfg)]
    if importlib.util.find_spec("sherpa_onnx") is not None:
        models.append(CAPTIONS)
    return [m for m in models if m is not None and find(cfg, m) is None]


def fetch(cfg: dict[str, Any], model: Model) -> bool:
    if USER_OFFLINE:
        log.info("%s is not downloaded: HF_HUB_OFFLINE is set", model.repo)
        return False
    log.info("downloading %s (%s, one time)", model.repo, model.size)
    done = subprocess.run(
        [sys.executable, "-c", _FETCH, model.repo, model.revision, str(_repo_dir(cfg, model.repo).parent), *model.files],
        env={**os.environ, "HF_HUB_OFFLINE": "0", "HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_DISABLE_PROGRESS_BARS": "1"},
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace",
        creationflags=NO_WINDOW if sys.platform == "win32" else 0,
    )
    if find(cfg, model) is None:
        why = (done.stderr or "").strip().splitlines()[-1:] or ["no reason given"]
        log.warning("%s could not be downloaded; trying again at the next start (%s)", model.repo, why[0][:200])
        return False
    log.info("downloaded %s", model.repo)
    return True


def fetch_missing(cfg: dict[str, Any]) -> None:
    for model in missing(cfg):
        fetch(cfg, model)
