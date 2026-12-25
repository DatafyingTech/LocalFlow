"""Optional Ollama cleanup pass. Edit-only prompt, temperature 0, hard timeout, and only the safe
edits of an answer are used (guard.py).

Any failure (timeout, connection error, bad output) returns the input text unchanged with
`used=False` so the caller always has something to paste.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Any
from urllib.parse import urlsplit

import requests

from . import guard, prompts
from .words import sentences

log = logging.getLogger("localflow.llm")

LEVELS = ("none", "light", "medium", "high")
LEVEL_RULES = LEVELS[1:]  # the levels that use the model

_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_BAD_PREFIXES = (
    "here is", "here's", "here are", "sure", "certainly", "the cleaned", "cleaned text", "corrected text",
    "output:", "text:", "okay", "ok,", "i cannot", "i can't", "as an ai",
)


# an answer in which more than this share of the words is wrong is not an edit of the dictation at all: it
# answers a question, translates, or repeats something from the prompt
_TOO_DIFFERENT = 0.34


@dataclass
class LLMResult:
    text: str
    used: bool
    ms: float
    reason: str = ""


# reasons from `cleanup()` that mean "the server was not there", as opposed to "the server
# answered but the answer was no good" (a rejection or a slow decode is not a dead Ollama)
_UNREACHABLE_HINTS = (
    "error connection", "error newconnection", "error requestexception", "error chunkedencoding",
    "connection refused", "error sslerror", "http 502", "http 503", "http 504",
    # A dead Ollama does not always refuse the connection quickly enough to raise
    # ConnectionError: on Windows the 0.3 s connect timeout often wins the race, and that used
    # to be filed as an ordinary "timeout" (a slow GPU), so llm_ok stayed True, the monitor
    # never re-probed, and nothing ever started Ollama again.
    "error connecttimeout",
)


def looks_unreachable(reason: str) -> bool:
    """True when an LLMResult.reason says Ollama itself was unreachable.

    Used to flip `llm_ok` back to False so the monitor starts re-probing: being wrong here is
    cheap (the next probe puts it straight back), being right saves a permanently dead LLM.
    """
    r = (reason or "").lower()
    return any(h in r for h in _UNREACHABLE_HINTS)


# ---------------------------------------------------------------- starting Ollama ourselves
# Ollama installs a shortcut in the Windows Startup folder, and that shortcut does not always
# fire (a slow sign-in, a Startup entry disabled by Task Manager, an update that replaced it).
# When it does not, LocalFlow silently drops to rules-only cleanup and the user has no idea
# why. Since the monitor is already re-probing every 30 s, it may as well start Ollama.

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0", ""}

# Windows process-creation flags: no console window, detached from LocalFlow, own process
# group - so Ollama outlives us and never steals focus or prints into our log.
_DETACHED = 0x08000000 | 0x00000008 | 0x00000200  # NO_WINDOW | DETACHED | NEW_PROCESS_GROUP


def host_is_local(host: str) -> bool:
    """True when `host` points at this machine. A remote Ollama is somebody else's to start."""
    try:
        parts = urlsplit(host if "//" in (host or "") else f"//{host or ''}")
        name = (parts.hostname or "").lower()
    except ValueError:
        return False
    return name in _LOCAL_HOSTS


