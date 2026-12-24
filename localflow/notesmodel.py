"""The language model that writes call notes: set up on request, started only to write, and removed again.

It is one file of weights and the server program of llama.cpp, in a folder of the app. Both come from their
publishers' pages in a pinned version with a known SHA-256, and need no installer and no administrator. A
model that Ollama already has here is used instead when it is good enough.
"""
from __future__ import annotations

import contextlib
import ctypes
import errno
import hashlib
import http.client
import json
import logging
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple
from urllib.parse import urlsplit

from . import callname, gpu, notes_draft
from .llm import host_is_local

log = logging.getLogger("localflow.notesmodel")


class Download(NamedTuple):
    url: str
    bytes: int
    sha256: str

    @property
    def name(self) -> str:
        return self.url.rsplit("/", 1)[1]


RUNTIME = Download("https://github.com/ggml-org/llama.cpp/releases/download/b13368/llama-b13368-bin-win-cpu-x64.zip",
                   27446602, "6ddc1b22f4d41c191097cb1474e6ccc64d76f006c2b178cb04c61e64cddc103f")  # the build of v1.2.0
WEIGHTS = Download("https://huggingface.co/openbmb/MiniCPM5-2B-GGUF/resolve/8ad02b786ab81e33d465e1c80562640c55ab2877/MiniCPM5-2B-Q4_K_M.gguf",
                   1561318368, "ec2d5801640099e97d8d7e8003ad4d81f336e757811f03a26173dddf386602fd")
GOOD_IN_OLLAMA: tuple[str, ...] = ()  # models that passed the same test calls; none has been tried yet
MEMORY_GB = 2.0  # this much must be free
MEMORY_TEXT = "about 1.7 GB of free memory, only while it writes; with less it waits"
TIME_TEXT = "about 1 to 2 minutes per call on a laptop, in the background; it makes way when you dictate"
CONTEXT = 3072
THREADS = 2
# small models like to repeat themselves
NOT_AGAIN = {"dry_multiplier": 0.8, "dry_base": 1.75, "dry_allowed_length": 8, "dry_penalty_last_n": 160, "repeat_last_n": 96}

SERVER = "llama-server.exe"
START_S = 180.0
SILENT_S = 300.0  # longest wait for the next word; the first one comes after it has read the call
WAITS = (2, 5, 15, 30, 60)  # seconds before a broken download goes on; starts again whenever something arrived
ROOM = 500_000_000  # left free on the disk
NO_WINDOW, BELOW_NORMAL = 0x08000000, 0x00004000


class Problem(Exception):
    """Something that went wrong, in words for the user."""


class NoMemory(Problem):
    """Later there may be more."""


class Cancelled(Exception):
    pass


OFFLINE = "There is no internet connection, or the download page cannot be reached."
BLOCKED = "The download was blocked. This is often a company's proxy or security policy; your IT department can tell."
BROKEN_OFF = "The download broke off several times. Try again later; it goes on where it stopped."
DAMAGED = "The download arrived damaged and was deleted. Please try again."
FULL = "There is not enough free disk space. {need:.1f} GB are needed."
FORBIDDEN = "Windows or a security policy of your company does not allow the model's program to run."
NO_MEMORY = "There is too little free memory right now. Close some programs and try again."
NO_START = "The model's program does not run on this computer."


def folder() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "LocalFlow" / "notes-model"


# ---------------------------------------------------------------- the files
def _marker() -> dict[str, str]:
    return {"runtime": RUNTIME.sha256, "weights": WEIGHTS.sha256}


def installed() -> bool:
    """Set up here, and tried once."""
    at = folder()
    try:
        return (json.loads((at / "ready.json").read_text(encoding="utf-8")) == _marker()
                and (at / "runtime" / SERVER).is_file() and (at / WEIGHTS.name).stat().st_size == WEIGHTS.bytes)
    except (OSError, ValueError):
        return False


def on_disk() -> int:
    """Bytes the model takes here, finished or not."""
    try:
        return sum(p.stat().st_size for p in folder().rglob("*") if p.is_file())
    except OSError:
        return 0


def remove() -> bool:
    shutil.rmtree(folder(), ignore_errors=True)
    return not folder().exists()


