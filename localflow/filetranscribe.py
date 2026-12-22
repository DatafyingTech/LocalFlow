"""Transcribe an audio or video file to a .txt beside it.

Runs in its own process, on the CPU, so live dictation keeps the GPU and is never interrupted.
PyAV decodes the file (it bundles the FFmpeg libraries, so no separate FFmpeg is needed). The
audio is streamed, so the length of a recording does not affect memory use.

The transcript is what the speech engine heard: no cleanup rules, no LLM, and nothing is added to
history.jsonl.
"""
from __future__ import annotations

import copy
import os
import sys
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import numpy as np

from . import config
from .chunking import split_on_pauses

RATE = 16000
MAX_PIECE_S = 30.0
MIN_PIECE_S = 20.0
# Parakeet invents words ("Mm-hmm.") for fragments well under a second, so the last piece is
# never cut shorter than this; it may run over MAX_PIECE_S by the same amount instead.
MIN_TAIL_S = 1.0
MIN_CLIP_S = 0.1
# How much shorter than its declared length a recording may turn out before the user is warned.
MISSING_S = 5.0
MISSING_SHARE = 0.01
MISSING_MAX_S = 30.0
# FFmpeg's names for the containers behind explorer_menu.EXTENSIONS. Playlist formats (hls, dash,
# concat) are left out on purpose: they open other files, including \\server\share paths.
CONTAINERS = "wav,mp3,mov,aac,flac,ogg,asf,aiff,matroska,avi,mpeg,mpegts"
DEFAULT_MODEL = config.DEFAULTS["asr"]["parakeet_model"]
FALLBACK_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "LocalFlow" / "transcripts"


class TranscribeError(RuntimeError):
    """A failure with a message meant for the user."""


# ---------------------------------------------------------------- decoding
def _open(path: Path):
    import av

    # Old MP3, WAV and AVI tags are often not UTF-8; that must not stop the audio from being read.
    options = {"format_whitelist": CONTAINERS, "protocol_whitelist": "file"}
    return av.open(str(path), options=options, metadata_errors="replace")


def declared_seconds(path: Path) -> float | None:
    """How long the file says its first audio track is, or None when it does not say."""
    import av

    try:
        with _open(path) as container:
            stream = container.streams.audio[0]
            tag = stream.metadata.get("DURATION")  # MKV and WebM: "00:58:40.021000000"
            if tag:  # otherwise FFmpeg gives the length of the whole file, picture included
                hours, minutes, rest = tag.split(":")
                seconds = int(hours) * 3600 + int(minutes) * 60 + float(rest)
            elif stream.duration:
                seconds = float(stream.duration * stream.time_base)
            elif container.duration:
                seconds = container.duration / av.time_base
            else:
                return None
            # An MP3 or AAC file without a length header gets a guess from its size and first
            # bitrate, which is far off for variable bitrates. A real length that no longer fits in
            # the file is not a guess: the file was cut short.
            if container.format.name in ("mp3", "aac"):
                bit_rate = stream.codec_context.bit_rate or 0
                if seconds * bit_rate / 8 <= path.stat().st_size * 1.01:
                    return None
            return seconds
    except Exception:  # noqa: BLE001 - only used for a warning; it must not cost the transcript
        return None


def decode(path: Path) -> Iterator[np.ndarray]:
    """Yield the first audio track as float32 mono 16 kHz blocks.

    Damaged packets are skipped, as media players do. If nothing at all could be decoded, the
    last decoder error is raised.
    """
    import av

    with _open(path) as container:
        if not container.streams.audio:
            raise TranscribeError("This file has no audio track.")
        stream = container.streams.audio[0]
        resampler = None
        source_format = None
        last_error = None
        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.FFmpegError as e:
                last_error = e
                continue
            for frame in frames:
                fmt = (frame.format.name, frame.layout.name, frame.sample_rate)
                if fmt != source_format:
                    if resampler is not None:
                        yield from _samples(resampler.resample(None))
                    resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
                    source_format = fmt
                frame.pts = None
                yield from _samples(resampler.resample(frame))
        if resampler is not None:
            yield from _samples(resampler.resample(None))
        elif last_error is not None:
            raise last_error


def _samples(frames: Iterable[Any]) -> Iterator[np.ndarray]:
    for frame in frames:
        yield frame.to_ndarray().reshape(-1).astype(np.float32, copy=False)


def pieces(blocks: Iterable[np.ndarray]) -> Iterator[np.ndarray]:
    """Regroup decoded blocks into pieces of about MAX_PIECE_S at most, cut at pauses.

    If `blocks` fails, what was already decoded is yielded before the error is raised.
    """
    limit = int((MAX_PIECE_S + MIN_TAIL_S) * RATE)
    pending: list[np.ndarray] = []
    size = 0
    error = None
    try:
        for block in blocks:
            pending.append(block)
            size += block.size
            if size > limit:
                *ready, rest = split_on_pauses(np.concatenate(pending), RATE, MAX_PIECE_S, MIN_PIECE_S)
                yield from ready
                pending, size = [rest], rest.size
    except Exception as e:  # noqa: BLE001 - raised again below
        error = e
    if size:
        yield np.concatenate(pending)
    if error is not None:
        raise error


