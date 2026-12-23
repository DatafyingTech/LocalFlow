"""The saved text of a call: a journal while it runs, a .txt when it ends.

Every record is on disk before the next one is written, so a call that is cut off by a crash, a
restart or an update can be turned into a transcript at the next start (`recover`).
"""
from __future__ import annotations

import datetime as dt
import errno
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

from .callname import NAMED
from .filetranscribe import _write_new

log = logging.getLogger("localflow.calltranscript")

JOURNAL, RECOVERING = ".journal.jsonl", ".recovering.jsonl"
OPEN_EVERY_S = 3.0  # live text goes to the journal at most this often per side
RETRY_S = 5.0
JOIN_GAP_S = 3.0  # consecutive lines of one speaker closer than this become one
RECOVERED = "Recovered after LocalFlow closed unexpectedly"

Record = dict[str, Any]


def folders(cfg: dict[str, Any]) -> list[Path]:
    """Where transcripts go: the folder in `call.folder`, then the default one if that cannot be used."""
    default = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "LocalFlow" / "calls"
    chosen = str((cfg.get("call") or {}).get("folder") or "")
    return list(dict.fromkeys([Path(os.path.expandvars(chosen)).expanduser() if chosen else default, default]))


def latest(where: list[Path]) -> Path | None:
    """The newest transcript in the folders."""
    found = []
    for folder in where:
        try:
            found += [(p.stat().st_mtime, p) for p in folder.glob("*.txt") if NAMED.fullmatch(p.stem)]
        except OSError:
            continue
    return max(found, default=(0, None))[1]