def _sha256(path: Path, stop: Callable[[], bool]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            if stop():
                raise Cancelled
            digest.update(block)
    return digest.hexdigest()


def fetch(item: Download, to: Path, progress: Callable[[int], None], stop: Callable[[], bool],
          sleep: Callable[[float], Any] = time.sleep) -> None:
    """Download one file, going on where an earlier try stopped. Raises Problem or Cancelled."""
    if to.is_file() and to.stat().st_size == item.bytes and _sha256(to, stop) == item.sha256:
        progress(item.bytes)
        return
    part = to.with_name(to.name + ".part")
    tries = 0
    while (have := part.stat().st_size if part.is_file() else 0) != item.bytes:
        if have > item.bytes:
            part.unlink()
            continue
        progress(have)
        try:
            _fetch_rest(item, part, have, progress, stop)
        except (OSError, http.client.HTTPException) as e:
            why = _reason(e)
            if part.is_file() and part.stat().st_size > have:
                tries = 0
            if tries == len(WAITS) or why in (BLOCKED, FULL):
                raise Problem(why.format(need=(item.bytes + ROOM) / 1e9)) from e
            log.info("a download broke off (%s)", type(e).__name__)
            for _ in range(WAITS[tries] * 10):
                if stop():
                    raise Cancelled from None
                sleep(0.1)
            tries += 1
    if _sha256(part, stop) != item.sha256:
        part.unlink()
        raise Problem(DAMAGED)
    os.replace(part, to)


def _fetch_rest(item: Download, part: Path, have: int, progress: Callable[[int], None], stop: Callable[[], bool]) -> None:
    ask = urllib.request.Request(item.url, headers={"User-Agent": "LocalFlow", **({"Range": f"bytes={have}-"} if have else {})})
    with urllib.request.urlopen(ask, timeout=30) as reply:
        if reply.headers.get_content_type() == "text/html":  # the page of a proxy instead of the file
            raise PermissionError(errno.EACCES, "blocked")
        have = have if reply.status == 206 else 0
        with open(part, "ab" if have else "wb") as f:
            while have < item.bytes and (block := reply.read(1 << 18)):
                if stop():
                    raise Cancelled
                f.write(block)
                have += len(block)
                progress(have)
    if have < item.bytes:
        raise ConnectionError("the download ended early")


def _reason(e: Exception) -> str:
    cause = e.reason if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError) else e
    if isinstance(cause, urllib.error.HTTPError):
        return BLOCKED if cause.code in (401, 403, 407, 451) else OFFLINE
    if isinstance(cause, (ssl.SSLCertVerificationError, PermissionError)) or "Tunnel connection failed" in str(cause):
        return BLOCKED
    if isinstance(cause, OSError) and (cause.errno == errno.ENOSPC or getattr(cause, "winerror", 0) in (39, 112)):
        return FULL
    if isinstance(cause, (socket.gaierror, ConnectionRefusedError)):
        return OFFLINE
    return BROKEN_OFF


def _unpack(archive: Path, to: Path) -> None:
    fresh = to.with_name(to.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(fresh, [name for name in z.namelist() if not name.endswith(".exe") or name.endswith(SERVER)])
    program = next(fresh.rglob(SERVER)).parent  # some versions have everything in a folder
    shutil.rmtree(to, ignore_errors=True)
    os.replace(program, to)
    shutil.rmtree(fresh, ignore_errors=True)


# ---------------------------------------------------------------- the model at work
def _free_memory_gb() -> float:
    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong), *((name, ctypes.c_ulonglong) for name in (
            "total", "free", "total_page", "free_page", "total_virtual", "free_virtual", "extended"))]

    status = Status(size=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.free / 1e9


def _end_with_us(process: subprocess.Popen) -> Any:
    """Windows ends the process when the returned handle is closed, so also when this app is killed."""
    class Limits(ctypes.Structure):
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("sets", ctypes.c_size_t * 2),
                    ("count", ctypes.c_uint32), ("affinity", ctypes.c_size_t), ("priority", ctypes.c_uint32 * 2),
                    ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = ctypes.c_void_p
    job = k32.CreateJobObjectW(None, None)
    limits = Limits(flags=0x2000)  # KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(limits), ctypes.sizeof(limits))
    if not k32.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(int(process._handle))):
        log.info("the model's program is not tied to the app (%d)", ctypes.get_last_error())
    return lambda: k32.CloseHandle(ctypes.c_void_p(job))


Ask = Callable[[list, int, float], str]  # (messages, most tokens, repeat penalty) -> the answer