# ---------------------------------------------------------------- transcription
def load_engine(cfg: dict[str, Any]):
    """The configured speech engine, on the CPU.

    Parakeet's int8 weights are the faster ones on a CPU, so they are used when they are already
    on disk. Otherwise the configured weights are used rather than downloading a second model.
    """
    from . import asr

    if asr.engine_name(cfg) == "parakeet" and cfg["asr"]["parakeet_model"] == DEFAULT_MODEL:
        int8 = copy.deepcopy(cfg)
        int8["asr"]["parakeet_quantization"] = "int8"
        if asr.model_is_cached(int8):
            cfg = int8
    engine = asr.create_engine(cfg, cpu_only=True)
    try:
        engine.load()
    except Exception as e:
        if "LocalEntryNotFound" in type(e).__name__:
            raise TranscribeError(
                "The speech model could not be downloaded. Check your internet connection and try again."
            ) from e
        raise
    return engine


def transcribe(path: Path, make_engine: Callable[[], Any], progress: Callable[[float], None]) -> tuple[str, str]:
    """Returns (text, warning). `progress` is called with the seconds of audio done so far.

    If decoding or the speech engine breaks off part-way, the text so far is returned with a warning.
    """
    import av

    engine = None
    paragraphs: list[str] = []
    done = 0
    warning = ""
    try:
        for piece in pieces(decode(path)):
            if piece.size >= MIN_CLIP_S * RATE and np.any(piece):
                if engine is None:
                    engine = make_engine()
                text = engine.transcribe(piece).strip()
                if text:
                    paragraphs.append(text)
            done += piece.size
            progress(done / RATE)
    except av.FFmpegError as e:
        if not paragraphs:
            raise TranscribeError(f"Could not read the audio in this file ({e.strerror}).") from e
        warning = f"The file is damaged after about {clock(done / RATE)}; the transcript stops there."
    except Exception as e:  # noqa: BLE001 - an hour of finished text is worth more than the traceback
        if not paragraphs:
            raise
        warning = f"Transcription failed after about {clock(done / RATE)} and stops there ({type(e).__name__}: {e})."
    if not paragraphs:
        raise TranscribeError("No speech was found, so no transcript was written.")
    if not warning:
        declared = declared_seconds(path)
        if declared and declared - done / RATE > min(max(MISSING_S, MISSING_SHARE * declared), MISSING_MAX_S):
            warning = (f"Only {clock(done / RATE)} of {clock(declared)} contained readable audio. If you "
                       "expected more, the file may be damaged or incomplete.")
    return "\n\n".join(paragraphs) + "\n", warning


# ---------------------------------------------------------------- output
def save(source: Path, text: str) -> Path:
    """Write <name>.txt next to `source`, or to FALLBACK_DIR when that folder is not writable."""
    try:
        return _write_new(source.parent, source.stem, text)
    except OSError:
        FALLBACK_DIR.mkdir(parents=True, exist_ok=True)
        return _write_new(FALLBACK_DIR, source.stem, text)


def _write_new(folder: Path, stem: str, text: str) -> Path:
    """Create "<stem>.txt", or "<stem> (2).txt" and so on. Never overwrites."""
    number = 1
    while True:
        out = folder / (f"{stem}.txt" if number == 1 else f"{stem} ({number}).txt")
        try:
            f = open(out, "x", encoding="utf-8")
        except FileExistsError:
            number += 1
            continue
        try:
            with f:
                f.write(text)
        except OSError:
            out.unlink(missing_ok=True)
            raise
        return out


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


MB_ICONERROR, MB_ICONWARNING, MB_ICONINFORMATION, MB_SETFOREGROUND = 0x10, 0x30, 0x40, 0x10000


def _message_box(text: str, icon: int) -> None:
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, text, "LocalFlow", icon | MB_SETFOREGROUND)


def run(file: str, config_path: str | None = None, dialog: bool = False) -> int:
    """Transcribe `file`, printing progress. `dialog` also reports the outcome in a message box."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # file names the console code page cannot show
    try:
        source = Path(file).resolve()
        if not source.is_file():
            raise TranscribeError(f"File not found: {source}")
        print(f"Transcribing {source.name}\nEverything stays on this PC. Keep this window open.\n", flush=True)
        cfg = config.load(config_path)
        # Explorer starts us in the file's folder, where faster-whisper would load a folder named
        # like its model ("turbo") instead of the real one.
        os.chdir(config.PROJECT_DIR)
        text, warning = transcribe(
            source,
            lambda: load_engine(cfg),
            lambda s: print(f"  {clock(s)} of audio done", flush=True),
        )
        out = save(source, text)
    except KeyboardInterrupt:
        print("\nCancelled. No transcript was written.", file=sys.stderr)
        return 130
    except Exception as e:  # noqa: BLE001 - the window closes on exit, so every failure must be shown
        message = str(e) if isinstance(e, TranscribeError) else f"{type(e).__name__}: {e}"
        print(f"\n{message}", file=sys.stderr, flush=True)
        if dialog:
            _message_box(message, MB_ICONERROR)
        return 1
    message = f"Saved: {out}"
    if out.parent != source.parent:
        message += "\n\nThe recording's own folder could not be written to."
    if warning:
        message += f"\n\n{warning}"
    print(f"\n{message}", flush=True)
    if dialog:
        _message_box(message, MB_ICONWARNING if warning else MB_ICONINFORMATION)
    return 0
