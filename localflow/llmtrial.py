"""Whether the AI cleanup model is worth asking on this computer.

A cleanup that does not start in time (`llm.first_token_ms`) is thrown away, so a model that is
always too slow only makes every dictation wait. With an NVIDIA card it is fast enough. Without one,
Ollama may still use another graphics card or another computer, so one timed trial decides, and the
result is remembered until the model or the host changes. `llm.enabled` overrides all of this.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Callable

from . import config, gpu

log = logging.getLogger("localflow.llm")

VERSION = 1  # raise it to have every computer run the trial again
PHRASE = "um so can you ask them to move the the meeting on tuesday to thursday afternoon"
QUIET_S = 30.0  # no dictation or call for this long before each try
POLL_S = 0.25
RESULT_PATH = config.PROJECT_DIR / "llm_trial.json"


class LlmTrial:
    def __init__(self, cfg: dict[str, Any], client: Any, path: Path | None = None):
        self._cfg, self._client = cfg, client
        self._path = path or RESULT_PATH
        self._result = self._load()  # {"fast": bool, "ms": int, ...}

    def _setting(self) -> bool | None:
        value = self._cfg.get("enabled", "auto")
        if isinstance(value, bool):
            return value
        return {"on": True, "true": True, "off": False, "false": False}.get(str(value).strip().lower())

    def _key(self) -> dict[str, Any]:
        return {"version": VERSION, "host": self._client.host, "model": self._client.model}

    def _load(self) -> dict[str, Any] | None:
        try:
            result = json.loads(self._path.read_text(encoding="utf-8"))
            return result if isinstance(result["fast"], bool) and self._key().items() <= result.items() else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    # -------------------------------------------------------------- answers
    def off(self) -> str:
        """Why the model must not be contacted at all, or ""."""
        setting = self._setting()
        if setting is False:
            return "switched off in config.yaml (llm.enabled)"
        if setting or gpu.nvidia_present() or self._result is None or self._result["fast"]:
            return ""
        return f"{self._client.model} is too slow on this computer"

    def pending(self) -> bool:
        """The trial has to run before the model may be used."""
        return self._setting() is None and not gpu.nvidia_present() and self._result is None

    # -------------------------------------------------------------- the trial
    def run(self, level: str, idle: Callable[[], bool], sleep: Callable[[float], None] = time.sleep) -> str:
        """Load the model and time it. Returns why it could not be judged, or "".

        A slow model keeps the whole processor busy for many seconds, so every try waits until nobody
        has dictated for a while.
        """
        for _ in range(2):  # a second try, so that one busy moment does not decide
            while True:
                quiet = 0.0
                while quiet < QUIET_S:
                    sleep(POLL_S)
                    quiet = quiet + POLL_S if idle() else 0.0
                self._client.warmup(level=level)
                reply = self._client.cleanup(PHRASE, level, bypass_breaker=True)
                if reply.used or idle():
                    break
            if reply.used or reply.reason.startswith("rejected"):  # in time; what it wrote does not matter here
                self._save(True, reply.ms)
                return ""
            if not reply.reason.startswith(("stalled", "timeout")):
                log.info("the cleanup model could not be timed (%s)", reply.reason)
                return reply.reason
        self._save(False, reply.ms)
        self._client.unload()
        log.info("AI cleanup is off: %s. Dictation uses the built-in rules. Set llm.enabled: true to use it anyway",
                 self.off())
        return ""

    def _save(self, fast: bool, ms: float) -> None:
        self._result = {**self._key(), "fast": fast, "ms": round(ms)}
        log.info("cleanup model trial: %s (%.0f ms)", "fast enough" if fast else "too slow", ms)
        try:
            self._path.write_text(json.dumps(self._result), encoding="utf-8")
        except OSError as e:
            log.warning("the trial result could not be saved, so it runs again at the next start: %s", e)