def _start(port: int) -> list[str]:
    at = folder()
    return [str(at / "runtime" / SERVER), "--model", str(at / WEIGHTS.name), "--host", "127.0.0.1", "--port", str(port),
            "--ctx-size", str(CONTEXT), "--threads", str(THREADS), "--threads-batch", str(THREADS), "--parallel", "1", "--cache-ram", "0",
            "-lm", "none",  # loaded, not mapped: a third less memory
            "--jinja", "--reasoning-budget", "0", "--offline", "--no-webui", "--log-disable"]


def _read(reply: Any) -> str:
    """The answer as it is written, one event a line, until it is complete or only repeats itself."""
    text = ""
    for line in reply:
        line = line.strip().removeprefix(b"data:").strip()
        if not line.startswith(b"{"):
            continue
        event = json.loads(line)
        said = event["choices"][0]["delta"] if event.get("choices") else event.get("message") or {}
        piece = said.get("content") or ""
        text += piece
        if "\n" in piece and notes_draft.enough(text):
            break
    return text


@contextlib.contextmanager
def _own_server(busy: Callable[[], bool]) -> Iterator[Ask]:
    """The model as a process of its own, which is ended afterwards and gives its memory back."""
    if _free_memory_gb() < MEMORY_GB:
        raise NoMemory(NO_MEMORY)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    key = secrets.token_hex(16)
    try:
        process = subprocess.Popen(
            _start(port), env={**os.environ, "LLAMA_API_KEY": key}, cwd=folder(), creationflags=NO_WINDOW | BELOW_NORMAL,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        log.warning("the model's program could not be started: %s", e)
        raise Problem(FORBIDDEN if getattr(e, "winerror", 0) in (5, 225, 1260, 4551) else NO_START) from e
    release = _end_with_us(process)
    address = f"http://127.0.0.1:{port}"

    def ask(messages: list, max_tokens: int, penalty: float = 1.0) -> str:
        body = {"messages": messages, "stream": True, "temperature": 0, "top_k": 1, "max_tokens": max_tokens, "cache_prompt": True,
                "chat_template_kwargs": {"enable_thinking": False}, "repeat_penalty": penalty, **NOT_AGAIN}
        return callname.post(f"{address}/v1/chat/completions", body, busy, SILENT_S, {"Authorization": f"Bearer {key}"}, _read)

    try:
        until = time.monotonic() + START_S
        while _get(f"{address}/health") is None:
            if busy():
                raise callname.Interrupted
            if process.poll() is not None:
                log.warning("the model's program ended at once (0x%08X)", process.returncode & 0xFFFFFFFF)
                raise Problem(NO_START)
            if time.monotonic() > until:
                raise Problem(NO_START)
            time.sleep(0.1)
        yield ask
    finally:
        process.kill()
        process.wait(5)
        release()


def _get(address: str) -> bytes | None:
    """What a server on this computer answers, or None."""
    url = urlsplit(address)
    link = http.client.HTTPConnection(url.hostname or "", url.port, timeout=2)
    try:
        link.request("GET", url.path)
        reply = link.getresponse()
        return reply.read() if reply.status == 200 else None
    except (OSError, http.client.HTTPException):
        return None
    finally:
        link.close()


def _ollama_models(host: str) -> list[str]:
    try:
        return [m["name"] for m in json.loads(_get(f"{host}/api/tags") or "{}")["models"]]
    except (ValueError, KeyError, TypeError):
        return []


class NotesModel:
    """Whatever can write notes on this computer now."""

    def __init__(self, cfg: dict[str, Any]):
        self._llm, self._cleanup = cfg["llm"], cfg["cleanup"]
        self._host = str(self._llm.get("host") or "").rstrip("/")
        self._in_ollama = ""  # a good model that Ollama has, as of the last look

    @property
    def ready(self) -> bool:
        return bool(self._in_ollama) or installed()

    @property
    def name(self) -> str:
        return f"{self._in_ollama} in Ollama" if self._in_ollama and not self._own_first() else WEIGHTS.name

    def _own_first(self) -> bool:
        """Ollama's model is bigger, so without an NVIDIA card the small one is faster."""
        return installed() and not gpu.nvidia_present()

    def refresh(self) -> None:
        """Look what Ollama has. It takes a moment when Ollama is not there, so not on a thread with windows."""
        found = ""
        if GOOD_IN_OLLAMA and self._llm.get("enabled") not in (False, "off", "false") and host_is_local(self._host):
            have = _ollama_models(self._host)
            found = next((name for name in GOOD_IN_OLLAMA if name in have), "")
        self._in_ollama = found

    def write(self, lines: list[tuple[str, str]], me: str, caller: str, busy: Callable[[], bool], asked: bool = False) -> notes_draft.Draft:
        """`asked`: also for a call that does not look like support. Raises Problem, callname.Interrupted, OSError or ValueError."""
        with self._asking(busy) as ask:
            return notes_draft.draft(lines, me, caller, ask, asked)

    @contextlib.contextmanager
    def _asking(self, busy: Callable[[], bool]) -> Iterator[Ask]:
        self.refresh()
        if self._in_ollama and not self._own_first():
            yield self._ollama(self._in_ollama, busy)
        elif installed():
            with _own_server(busy) as ask:
                yield ask
        else:
            raise Problem("The AI model for notes is not there.")

    def _ollama(self, model: str, busy: Callable[[], bool]) -> Ask:
        # a model that dictation uses stays loaded as it would after a dictation, and any other goes at once
        shared = model == self._llm.get("model") and gpu.nvidia_present() and str(self._cleanup.get("level", "none")).lower() != "none"
        keep = self._llm.get("keep_alive", 0) if shared else 0

        def ask(messages: list, max_tokens: int, penalty: float = 1.0) -> str:
            body = {"model": model, "messages": messages, "stream": True, "keep_alive": keep,
                    "options": {"temperature": 0, "num_predict": max_tokens, "num_ctx": CONTEXT, "repeat_penalty": penalty, **NOT_AGAIN}}
            return callname.post(f"{self._host}/api/chat", body, busy, SILENT_S, read=_read)

        return ask


# ---------------------------------------------------------------- setting it up
class Setup:
    """Downloads the model, tries it once, and says how far it is. One at a time."""

    def __init__(self, finished: Callable[[str], None]):
        """`finished` gets "" when the model is ready, or what went wrong."""
        self._finished = finished
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.stage = ""  # what it is doing, for the user
        self.done, self.total = 0, RUNTIME.bytes + WEIGHTS.bytes
        self.problem = ""

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start(self) -> None:
        with self._lock:
            if self.running:
                return
            before, self._stop = self._thread, threading.Event()
            self.problem, self.stage, self.done = "", "Starting", 0
            self._thread = threading.Thread(target=self._run, args=(before, self._stop), name="notes-setup", daemon=True)
            self._thread.start()

    def cancel(self, wait: float = 0.0) -> None:
        """Stop. What was downloaded stays, and the next start goes on from there."""
        self._stop.set()
        if wait and self._thread is not None:
            self._thread.join(wait)

    def _run(self, before: threading.Thread | None, stop: threading.Event) -> None:
        if before is not None:
            before.join()  # it was cancelled, and may still have the file open
        problem = ""
        try:
            self._install(stop.is_set)
            log.info("the model for call notes is set up")
        except (Cancelled, callname.Interrupted):
            log.info("the setup of the model for call notes was cancelled")
            return
        except Problem as e:
            problem = str(e)
        except OSError as e:
            problem = _reason(e).format(need=(self.total + ROOM) / 1e9) if _reason(e) == FULL else f"Windows reports: {e.strerror or type(e).__name__}."
        except Exception as e:
            problem = NO_START
            log.warning("setting up the model for call notes: %s", type(e).__name__)
        if stop.is_set():
            return
        if problem:
            log.warning("the model for call notes could not be set up: %s", problem)
        self.problem, self.stage = problem, ""
        stop.set()
        self._finished(problem)

    def _install(self, stop: Callable[[], bool]) -> None:
        at = folder()
        at.mkdir(parents=True, exist_ok=True)
        need = self.total + RUNTIME.bytes * 3 + ROOM
        if shutil.disk_usage(at).free + on_disk() < need:
            raise Problem(FULL.format(need=need / 1e9))
        self.stage = "Downloading"
        archive = at / RUNTIME.name

        def progress(before: int) -> Callable[[int], None]:
            return lambda have: setattr(self, "done", before + have)

        fetch(RUNTIME, archive, progress(0), stop)
        fetch(WEIGHTS, at / WEIGHTS.name, progress(RUNTIME.bytes), stop)
        self.stage = "Trying it out"
        _unpack(archive, at / "runtime")
        with _own_server(stop) as ask:
            if "three" not in ask([{"role": "user", "content": 'Which word comes next: "one, two, ..."? Answer with that word only.'}], 40).lower():
                raise Problem(NO_START)
        (at / "ready.json").write_text(json.dumps(_marker()), encoding="utf-8")
        for old in at.iterdir():  # what an earlier version of the app used
            if old.name not in ("ready.json", "runtime", WEIGHTS.name):
                shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)