class Transcript:
    """One call, saved in the first of the folders `where` that can be used. `problem` says why
    nothing is being saved, and is empty while saving works."""

    def __init__(self, where: list[Path], me: str, caller: str, started: dt.datetime, *, clock=time.monotonic):
        self.problem = ""
        self.moved = False  # the first folder could not be used
        started = started.replace(microsecond=0)  # as the journal has it
        (self._where, *self._others), self._started, self._clock = where, started, clock
        self._names = {"me": me, "caller": caller}
        self._records: list[Record] = []
        self._opened: dict[str, float] = {}  # side -> when its live text was last written
        self._open_ids: set[str] = set()
        self._file = None
        self._path: Path | None = None
        self._left: list[Path] = []  # journals in folders that could no longer be used
        self._unsaved: list[bytes] = []
        self._retry_at = 0.0
        self._finished = False
        self._end: Record | None = None
        self._head = {"type": "start", "v": 1, "started": started.isoformat(timespec="seconds"),
                      "me": me, "caller": caller}
        self._write(self._head)

    # -------------------------------------------------------------- during the call
    def line(self, kind: str, ident: str, t0: float, t1: float, text: str) -> None:
        self._keep({"type": "line", "kind": kind, "id": ident, "t0": round(t0, 2), "t1": round(t1, 2), "text": text})
        self._open_ids.discard(ident)

    def live(self, kind: str, ident: str, t0: float, text: str) -> None:
        """Text of a segment that is still being spoken, kept in case the call is cut off."""
        now = self._clock()
        if now - self._opened.get(kind, -OPEN_EVERY_S) >= OPEN_EVERY_S:
            self._opened[kind] = now
            self._open_ids.add(ident)
            self._write({"type": "open", "kind": kind, "id": ident, "t0": round(t0, 2), "text": text})

    def drop(self, ident: str) -> None:
        """The segment turned out to be echo or noise: forget its live text."""
        if ident in self._open_ids:
            self._open_ids.discard(ident)
            self._write({"type": "drop", "id": ident})

    def note(self, t0: float, text: str) -> None:
        self._keep({"type": "note", "t0": round(t0, 2), "text": text})

    def retry(self) -> None:
        """Try again to save what could not be saved."""
        if self._unsaved and self._clock() >= self._retry_at:
            self._flush()

    # -------------------------------------------------------------- at the end
    def finish(self, t_end: float, always: bool = False) -> Path | None:
        """Write the .txt and delete the journal. None when nothing was said, unless `always`.
        Raises OSError."""
        out = None
        if always or any(r["type"] == "line" for r in self._records):
            if self._end is None:
                self._end = {"type": "end", "t1": t_end}
                self._write(self._end)
            while out is None:
                try:
                    self._where.mkdir(parents=True, exist_ok=True)
                    out = _write_checked(self._where, self._stem(), self.text(t_end))
                except OSError:
                    self._close_file()
                    if not self._next_folder():
                        raise
                    self._flush()
        self._finished = True
        self._close_file()
        for journal in [*self._left, *([self._path] if self._path else [])]:
            _delete(journal)
        return out

    def text(self, t_end: float) -> str:
        return render(self._records, self._names, self._started, t_end)

    def restorable(self) -> bool:
        """The journal holds everything, so the next start can make the transcript."""
        return self._path is not None and self._path.exists() and not self._unsaved

    # -------------------------------------------------------------- journal
    def _stem(self) -> str:
        return self._path.name[: -len(JOURNAL)] if self._path else _stem(self._started)

    def _keep(self, record: Record) -> None:
        self._records.append(record)
        self._write(record)

    def _write(self, record: Record) -> None:
        if self._finished:  # text that came too late must not start a new journal
            return
        self._unsaved.append(_encode(record))
        if not self.problem or self._clock() >= self._retry_at:
            self._flush()

    def _flush(self) -> None:
        try:
            if self._file is None:
                self._open_file()
            while self._unsaved:
                data = self._unsaved[0]
                if self._file.write(data) != len(data):
                    raise OSError(errno.ENOSPC, "disk full")
                os.fsync(self._file.fileno())
                self._unsaved.pop(0)
            self.problem = ""
        except OSError as e:
            self._close_file()
            if self._next_folder():
                self._flush()
                return
            if not self.problem:
                log.warning("the call transcript cannot be saved right now (%s)", type(e).__name__)
            self.problem = "disk full" if e.errno == errno.ENOSPC else "folder unavailable"
            self._retry_at = self._clock() + RETRY_S

    def _next_folder(self) -> bool:
        """Go on in the next folder, from the start of the call. False when there is none."""
        if not self._others:
            return False
        log.warning("the folder for call transcripts cannot be used; trying the default one")
        self.moved = True
        if self._path is not None:
            self._left.append(self._path)
        self._where, self._path = self._others.pop(0), None
        self._unsaved = self._everything()
        return True

    def _everything(self) -> list[bytes]:
        return [_encode(r) for r in [self._head, *self._records, self._end] if r]

    def _open_file(self) -> None:
        self._where.mkdir(parents=True, exist_ok=True)
        if self._path is not None:
            if not self._path.exists():  # the folder was removed: write everything again
                self._unsaved = self._everything()
            self._file = open(self._path, "ab", buffering=0)
            self._file.write(b"\n")  # ends a record that was only half written
            return
        number, stem = 1, _stem(self._started)
        while True:
            name = stem if number == 1 else f"{stem} ({number})"
            path = self._where / (name + JOURNAL)
            if not (self._where / (name + ".txt")).exists() and not (self._where / (name + RECOVERING)).exists():
                try:
                    self._file = open(path, "xb", buffering=0)
                    self._path = path
                    return
                except FileExistsError:
                    pass
            number += 1

    def _close_file(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None


def _encode(record: Record) -> bytes:
    return json.dumps(record, ensure_ascii=False).encode() + b"\n"


# ---------------------------------------------------------------- text
def render(records: list[Record], names: dict[str, str], started: dt.datetime, t_end: float) -> str:
    ended = started + dt.timedelta(seconds=t_end)
    length = f"{round(t_end / 60)} min" if t_end >= 60 else f"{round(t_end)} s"
    joined: list[Record] = []
    for r in sorted(records, key=lambda r: r["t0"]):
        last = joined[-1] if joined else None
        if last and r["type"] == last["type"] == "line" and r["kind"] == last["kind"] and r["t0"] - last["t1"] < JOIN_GAP_S:
            last["text"] += " " + r["text"]
            last["t1"] = max(last["t1"], r["t1"])
        else:
            joined.append(dict(r))
    lines = ["Call transcript", f"{started:%Y-%m-%d, %H:%M} to {ended:%H:%M} ({length})", ""]
    for r in joined:
        at = started + dt.timedelta(seconds=r["t0"])
        said = f"{names[r['kind']]}: {r['text']}" if r["type"] == "line" else f"({r['text']})"
        lines.append(f"[{at:%H:%M:%S}] {said}")
    return "\n".join(lines) + "\n"


def _stem(started: dt.datetime) -> str:
    return f"{started:%Y-%m-%d %H-%M} call"


def _write_checked(where: Path, stem: str, text: str) -> Path:
    out = _write_new(where, stem, text)
    with open(out, "rb+") as f:
        os.fsync(f.fileno())
    if out.read_text(encoding="utf-8") != text:
        out.unlink(missing_ok=True)
        raise OSError(errno.EIO, "the transcript did not reach the disk")
    return out


def _delete(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as e:
        log.warning("could not delete a finished call journal (%s)", type(e).__name__)


# ---------------------------------------------------------------- recovery
def recover(where: Path) -> list[Path]:
    """Turn the journals of calls that were cut off into transcripts."""
    out = []
    try:
        journals = sorted([*where.glob("*" + JOURNAL), *where.glob("*" + RECOVERING)])
    except OSError:
        return []
    for journal in journals:
        stem = journal.name.removesuffix(JOURNAL).removesuffix(RECOVERING)
        claimed = journal.with_name(stem + RECOVERING)
        try:
            os.rename(journal, claimed)  # Windows refuses while another process is still writing it
            text = _recovered_text(claimed.read_text(encoding="utf-8", errors="replace"))
            if text and not _is_there(where / f"{stem}.txt", text):
                out.append(_write_checked(where, stem, text))
        except OSError as e:
            log.info("left a call journal alone (%s)", type(e).__name__)
            continue
        _delete(claimed)
    return out


def _is_there(path: Path, text: str) -> bool:
    """The transcript was written, and only its journal was left when the app closed."""
    return path.exists() and path.read_text(encoding="utf-8", errors="replace") == text


def _recovered_text(journal: str) -> str:
    meta: Record = {}
    kept: dict[str, Record] = {}  # by id: a record can be in the journal twice after a failed write
    live: dict[str, Record] = {}
    end = 0.0
    finished = None
    for raw in journal.splitlines():
        try:
            r = json.loads(raw)
            kind = r["type"]
            if kind == "start":
                meta = {"started": dt.datetime.fromisoformat(r["started"]), "me": r["me"], "caller": r["caller"]}
                continue
            if kind == "open":
                live[r["id"]] = {**r, "type": "line", "t1": r["t0"]}
            elif kind in ("line", "note"):
                kept[r.get("id") or raw] = r
            elif kind == "end":
                finished = r["t1"]
            if kind in ("line", "drop"):
                live.pop(r["id"], None)
            end = max(end, r.get("t1", r.get("t0", 0.0)))
        except (ValueError, KeyError, TypeError):
            continue  # a record cut short by the crash
    if meta and finished is not None:
        return render([*kept.values()], meta, meta["started"], finished)
    records = [*kept.values(), *live.values()]
    if not meta or not any(r["type"] == "line" for r in records):
        return ""
    records.append({"type": "note", "t0": end, "text": RECOVERED})
    return render(records, meta, meta["started"], end)