class OllamaLauncher:
    """Finds and starts the local Ollama. Injectable so the tests never touch a real one.

    Preference order matches what a person would do: the tray app (`ollama app.exe`, which
    starts the server and keeps its icon), then a bare `ollama serve` off PATH.
    """

    def app_exe(self) -> "Path | None":
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            return None
        p = Path(base) / "Programs" / "Ollama" / "ollama app.exe"
        return p if p.is_file() else None

    def cli_exe(self) -> "Path | None":
        found = shutil.which("ollama")
        return Path(found) if found else None

    def installed(self) -> bool:
        return bool(self.app_exe() or self.cli_exe())

    def running(self) -> bool:
        """Is any ollama* process alive? (Then it is booting, or wedged - not ours to restart.)"""
        if sys.platform != "win32":
            return False
        try:
            p = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                timeout=10.0, creationflags=0x08000000,
            )
        except Exception:  # noqa: BLE001 - a failed check must not block the start attempt
            log.debug("tasklist failed while looking for ollama", exc_info=True)
            return False
        for line in (p.stdout or "").splitlines():
            name = line.split(",", 1)[0].strip().strip('"').lower()
            if name.startswith("ollama"):
                return True
        return False

    def start(self) -> tuple[bool, str]:
        """Launch Ollama hidden and detached. Returns (started, what was launched / why not)."""
        app = self.app_exe()
        cmd = [str(app)] if app else None
        if cmd is None:
            cli = self.cli_exe()
            if cli is None:
                return False, "Ollama is not installed"
            cmd = [str(cli), "serve"]
        try:
            subprocess.Popen(
                cmd, creationflags=_DETACHED, close_fds=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:  # noqa: BLE001
            return False, f"{' '.join(cmd)} failed: {type(e).__name__}: {e}"
        return True, " ".join(cmd)


class OllamaMonitor:
    """Is Ollama usable right now?

    Ollama can start after LocalFlow (Windows launches sign-in programs in no fixed order) or stop
    at any time, so the answer is kept live: while it is False a light background timer
    re-probes every `interval_s`, dictations and `/v1/health` re-probe on demand, and a failed
    request flips a True back to False and restarts the timer.

    When `autostart` is on and the local Ollama simply is not running, a failed probe also
    starts it (see OllamaLauncher). `timer_factory` and `launcher` are injectable so tests can
    drive the timer, and the launcher, without waiting or touching a real Ollama.
    """

    def __init__(
        self,
        client: "OllamaClient | Any",
        *,
        interval_s: float = 30.0,
        min_gap_s: float = 2.0,
        on_back: "Callable[[], None] | None" = None,
        timer_factory: "Callable[[float, Callable[[], None]], Any] | None" = None,
        autostart: bool = False,
        host: str = "",
        launcher: "OllamaLauncher | Any | None" = None,
        wanted: "Callable[[], bool] | None" = None,
        start_gap_s: float = 300.0,
        max_starts: int = 3,
    ):
        self.client = client
        self.interval_s = float(interval_s)
        self.min_gap_s = float(min_gap_s)
        self.on_back = on_back
        self._timer_factory = timer_factory or (lambda s, fn: threading.Timer(s, fn))
        self._lock = threading.RLock()
        self._ok = False
        self._timer: Any = None
        self._last_probe = 0.0
        self._started = False
        # -- autostart
        self.autostart = bool(autostart)
        self.host = host or getattr(client, "host", "") or ""
        self.launcher = launcher if launcher is not None else OllamaLauncher()
        self.wanted = wanted or (lambda: True)  # False: leave Ollama alone unless `check` is called
        self.start_gap_s = float(start_gap_s)
        self.max_starts = int(max_starts)
        self.starts = 0
        self._last_start = 0.0

    # -- state
    @property
    def ok(self) -> bool:
        return self._ok

    def _probe(self) -> bool:
        try:
            return bool(self.client.available()) and bool(self.client.has_model())
        except Exception as e:  # noqa: BLE001 - a probe must never raise into the caller
            log.debug("Ollama probe failed: %s", e)
            return False

    # -- autostart
    def maybe_start_ollama(self) -> bool:
        """A probe just failed. Start Ollama if that is the whole problem. Never raises.

        Every condition here is a reason NOT to act, so the quiet path is the common one: the
        key is off, the host is somebody else's machine, cleanup is switched off (`wanted`),
        Ollama is not installed, Ollama is already running (booting, or wedged - restarting it
        would not help), or we have tried recently / often enough already.
        """
        if not self.autostart:
            return False
        if not host_is_local(self.host):
            return False
        if not self.wanted():
            return False
        launcher = self.launcher
        if launcher is None:
            return False
        try:
            if not launcher.installed():
                return False  # nothing to start: existing behaviour, no noise
            if launcher.running():
                log.debug("Ollama is running but not answering yet; not starting another one")
                return False
        except Exception:  # noqa: BLE001
            log.debug("could not inspect Ollama", exc_info=True)
            return False
        now = time.monotonic()
        with self._lock:
            if self.starts >= self.max_starts:
                log.debug("not starting Ollama again: already tried %d times this session", self.starts)
                return False
            if self._last_start and (now - self._last_start) < self.start_gap_s:
                log.debug("not starting Ollama again: last attempt was %.0f s ago", now - self._last_start)
                return False
            self.starts += 1
            self._last_start = now
            attempt = self.starts
        try:
            ok, how = launcher.start()
        except Exception as e:  # noqa: BLE001
            ok, how = False, f"{type(e).__name__}: {e}"
        if ok:
            log.info("started Ollama because it was not running (attempt %d of %d, via %s)",
                     attempt, self.max_starts, how)
        else:
            log.warning("could not start Ollama (attempt %d of %d): %s", attempt, self.max_starts, how)
        return ok

    def _cancel_timer(self) -> None:
        t, self._timer = self._timer, None
        if t is not None:
            try:
                t.cancel()
            except Exception:  # noqa: BLE001
                pass

    def _arm_timer(self) -> None:
        if self._timer is not None:
            return
        t = self._timer_factory(self.interval_s, self._tick)
        self._timer = t
        try:
            t.daemon = True
        except Exception:  # noqa: BLE001
            pass
        t.start()

    def _tick(self) -> None:
        with self._lock:
            self._timer = None
        if self.wanted():
            self.check(force=True)

    # -- entry points
    def start(self) -> bool:
        """First probe at startup. Never logs 'Ollama is back' (nothing was lost yet)."""
        up = self._probe()
        with self._lock:
            self._started = True
            self._last_probe = time.monotonic()
            self._ok = up
            if not up:
                self._arm_timer()
        if not up:
            self.maybe_start_ollama()
        return up

    def check(self, *, force: bool = False) -> bool:
        """Re-probe when the answer is currently False. Cheap and safe to call often."""
        with self._lock:
            if self._ok:
                return True
            if not force and (time.monotonic() - self._last_probe) < self.min_gap_s:
                return False
        up = self._probe()
        cb = None
        with self._lock:
            self._last_probe = time.monotonic()
            if up:
                self._ok = True
                self._cancel_timer()
                cb = self.on_back
            else:
                self._arm_timer()
        if up:
            log.info("Ollama is back; cleanup re-enabled")
        else:
            self.maybe_start_ollama()
        if cb is not None:
            try:
                cb()
            except Exception:  # noqa: BLE001
                log.exception("Ollama on_back callback failed")
        return up

    def mark_down(self, why: str = "") -> None:
        """A request just failed in a way that means Ollama is gone: re-arm the probe timer."""
        with self._lock:
            was = self._ok
            self._ok = False
            self._arm_timer()
        if was:
            log.warning("Ollama looks unreachable (%s); cleanup falls back to rules until it returns", why or "?")

    def stop(self) -> None:
        with self._lock:
            self._cancel_timer()


# The prompt with its examples, for one cleanup request (measured with gemma3:4b: 330 tokens), rounded up
# for models that cut words into more pieces.
PROMPT_OVERHEAD_TOKENS = 500


def reply_tokens(text: str) -> int:
    """The most tokens an answer may have: an edited text is no longer than the text (a runaway model stops here)."""
    return len(text) // 2 + 32


def context_needed(segment_words: int) -> int:
    """A deliberately pessimistic bound on one cleanup request, in tokens.

    The prompt, the segment's own words (about 1.3 tokens per spoken word) and the num_predict cap. That
    over-counts on purpose: the startup warning should fire before dictations start getting truncated.
    """
    words = max(0, int(segment_words))
    return int(PROMPT_OVERHEAD_TOKENS + words * 1.3 + words * 3 + 32)


# ---------------------------------------------------------------- the cold-model policy
# How long a /api/ps answer is reused. Long enough that a hands-free speech cleaned in a dozen
# segments asks once, short enough that the answer is still about now.
RESIDENT_CACHE_S = 2.0
# After a stall the model is asked again this often, each time after twice the wait. After that, only
# when somebody dictates, at most every BREAKER_RECHECK_S: a real cleanup on a busy computer is not free.
CARD_LOOK_S = 5.0  # between two looks at the free video memory while the model is loaded
CARD_SHORT_MB = 500  # less than this left, and ...
CARD_TAKEN_MB = 300  # ... this much of it taken by something else since: the model makes way
BREAKER_PROBES = 5
BREAKER_RECHECK_S = 600.0
COLD_SKIP_LOG = "cleanup skipped: model was not loaded (warming it for next time)"


def skip_because_cold(client: "OllamaClient | Any", *, level: str = "light", enabled: bool = True) -> bool:
    """True when this utterance should skip the LLM because the model is not in VRAM.

    Measured on a free GPU with gemma3:4b warm, a cleanup call takes 150-600 ms. Cold, it takes
    7-19 s, often long enough to hit the timeout and end with the rules-only text anyway. So: ask
    Ollama whether the model is resident (a few ms), and if it is not, start a background warm,
    use the rules-only text for this one, and let the NEXT dictation have the model. Nothing is
    lost either way; the rules pass always runs.

    `enabled` is llm.skip_when_cold (default true). An unknown answer (Ollama not answering
    /api/ps) is treated as "carry on": the monitor is the thing that decides Ollama is gone.
    """
    if not enabled:
        return False
    try:
        resident = client.resident()
    except Exception:  # noqa: BLE001 - a policy probe must never break a dictation
        log.debug("could not ask Ollama whether the model is loaded", exc_info=True)
        return False
    if resident is None or resident:
        return False
    try:
        client.warm_now(level=level)
    except Exception:  # noqa: BLE001
        log.debug("background warm failed to start", exc_info=True)
    log.info(COLD_SKIP_LOG)
    return True


class OllamaClient:
    def __init__(self, cfg: dict[str, Any], backtrack_phrases: list[str] | None = None):
        self.cfg = cfg
        self.backtrack_phrases = [str(p) for p in backtrack_phrases or [] if p]
        self.host = (cfg.get("host") or "http://127.0.0.1:11434").rstrip("/")
        self.model = cfg.get("model") or "gemma3:4b"
        self.prompt_style = cfg.get("prompt_style") or prompts.DEFAULT_STYLE
        self.polish_model = cfg.get("polish_model") or self.model
        self.timeout = float(cfg.get("timeout_ms", 2500)) / 1000
        self.timeout_per_word = float(cfg.get("timeout_per_word_ms", 80)) / 1000
        self.timeout_max = float(cfg.get("timeout_max_ms", 20000)) / 1000
        self.polish_timeout = float(cfg.get("polish_timeout_ms", 20000)) / 1000
        self.handsfree_timeout = float(cfg.get("handsfree_timeout_ms", 60000)) / 1000
        self.num_ctx = int(cfg.get("num_ctx", 4096))
        self.segment_words = int(cfg.get("segment_words", 400))
        need = context_needed(self.segment_words)
        if need > self.num_ctx:
            log.warning(
                "llm.segment_words is %d, so one cleanup request can need about %d tokens of "
                "context, but llm.num_ctx is only %d. Long dictations will be silently "
                "truncated by Ollama. Raise llm.num_ctx to at least %d, or lower "
                "llm.segment_words.", self.segment_words, need, self.num_ctx, need,
            )
        # The monitor does not treat a read timeout as a dead server, so a hung Ollama (the socket
        # accepts, nothing ever comes back) needs its own bounds, or every dictation would wait
        # out the whole per-word timeout:
        #   first_token_ms  the reply must START within this long of the cleanup step starting
        #                   (warm gemma3:4b starts in 100-300 ms); the whole reply still gets
        #                   timeout_for(text), also counted from the start
        #   breaker_s       after any stall or timeout, skip the model for this long (rules-only
        #                   text, zero wait) while a background probe checks whether it answers;
        #                   the breaker closes as soon as it does
        self.first_token_s = float(cfg.get("first_token_ms", 1500)) / 1000
        self.breaker_s = float(cfg.get("breaker_s", 30))
        self._breaker_lock = threading.Lock()
        self._breaker_until = 0.0
        self._breaker_reason = ""
        self._breaker_probe: threading.Thread | None = None
        self._breaker_recheck_at = 0.0
        self.hold: Callable[[], bool] = lambda: False  # True: no warm-ups and probes now (a call is running)
        self._unreachable_at = 0.0
        self.keep_alive = cfg.get("keep_alive", 300)
        self.temperature = float(cfg.get("temperature", 0))
        self.session = requests.Session()
        self.skip_when_cold = bool(cfg.get("skip_when_cold", True))
        # Free video memory in MB, or None when it is not known. With it, the model leaves the card as soon as
        # something else needs the room, and does not come back before there is room again.
        self.card_free: Callable[[], int | None] = lambda: None
        self._watch: threading.Timer | None = None
        self._free_beside = 0  # what was free while the model was loaded and nothing else had changed yet
        self._room_needed = 0
        self.last_ok = 0.0  # monotonic time of the last successful call (model known resident)
        self._warm_lock = threading.Lock()
        self._resident: bool | None = None  # cached /api/ps answer
        self._resident_at = 0.0
        self._resident_lock = threading.Lock()

    # ------------------------------------------------------------------ circuit breaker
    def breaker_open(self) -> bool:
        """True while cleanup is being skipped because the model stalled recently."""
        now = time.monotonic()
        if now >= self._breaker_until:
            return False
        if self._breaker_until == math.inf and now >= self._breaker_recheck_at and not self.hold():
            self._breaker_recheck_at = now + BREAKER_RECHECK_S
            threading.Thread(target=self._probe_once, name="llm-breaker", daemon=True).start()
        return True

    def trip(self, why: str) -> None:
        """The model stalled or timed out: skip it for `breaker_s` and probe in the background."""
        if self.breaker_s <= 0:
            return
        with self._breaker_lock:
            was_open = time.monotonic() < self._breaker_until
            self._breaker_until = max(self._breaker_until, time.monotonic() + self.breaker_s)
            self._breaker_reason = why
            start_probe = self._breaker_probe is None or not self._breaker_probe.is_alive()
            if start_probe:
                self._breaker_probe = threading.Thread(target=self._probe_loop, name="llm-breaker", daemon=True)
        if not was_open:
            log.warning("cleanup model %s (%s); using rules-only text until it answers again",
                        "stalled" if "stall" in why else "is slow", why)
        if start_probe:
            self._breaker_probe.start()

    def close_breaker(self) -> None:
        with self._breaker_lock:
            was_open = self._breaker_until > 0.0
            self._breaker_until = 0.0
            self._breaker_reason = ""
        if was_open:
            log.info("cleanup model is answering again; cleanup re-enabled")

    def probe_inference(self, timeout: float = 10.0) -> bool:
        """A real (tiny) chat round trip: is the model actually producing text, not just listening?"""
        r = self._ask("um so this is a quick check", "light", timeout=timeout, first_token_s=timeout,
                         bypass_breaker=True)
        return bool(r.used or r.reason.startswith("rejected"))

    def _probe_once(self) -> bool:
        try:
            ok = self.probe_inference()
        except Exception:  # noqa: BLE001 - the probe must never kill its thread noisily
            log.debug("breaker probe failed", exc_info=True)
            ok = False
        if ok:
            self.close_breaker()
        return ok

    def _probe_loop(self) -> None:
        wait = self.breaker_s
        for _ in range(BREAKER_PROBES):
            # a little before the breaker would close on its own, so a healthy model is back the
            # moment the window ends and a still-hung one keeps it open without a gap
            time.sleep(max(0.5, wait - 2.0))
            while self.hold():
                time.sleep(1.0)
            if self._breaker_until == 0.0 or self._probe_once():
                return
            wait *= 2
            with self._breaker_lock:
                if self._breaker_until == 0.0:
                    return
                self._breaker_until = max(self._breaker_until, time.monotonic() + wait)
        with self._breaker_lock:
            self._breaker_until = math.inf
            self._breaker_recheck_at = time.monotonic() + BREAKER_RECHECK_S
        log.info("the cleanup model still does not answer; asking again only after a dictation")

    # ------------------------------------------------------------------ helpers
    def available(self) -> bool:
        try:
            r = self.session.get(f"{self.host}/api/tags", timeout=1.0)
            return r.ok
        except requests.RequestException:
            return False

    def has_model(self, model: str | None = None) -> bool:
        model = model or self.model
        try:
            r = self.session.get(f"{self.host}/api/tags", timeout=2.0)
            names = [m.get("name", "") for m in r.json().get("models", [])]
            return any(n == model or n.split(":")[0] == model for n in names)
        except Exception:
            return False

    def warmup(self, model: str | None = None, level: str = "light") -> float:
        """Load the model into VRAM (keep_alive) and prime the prompt-prefix KV cache.

        Uses a real cleanup call with a long timeout so the model is loaded with exactly the
        options later calls use (a plain /api/generate load can be followed by a reload) and the
        few-shot system prompt is cached: first real call then costs ~50 ms instead of ~400 ms.
        """
        model = model or self.model
        t = time.perf_counter()
        # a cold load legitimately takes 7-19 s before the first token: no first-token bound,
        # and a background warmup neither waits for nor trips the breaker
        r = self._ask("um so this is a warm up sentence", level, model=model, timeout=180.0,
                         first_token_s=180.0, bypass_breaker=True)
        ms = (time.perf_counter() - t) * 1000
        if not r.used:
            log.warning("Ollama warmup of %s did not return a usable result (%s)", model, r.reason)
        return ms

    def keep_alive_s(self) -> float | None:
        """keep_alive in seconds (None = forever)."""
        ka = self.keep_alive
        if isinstance(ka, str):
            ka = ka.strip()
            if ka in ("-1", "forever", "inf"):
                return None
            try:
                if ka.endswith("m"):
                    return float(ka[:-1]) * 60
                if ka.endswith("h"):
                    return float(ka[:-1]) * 3600
                if ka.endswith("s"):
                    return float(ka[:-1])
                return float(ka)
            except ValueError:
                return None
        return None if ka is None or float(ka) < 0 else float(ka)

    def needs_warm(self, margin_s: float = 30.0) -> bool:
        """True if Ollama has probably unloaded the model (idle longer than keep_alive)."""
        ka = self.keep_alive_s()
        if ka is None:
            return self.last_ok == 0.0
        return self.last_ok == 0.0 or (time.monotonic() - self.last_ok) > max(0.0, ka - margin_s)

    def is_loaded(self, model: str | None = None, timeout: "float | tuple[float, float]" = (0.3, 0.5)) -> bool | None:
        """Ask Ollama whether the model is resident right now (GET /api/ps). None = unknown.

        /api/ps answers in a few ms, so the timeout is short: this runs inside the user's wait.
        No answer at all means a stalled Ollama, which trips the breaker so the very next call
        does not wait for it again.
        """
        model = model or self.model
        try:
            r = self.session.get(f"{self.host}/api/ps", timeout=timeout)
            r.raise_for_status()
            names = {m.get("name") or m.get("model") for m in (r.json().get("models") or [])}
            return any(n and (n == model or n.split(":")[0] == model.split(":")[0]) for n in names)
        except (requests.ConnectTimeout, requests.ConnectionError):
            # nothing listening: the monitor's business (it starts Ollama). Remembered for a
            # moment so the cleanup call right after this does not knock on the same door again.
            self._unreachable_at = time.monotonic()
            return None
        except requests.Timeout:
            self.trip("stalled: no answer to /api/ps")
            return None
        except Exception:  # noqa: BLE001
            return None

    def resident(self, max_age_s: float = RESIDENT_CACHE_S) -> bool | None:
        """is_loaded(), cached for a couple of seconds. None = could not tell.

        /api/ps costs a few milliseconds, which is nothing next to one dictation but is worth
        avoiding per segment when a whole hands-free speech is cleaned in a dozen of them.
        A True is also refreshed for free by every successful call (see `last_ok`).
        """
        now = time.monotonic()
        with self._resident_lock:
            if self._resident_at and (now - self._resident_at) < max_age_s:
                return self._resident
        value = self.is_loaded()
        with self._resident_lock:
            self._resident, self._resident_at = value, time.monotonic()
        return value

    def forget_resident(self) -> None:
        """Drop the cached /api/ps answer (used by the tests and after an explicit unload)."""
        with self._resident_lock:
            self._resident, self._resident_at = None, 0.0

    # ------------------------------------------------------------------ room on the card
    def no_room(self) -> bool:
        """The model had to leave the card, and the room it needs is still taken."""
        if not self._room_needed:
            return False
        free = self.card_free()
        if free is not None and free < self._room_needed:
            return True
        self._room_needed = 0
        return False

    def _answered(self) -> None:
        """The model just answered, so it is loaded."""
        self.last_ok = time.monotonic()
        with self._resident_lock:
            self._resident, self._resident_at = True, self.last_ok
        if self._watch is None:
            self._free_beside = 0
            self._look_again()

    def _look_again(self) -> None:
        self._watch = threading.Timer(CARD_LOOK_S, self._look_at_card)
        self._watch.daemon = True
        self._watch.start()

    def _look_at_card(self) -> None:
        """Every few seconds while the model is loaded: unload it at once when the card gets short."""
        self._watch = None
        idle = self.keep_alive_s()
        if not self.last_ok or (idle is not None and time.monotonic() - self.last_ok > idle):
            return  # Ollama has unloaded it by itself
        free = self.card_free()
        if free is None:
            return
        self._free_beside = max(self._free_beside, free)
        taken = self._free_beside - free
        if free < CARD_SHORT_MB and taken >= min(CARD_TAKEN_MB, self._free_beside / 2) and taken > 0:
            log.info("the graphics card has only %d MB left; unloading the cleanup model", free)
            if self.unload():
                time.sleep(1.0)  # until the driver counts the memory as free
                self._room_needed = (self.card_free() or 0) + CARD_SHORT_MB
            return
        self._look_again()

    def wait_warm(self, timeout: float) -> bool:
        """Wait for a warm-up that is running. False if it takes longer."""
        if not self._warm_lock.acquire(timeout=timeout):
            return False
        self._warm_lock.release()
        return True

    def warm_now(self, level: str = "light", *, asked: bool = False) -> bool:
        """Start a background warmup regardless of the idle timer (returns False if one is running).
        `asked`: the user wants the model now, so a full card is no reason to wait."""
        if self.hold() or not asked and self.no_room() or not self._warm_lock.acquire(blocking=False):
            return False

        def _run():
            try:
                ms = self.warmup(level=level if level in LEVEL_RULES else "light")
                log.info("LLM %s warm in %.0f ms", self.model, ms)
            finally:
                self._warm_lock.release()

        threading.Thread(target=_run, name="llm-warm", daemon=True).start()
        return True

    def warm_if_idle(self, level: str = "light") -> None:
        """Fire a warmup in a background thread when the model may have been unloaded.

        Called the moment the PTT key goes down so the reload overlaps with the user speaking.
        """
        if self.hold() or not self.needs_warm() or self.no_room() or not self._warm_lock.acquire(blocking=False):
            return

        def _run():
            try:
                ms = self.warmup(level=level if level in LEVEL_RULES else "light")
                log.info("LLM %s re-warmed in %.0f ms", self.model, ms)
            finally:
                self._warm_lock.release()

        threading.Thread(target=_run, name="llm-warm", daemon=True).start()

    def unload(self, model: str | None = None) -> bool:
        """Ask Ollama to evict the model from VRAM now (keep_alive 0)."""
        model = model or self.model
        try:
            r = self.session.post(f"{self.host}/api/generate", json={"model": model, "keep_alive": 0}, timeout=(0.3, 10))
            self.last_ok = 0.0
            self.forget_resident()
            log.info("Ollama unload %s -> HTTP %s", model, r.status_code)
            return r.ok
        except requests.RequestException as e:
            log.warning("Ollama unload failed: %s", e)
            return False

    def timeout_for(self, text: str) -> float:
        """Base timeout plus a per-word allowance, capped: long utterances need more decode time."""
        n_words = len(text.split())
        return min(self.timeout + n_words * self.timeout_per_word, max(self.timeout, self.timeout_max))

    @staticmethod
    def checked(said: str, wrote: str, *, polish: bool = False) -> tuple[str, str]:
        """(the dictation with the safe edits of the answer, ""), or (the dictation, why nothing was used)."""
        if not wrote.strip():
            return said, "empty"
        low, start = wrote.strip().lower(), said.lower()[:6]
        if any(low.startswith(p) for p in _BAD_PREFIXES) and not low.startswith(start):
            return said, "commentary prefix"
        text, wrong = guard.merge(said, wrote, free=polish)
        if wrong > _TOO_DIFFERENT:
            return said, f"{wrong:.0%} of the words differ"
        return text, ""

    @staticmethod
    def _strip(out: str) -> str:
        out = _THINK_RE.sub("", out).strip()
        # strip wrapping quotes / code fences the model may add
        out = re.sub(r"^```[a-z]*\n?|\n?```$", "", out).strip()
        if len(out) > 2 and out[0] in "\"'“" and out[-1] in "\"'”":
            out = out[1:-1].strip()
        return out

    # ------------------------------------------------------------------ main call
    def _read_reply(self, r: Any, t0: float, first_by: float, done_by: float, seen: list) -> tuple[str, str]:
        """Collect the reply. Returns (content, "") or ("", failure reason).

        Ollama streams one JSON object per line; the first one proves the model is producing
        text, so a hung or starved model is caught at `first_by` instead of at the end of the
        whole per-word allowance. A response object without iter_lines (a non-streamed reply,
        the unit-test fakes) is read in one go.
        """
        if not hasattr(r, "iter_lines"):
            return r.json().get("message", {}).get("content", ""), ""
        parts: list[str] = []
        got_first = False
        try:
            for line in r.iter_lines():
                now = time.perf_counter()
                if not line:
                    continue
                if not got_first:
                    got_first = True
                    seen.append(now)
                    if now > first_by:
                        return "", f"stalled: first token after {(now - t0) * 1000:.0f} ms"
                obj = json.loads(line)
                if obj.get("error"):
                    return "", f"error ollama: {str(obj['error'])[:120]}"
                parts.append((obj.get("message") or {}).get("content") or "")
                if obj.get("done"):
                    break
                if now > done_by:
                    return "", "timeout"
        finally:
            r.close()
        return "".join(parts), ""

    def _ask(self, text: str, level: str, *, model: str | None = None, timeout: float | None = None,
             started: float | None = None, first_token_s: float | None = None,
             bypass_breaker: bool = False, polish: bool = False) -> LLMResult:
        """One cleanup request. Never raises; on any failure returns the input with used=False.

        `started` is the perf_counter() time the caller's cleanup step began (it may already
        have spent part of the budget asking /api/ps); both bounds count from it, not from the
        moment this request is sent. `first_token_s` bounds the wait for the model to start
        answering (default llm.first_token_ms); `timeout` bounds the whole reply.
        """
        level = (level or "none").lower()
        if level == "none" or not text.strip():
            return LLMResult(text, False, 0.0, "level none")
        if level not in LEVEL_RULES:
            return LLMResult(text, False, 0.0, f"unknown level {level}")
        if not bypass_breaker and self.breaker_open():
            return LLMResult(text, False, 0.0, f"breaker open ({self._breaker_reason})")
        t = time.perf_counter() if started is None else started
        if not bypass_breaker and self._unreachable_at and time.monotonic() - self._unreachable_at < 1.0:
            # /api/ps found nothing listening a moment ago: do not pay a second connect timeout
            self._unreachable_at = 0.0
            return LLMResult(text, False, (time.perf_counter() - t) * 1000, "error ConnectTimeout")
        model = model or self.model
        timeout = timeout if timeout is not None else self.timeout_for(text)
        first = min(timeout, self.first_token_s if first_token_s is None else first_token_s)
        first_by, done_by = t + first, t + timeout
        body = {
            "model": model,
            "messages": prompts.messages(text, style=self.prompt_style, polish=polish),
            "stream": True,
            "think": False,  # Qwen3 / reasoning models: skip the thinking block
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": self.temperature,
                "num_predict": reply_tokens(text),
                "num_ctx": self.num_ctx,
                "top_p": 0.9,
                "repeat_penalty": 1.0,
            },
        }

        def _post():
            # the read timeout applies to every socket read: waiting for the first byte must end
            # at first_by, and no later gap between tokens may outlast the budget either
            read = max(0.05, first_by - time.perf_counter())
            return self.session.post(f"{self.host}/api/chat", json=body, timeout=(0.3, read), stream=True)

        seen: list[float] = []  # perf_counter() of the first streamed line, once it arrives
        try:
            r = _post()
            if not r.ok:
                # older Ollama without `think` support returns 400 -> retry once without it
                if r.status_code == 400 and "think" in body:
                    body.pop("think")
                    body["messages"][-1]["content"] += " /no_think"
                    r = _post()
                if not r.ok:
                    ms = (time.perf_counter() - t) * 1000
                    log.warning("Ollama HTTP %s: %s", r.status_code, r.text[:200])
                    return LLMResult(text, False, ms, f"http {r.status_code}")
            content, fail = self._read_reply(r, t, first_by, done_by, seen)
            ms = (time.perf_counter() - t) * 1000
            if fail:
                if fail.startswith(("stalled", "timeout")):
                    log.info("LLM %s after %.0f ms; using rules-only text", fail, ms)
                    if not bypass_breaker:
                        self.trip(fail)
                else:
                    log.warning("LLM call failed: %s", fail)
                return LLMResult(text, False, ms, fail)
            out = self._strip(content)
            self._answered()
        except requests.ConnectTimeout:
            # Nothing answered the socket at all: Ollama is gone, not slow. Said plainly here so
            # the caller flips llm_ok back to False and the monitor starts watching for it.
            ms = (time.perf_counter() - t) * 1000
            log.warning("no answer from Ollama at %s after %.0f ms; using rules-only text", self.host, ms)
            return LLMResult(text, False, ms, "error ConnectTimeout")
        except (requests.Timeout, requests.exceptions.ConnectionError) as e:
            # requests raises ConnectionError(ReadTimeoutError) from inside a streamed read
            if not isinstance(e, requests.Timeout) and "timed out" not in str(e).lower():
                ms = (time.perf_counter() - t) * 1000
                log.warning("LLM call failed: %s", e)
                return LLMResult(text, False, ms, f"error {type(e).__name__}")
            ms = (time.perf_counter() - t) * 1000
            reason = "timeout" if seen else f"stalled: no reply in {ms:.0f} ms"
            log.info("LLM %s; using rules-only text. Ollama hung, or another app is using the GPU", reason)
            if not bypass_breaker:
                self.trip(reason)
            return LLMResult(text, False, ms, reason)
        except (requests.RequestException, ValueError) as e:
            ms = (time.perf_counter() - t) * 1000
            log.warning("LLM call failed: %s", e)
            return LLMResult(text, False, ms, f"error {type(e).__name__}")

        merged, reason = self.checked(text, out, polish=polish)
        if reason:
            log.info("LLM output rejected (%s): %d characters for %d", reason, len(out), len(text))
            log.debug("rejected output: %r", out[:120])
            return LLMResult(text, False, ms, f"rejected: {reason}")
        return LLMResult(merged, True, ms, "ok")

    def cleanup(self, text: str, level: str, *, timeout: float | None = None, started: float | None = None,
                bypass_breaker: bool = False) -> LLMResult:
        """Clean the sentences that need it (guard.parts_for_model) and leave the others alone.

        Line breaks stay out of the requests, so no answer can lose one. A long stretch goes in segments of
        about `segment_words`, cut between sentences; a segment that fails keeps the speaker's words and
        does not spoil the others. `used` is True when at least one answer was used.
        """
        level = (level or "none").lower()
        if level == "none" or not text.strip():
            return LLMResult(text, False, 0.0, "level none")
        spans = guard.parts_for_model(text, self.backtrack_phrases)
        if not spans:
            body = text.strip()
            at = text.index(body)
            spans = [(at, at + len(body))] if "\n" not in body else [
                (m.start(), m.end()) for m in re.finditer(r"[^\n]+", text) if m.group(0).strip()]
        out, pos, ms, used, failed = "", 0, 0.0, 0, []
        total = 0
        for a, b in spans:
            done = []
            for seg in segment_text(text[a:b], self.segment_words):
                # the breaker is checked every time: once one request stalls, the rest cost nothing
                r = self._ask(seg, level, timeout=timeout, started=started if not total else None,
                              bypass_breaker=bypass_breaker)
                total += 1
                ms += r.ms
                used += r.used
                if not r.used:
                    failed.append(r.reason)
                done.append(r.text)
            out += text[pos:a] + " ".join(done)
            pos = b
        out += text[pos:]
        if not failed:
            reason = "ok"
        else:
            reason = failed[0] if total == 1 else f"{len(failed)}/{total} parts kept as said ({'; '.join(failed[:3])})"
        return LLMResult(out, used > 0, ms, reason)

    def cleanup_long(self, text: str, level: str, *, started: float | None = None) -> LLMResult:
        """`cleanup` for a whole hands-free speech, which is worth a longer wait."""
        return self.cleanup(text, level, timeout=self.handsfree_timeout, started=started)

    def polish(self, text: str) -> LLMResult:
        """High-quality pass with the big model (slow; used by the polish hotkey)."""
        # the polish model may be a different, cold one: only the whole-reply bound applies
        return self._ask(text, "high", model=self.polish_model, timeout=self.polish_timeout,
                         first_token_s=self.polish_timeout, polish=True)


