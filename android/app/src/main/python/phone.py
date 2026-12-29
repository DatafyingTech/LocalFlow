"""The phone as its own LocalFlow: from a recording to the text, with the PC's own files.

`localflow/` beside this file is copied from the PC's program when the app is built (see build.gradle.kts):
the text rules, writing while somebody still speaks, and the check whether there was a voice at all.
The speech model itself and the microphone are Kotlin (PhoneEngine.kt), handed in by `setup` and `Listener`.
"""
import json
import re
import threading
import time

import numpy as np

from localflow import cleanup, voice
from localflow.ahead import Ahead, Timed
from localflow.answers import MIN_HALF_S, MIN_S, SILENT_PEAK, Unsure, in_two, tidy, together, too_much

RATE = 16000
BLOCK = RATE // 50
MAX_WINDOW_S = 20.0
UNHEARD_S = 0.4  # as on the PC: more speech than usual without a word is worth telling
LOUD = 10 ** (-3 / 20)
QUIET = 0.0005  # audio.min_rms on the PC: nobody spoke

_model = None
_cfg = {}
_one = threading.Lock()  # one piece at a time
_cost = [0.2]  # seconds of work for a second of speech; measured as we go


def setup(model, cfg_json):
    """`model.transcribe(bytes)` and `model.voice(bytes)` take float32 samples."""
    global _model, _cfg
    _model, _cfg = model, json.loads(cfg_json)
    voice._detector = _voice


def _voice(audio):
    """How sure the detector is of a voice in each frame."""
    return np.frombuffer(bytes(_model.voice(audio.astype(np.float32).tobytes())), np.float32)


def louder(audio):
    """The same as audio.normalize on the PC."""
    peak = max(float(audio.max()), -float(audio.min())) if audio.size else 0.0
    return audio if peak < 1e-4 else (audio * (LOUD / peak)).astype(np.float32, copy=False)


def _listen(audio):
    seconds = audio.size / RATE
    if seconds < MIN_S or max(float(audio.max()), -float(audio.min())) < SILENT_PEAK:
        return Timed("")
    with _one:
        t = time.monotonic()
        heard = _model.transcribe(audio.tobytes())
        if seconds > 2:
            _cost[0] += 0.3 * ((time.monotonic() - t) / seconds - _cost[0])
    text = Timed(tidy(str(heard.getText())))
    starts = heard.getStarts()
    text.times = list(starts) if starts is not None and len(starts) == len(text.split()) else None
    if too_much(text, seconds):
        raise Unsure(f"{len(text.split())} words in {seconds:.1f} s")
    return text


def _rms(audio):
    return float(np.sqrt(np.dot(audio, audio) / audio.size)) if audio.size else 0.0


def transcribe(audio, tries=3):
    """(text, seconds that had to be left out). An answer that cannot be right is not believed: then the model
    hears the piece again in two halves, and those in halves too, so that as little as possible is lost."""
    if _rms(audio) < QUIET:
        return Timed(""), 0.0
    try:
        return _listen(louder(audio)), 0.0
    except Unsure:
        pass
    if not tries or audio.size < 2 * MIN_HALF_S * RATE:
        return Timed(""), audio.size / RATE
    at = in_two(audio)
    (first, lost), (second, lost_too) = transcribe(audio[:at], tries - 1), transcribe(audio[at:], tries - 1)
    return together([first, second], at / RATE), lost + lost_too


def _samples(pcm):
    return np.frombuffer(bytes(pcm), "<i2").astype(np.float32) / 32768


class Listener:
    """One recording. `source.since(n)` gives its 16-bit samples from the nth on, as bytes."""

    def __init__(self, source):
        self._source = source
        self._lost = 0.0
        self._ahead = Ahead(self._blocks, self._decode, stop=threading.Event, free=lambda: not _one.locked(),
                            max_s=MAX_WINDOW_S, min_s=1.5, rest=1.0, stoppable=False,
                            cost_s=lambda seconds: _cost[0] * seconds).start()

    def _blocks(self, first):
        new = _samples(self._source.since(first * BLOCK))
        return [new[i: i + BLOCK] for i in range(0, new.size - BLOCK + 1, BLOCK)]

    def _decode(self, audio, stop=None):
        text, lost = transcribe(audio)
        self._lost += lost
        return text

    def cancel(self):
        self._ahead.cancel()

    def finish(self, app, line_breaks):
        """The recording is complete. The answer has the names of docs/API.md."""
        t = time.monotonic()
        audio = _samples(self._source.since(0))
        if _rms(audio) < QUIET:
            self._ahead.cancel()
            raw = ""
        else:
            raw = str(self._ahead.finish(audio))
        asr = time.monotonic() - t
        out = {"raw": raw, "text": "", "press_enter": False, "empty": True, "why": "",
               "audio_s": audio.size / RATE, "runs": self._ahead.runs, "lost_s": self._lost}
        prepared = louder(audio)
        if not re.search(r"\w", raw):
            out["why"] = "not understood" if _rms(audio) >= QUIET and voice.unheard(prepared, []) > UNHEARD_S else "silence"
        elif len(raw.split()) <= voice.FEW_WORDS and voice.made_up(raw, prepared):
            out["why"] = "no voice"
        else:
            try:
                done = cleanup.clean(raw, _cfg, app=app or "", line_breaks=line_breaks, phone=True)
                out.update(text=done.text, press_enter=done.press_enter)
            except Exception:  # noqa: BLE001 - what was said is worth more than how it looks
                out["text"] = raw
            out["empty"] = not out["text"]
        out["asr_ms"], out["total_ms"] = asr * 1000, (time.monotonic() - t) * 1000
        return json.dumps(out)