# ---------------------------------------------------------------- long-text helpers
# A sentence that opens with one of these is a spoken correction of the sentence before it.
_CORRECTION_LEAD = re.compile(
    r"^(?:no\b[,.!]?(?:\s*no\b[,.!]?)?(?:\s*wait\b[,.!]?)?|wait\b[,.!]?|oops\b[,.!]?|scratch that\b|"
    r"strike that\b|i meant?\b(?: to say)?|actually\b[,.]?|let me rephrase\b|correction\b[,.:]?)",
    re.IGNORECASE,
)


def segment_text(text: str, max_words: int) -> list[str]:
    """Split text into segments of roughly `max_words`, breaking only at sentence ends.

    A single sentence longer than the limit (speech with no detectable pauses) is split on
    word count, so no segment can exceed about twice the limit.
    """
    text = text.strip()
    if not text:
        return []
    if len(text.split()) <= max_words:
        return [text]
    # A spoken self-correction ("No, no, wait. I meant to say ...") only makes sense next to the
    # sentence it corrects, so a sentence that opens with a correction cue is glued to the one
    # before it instead of ever starting a new segment on its own.
    glued: list[str] = []
    for s in sentences(text):
        if glued and _CORRECTION_LEAD.match(s):
            glued[-1] = glued[-1] + " " + s
        else:
            glued.append(s)
    segs: list[str] = []
    cur: list[str] = []
    cur_words = 0
    for s in glued:
        n = len(s.split())
        if n > max_words:  # runaway sentence with no punctuation: hard-split on words
            if cur:
                segs.append(" ".join(cur))
                cur, cur_words = [], 0
            w = s.split()
            for i in range(0, len(w), max_words):
                segs.append(" ".join(w[i:i + max_words]))
            continue
        if cur and cur_words + n > max_words:
            segs.append(" ".join(cur))
            cur, cur_words = [], 0
        cur.append(s)
        cur_words += n
    if cur:
        segs.append(" ".join(cur))
    return segs
