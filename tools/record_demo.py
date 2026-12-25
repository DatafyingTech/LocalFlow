r"""Make the demo clip, docs/images/demo.mp4 and demo.gif, without recording a screen.

    python -m tools.record_demo --listen     # ask the real models, keep what they say in tools/demo_said.json
    python -m tools.record_demo --listen file   # only the recording that is transcribed from Explorer
    python -m tools.record_demo              # draw the clip from that file
    python -m tools.record_demo --still 12.5 # one frame, at that second, to look at

The dot, its buttons and hints and the bubble of the tour are drawn by the app's own code (`dotart`, `tourart`),
the caption window is the real one, read with PrintWindow while it is outside of the screen, and the texts and
the waiting times are what the real speech engine, the rules and the notes model answered in the `--listen`
run. The desk around them, the pointer and the pages are drawn here. The voices are those of Windows, unless
there are recordings (tools/record_my_voice.py). All people and calls are made up.

Nothing is typed or clicked, and nothing of the desktop can get into the clip.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from localflow import dotart, tourart  # noqa: E402

OUT, SAID = ROOT / "docs" / "images", ROOT / "tools" / "demo_said.json"
VOICE = Path(os.environ.get("LOCALFLOW_VOICE") or OUT / "_voice")
W, H, FPS = 1280, 720, 30
INK, SOFT, BLUE, GREEN, RED = "#eef2f7", "#9fb0c6", "#6cb4ff", "#4ade80", "#ff6b63"
PAPER, PAPER_INK, PAPER_SOFT = "#fbfcfe", "#1b2433", "#6b7789"

DICTATIONS = [
    ("scene1", "um hey Sarah comma can you send me that report by Friday question mark"),
    ("scene3", "for the store I need potatoes, cream cheese, lasagna and spaghetti noodles"),
]
CALL = [
    ("caller", "Hi, this is Dana Whitfield. My printer says offline again."),
    ("me", "I see it. It still points at the old print server, so I am removing it and adding it from the new one."),
    ("caller", "Oh, it just printed my page. It works now."),
    ("me", "Great. If it ever says offline again, restart the printer first and then call me."),
]
MEETING = [
    ("Female", "Okay, let us start. The new booking page goes live on Monday. Are the photos ready?"),
    ("Male", "Almost. Two are still missing, the garden and the breakfast room. I will take them tomorrow morning."),
    ("Female", "Good. Please send everything to Marco by noon, so that he can check the page on his phone."),
    ("Male", "One more thing. Three guests asked for a later checkout. Can we offer that on Sundays?"),
    ("Female", "Yes, let us try it for a month and look at the numbers in February. Thank you everyone, that is all for today."),
]


# ---------------------------------------------------------------- what the models say
def _speak(path: Path, text: str, voice: str) -> None:
    script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.SelectVoiceByHints('{voice}'); $f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, "
              "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono); "
              f"$s.SetOutputToWaveFile('{path}', $f); $s.Speak('{text}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


def listen_file() -> None:
    """A made-up meeting as a real video file, through what the entry in Explorer's menu runs."""
    import tempfile
    import wave

    from localflow import config, filetranscribe

    cfg = config._deep_merge(config.DEFAULTS, {})
    with tempfile.TemporaryDirectory() as folder:
        sound = b""
        for n, (voice, text) in enumerate(MEETING):
            part = Path(folder, f"{n}.wav")
            _speak(part, text, voice)
            with wave.open(str(part)) as w:
                sound += w.readframes(w.getnframes()) + bytes(2 * 8000)
        with wave.open(str(Path(folder, "all.wav")), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(sound)
        video = Path(folder, "Team meeting.mp4")
        subprocess.run([ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "color=c=navy:s=640x360:r=25", "-i", str(Path(folder, "all.wav")),
                        "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
        times = []
        for _ in range(3):
            progress: list[str] = []
            t = time.perf_counter()
            text, warning = filetranscribe.transcribe(video, lambda: filetranscribe.load_engine(cfg),
                                                      lambda s: progress.append(filetranscribe.clock(s)))
            times.append(time.perf_counter() - t)
        assert not warning, warning
    said = json.loads(SAID.read_text(encoding="utf-8"))
    said["file"] = {"name": video.name, "text": text.strip(), "progress": progress, "seconds": round(len(sound) / 32000, 1),
                    "took": round(sorted(times)[1], 1)}
    SAID.write_text(json.dumps(said, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(said["file"], indent=1), times)


def listen() -> None:
    import tempfile

    from localflow import callnotes, callsecrets, cleanup, config, notes_draft, notesmodel
    from localflow.asr import create_engine
    from localflow.audio import normalize
    from tests.smoke_asr import read_wav

    cfg = config._deep_merge(config.DEFAULTS, {})
    engine = create_engine(cfg)
    engine.load()
    engine.warmup()
    said: dict[str, Any] = {"engine": engine.name, "dictations": [], "call": []}
    with tempfile.TemporaryDirectory() as folder:
        def hear(name: str, text: str, voice: str) -> tuple[str, float, float]:
            wav = VOICE / f"{name}.wav"
            if not wav.exists():
                wav = Path(folder, f"{name}.wav")
                _speak(wav, text, voice)
            audio = normalize(read_wav(wav))
            times, raw = [], ""
            for _ in range(5):
                t = time.perf_counter()
                raw = str(engine.transcribe(audio))
                times.append(time.perf_counter() - t)
            return raw, len(audio) / 16000, sorted(times)[2]

        for name, text in DICTATIONS:
            raw, seconds, took = hear(name, text, "Female")
            t = time.perf_counter()
            clean, _ = cleanup.finish(cleanup.clean(raw, cfg["cleanup"], arrange=False).text, cfg["cleanup"])
            took += time.perf_counter() - t
            said["dictations"].append({"said": text, "typed": clean, "seconds": round(seconds, 2), "ms": round(took * 1000)})
        for n, (kind, text) in enumerate(CALL):
            raw, seconds, _ = hear(f"call{n}", text, "Female" if kind == "caller" else "Male")
            said["call"].append({"kind": kind, "text": raw, "seconds": round(seconds, 2)})
    engine.unload()
    model = notesmodel.NotesModel(cfg)
    lines = [("Caller" if c["kind"] == "caller" else "Me", c["text"]) for c in said["call"]]
    hidden, secrets = callsecrets.hide(lines)
    with model._asking(lambda: False) as ask:
        draft = callnotes.checked(notes_draft.draft(hidden, "Me", ask), secrets)
    greet = callnotes.greeting(hidden, "Me", draft.greet, "")
    said["notes"], said["email"], said["greet"] = draft.notes, draft.email, greet
    SAID.write_text(json.dumps(said, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(SAID.read_text(encoding="utf-8"))
    listen_file()


# ---------------------------------------------------------------- drawing
@lru_cache(maxsize=64)
def font(size: int, bold: bool = False) -> Any:
    return ImageFont.truetype("seguisb.ttf" if bold else "segoeui.ttf", size)


def soft(p: float) -> float:
    return dotart.ease(min(1.0, max(0.0, p)))


def faded(picture: Image.Image, much: float) -> Image.Image:
    if much >= 1:
        return picture
    picture = picture.copy()
    picture.putalpha(picture.getchannel("A").point(lambda v: round(v * max(0.0, much))))
    return picture


@lru_cache(maxsize=1)
def desk() -> Image.Image:
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    glow = np.exp(-(((x - 900) / 620) ** 2 + ((y - 660) / 420) ** 2))[..., None]
    low, high = np.array([13, 18, 28], np.float32), np.array([34, 52, 84], np.float32)
    grain = np.random.default_rng(1).uniform(-0.6, 0.6, (H, W, 1)).astype(np.float32)  # no bands in the clip
    return Image.fromarray(np.clip(low + (high - low) * glow + grain, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


@lru_cache(maxsize=8)
def card(w: int, h: int, colour: str = PAPER, corner: int = 14) -> Image.Image:
    """A sheet with its shadow, 40 pixels bigger on every side."""
    big = Image.new("RGBA", (w + 80, h + 80))
    shade = Image.new("L", big.size)
    ImageDraw.Draw(shade).rounded_rectangle((40, 50, w + 40, h + 50), corner, 150)
    big.putalpha(shade.filter(ImageFilter.GaussianBlur(16)))
    mask = Image.new("L", (w * 2, h * 2))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 2 * w - 1, 2 * h - 1), corner * 2, 255)
    face = Image.new("RGBA", (w, h), colour)
    face.putalpha(mask.resize((w, h), Image.LANCZOS))
    big.alpha_composite(face, (40, 40))
    return big


def wrap(text: str, f: Any, width: int) -> list[str]:
    lines = []
    for part in text.split("\n"):
        line = ""
        for word in part.split(" "):
            if line and f.getlength(f"{line} {word}") > width:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        lines.append(line)
    return lines


class Frame:
    def __init__(self) -> None:
        self.image = desk().copy()

    def put(self, picture: Image.Image, x: float, y: float, much: float = 1.0) -> None:
        if much > 0:
            picture = faded(picture, much)
            x, y = round(x), round(y)
            left, top = max(0, -x), max(0, -y)
            if left or top:
                picture = picture.crop((left, top, picture.width, picture.height))
            if x + left < W and y + top < H:
                self.image.alpha_composite(picture, (x + left, y + top))

    def text(self, x: float, y: float, words: str, size: int, colour: str = INK, *, bold: bool = False, much: float = 1.0,
             anchor: str = "ls") -> None:
        if much <= 0 or not words:
            return
        layer = Image.new("RGBA", (W, H))
        ImageDraw.Draw(layer).text((x, y), words, font=font(size, bold), fill=colour, anchor=anchor)
        self.put(layer, 0, 0, much)

    def heading(self, words: str, below: str, p: float) -> None:
        self.text(80, 92 + 10 * (1 - soft(p)), words, 40, bold=True, much=soft(p))
        self.text(80, 130 + 10 * (1 - soft(p - 0.15)), below, 21, SOFT, much=soft(p - 0.15))

    def dot(self, at: tuple[int, int], state: str, t: float, **more: Any) -> None:
        picture = dotart.draw(state, t, scale=2.0, **more)
        self.put(picture, at[0] - picture.width // 2, at[1] - picture.height // 2)

    def pointer(self, x: float, y: float, much: float) -> None:
        big = Image.new("RGBA", (120, 160))
        shape = [(4, 4), (4, 118), (32, 92), (50, 134), (68, 126), (50, 85), (90, 85)]
        ImageDraw.Draw(big).polygon(shape, fill="#ffffff", outline="#10151f", width=6)
        self.put(big.resize((30, 40), Image.LANCZOS), x, y, much)

    def keys(self, x: int, y: int, down: bool, much: float) -> None:
        for name, wide in (("Ctrl", 92), ("Win", 86)):
            layer = Image.new("RGBA", (wide + 8, 66))
            d = ImageDraw.Draw(layer)
            d.rounded_rectangle((2, 8, wide, 60), 11, "#0b1019")
            top = 6 if down else 0
            d.rounded_rectangle((2, 2 + top, wide, 52 + top), 11, "#2f6fe0" if down else "#33415a", "#7fb0ff" if down else "#5b6c88", 2)
            d.text((wide / 2 + 1, 27 + top), name, font=font(21, True), fill=INK, anchor="mm")
            self.put(layer, x, y, much)
            x += wide + 34 if name == "Ctrl" else 0
            if name == "Ctrl":
                self.text(x - 17, y + 35, "+", 24, SOFT, much=much, anchor="mm")


# ---------------------------------------------------------------- the caption window
def caption_pictures(call: list[dict]) -> dict[str, Image.Image]:
    """The real window with every beginning of the call, by how many words of which line it shows."""
    from localflow import captions, config
    from tools.render_ui_shots import capture_window

    captions._on_a_screen = lambda x, y: True  # it is, on purpose, on none
    cfg = dict(config.DEFAULTS["call"], caption_x=-4000, caption_y=200, caption_w=940, caption_h=250, caption_font_size=18,
               hide_from_screen_share=False)
    win = captions.CaptionWindow(cfg, on_stop=lambda: None, on_open=lambda: None, on_copy=lambda: None, on_moved=lambda *a: None)
    win.begin()
    pictures = {}

    def shoot(name: str) -> None:
        time.sleep(0.35)
        pictures[name] = capture_window(win._hwnd).convert("RGB").convert("RGBA")

    time.sleep(1.5)
    win.status("", 0, {})
    shoot("empty")
    clock = 0.0
    for n, line in enumerate(call):
        words = line["text"].split()
        for k in sorted({*range(2, len(words), 2), len(words)}):
            win.status("", clock + line["seconds"] * k / len(words), {line["kind"]: True})
            win.show(str(n), line["kind"], float(n), " ".join(words[:k]), k < len(words))
            shoot(f"{n}:{k}")
        clock += line["seconds"]
    win.finishing()
    win.saved(True, "Transcript saved")
    shoot("saved")
    win._post(win._root.quit)
    return pictures


# ---------------------------------------------------------------- the scenes: draw(frame, seconds since it began)
Scene = tuple[float, Callable[[Frame, float], None]]
DOT = (1170, 640)


def title(f: Frame, t: float) -> None:
    f.dot((W // 2, 250), "idle", t, before="loading", ran=1.0)
    f.text(W / 2, 375, "LocalFlow", 72, bold=True, much=soft(t / 0.6), anchor="ms")
    f.text(W / 2, 432, "You talk. It types, in any program.", 29, SOFT, much=soft((t - 0.4) / 0.6), anchor="ms")
    f.text(W / 2, 474, "Everything stays on your computer.", 29, SOFT, much=soft((t - 0.8) / 0.6), anchor="ms")


def dictation(d: dict, heading: str, below: str, engine: str) -> Scene:
    press, talk = 1.0, d["seconds"] * 0.85
    release = press + 0.2 + talk
    typed = release + d["ms"] / 1000
    words = d["said"].split()

    def draw(f: Frame, t: float) -> None:
        f.heading(heading, below, t / 0.5)
        f.put(card(820, 330), 80 - 40, 200 - 40, soft(t / 0.5))
        f.text(110, 238, "New message", 17, PAPER_SOFT, much=soft(t / 0.5))
        down = press <= t < release
        f.keys(80, 590, down, soft(t / 0.5))
        if down:
            f.dot(DOT, "listening", t - press, before="idle", ran=9.0, level=0.35 + 0.35 * abs(np.sin(7.3 * t) * np.sin(2.9 * t)))
        elif release <= t < typed:
            f.dot(DOT, "processing", t - release, before="listening", ran=talk)
        elif t >= typed:
            f.dot(DOT, "done" if t < typed + 1.3 else "idle", t - typed if t < typed + 1.3 else t - typed - 1.3,
                  before="processing" if t < typed + 1.3 else "done", ran=1.0)
        else:
            f.dot(DOT, "idle", 9.0)
        heard = words[: int(len(words) * min(1.0, max(0.0, (t - press - 0.2) / talk)) + 0.001)]
        if heard:
            for i, line in enumerate(wrap("“" + " ".join(heard) + ("”" if len(heard) == len(words) else ""), font(21), 590)):
                f.text(330, 613 + 30 * i, line, 21, SOFT)
        lines = wrap(d["typed"], font(27), 760) if t >= typed else []
        for i, line in enumerate(lines):
            f.text(110, 290 + 40 * i, line, 27, PAPER_INK)
        if int(t * 1.9) % 2 == 0:
            x = 112 + (font(27).getlength(lines[-1]) if lines else 0)
            y = 290 + 40 * max(0, len(lines) - 1)
            ImageDraw.Draw(f.image).rectangle((x, y - 25, x + 2, y + 7), fill="#2f6fe0")
        if t >= typed + 0.2:
            f.text(930, 340, f"{d['ms'] / 1000:.2f} s", 54, GREEN, bold=True, much=soft((t - typed - 0.2) / 0.4))
            f.text(932, 372, "after letting go", 20, SOFT, much=soft((t - typed - 0.2) / 0.4))
            f.text(932, 398, "(with an NVIDIA card)", 17, SOFT, much=soft((t - typed - 0.2) / 0.4))

    return typed + 3.0, draw


def buttons(f: Frame, items: tuple[str, ...], t: float, opens: float, over: float, press: float, closes: float, at: int, state: str = "idle",
            **more: Any) -> None:
    """The dot with a pointer that comes, rests on a button, clicks it and goes."""
    expand = soft((t - opens) / 0.22) - soft((t - closes) / 0.2)
    glow = [0.0] * len(items)
    glow[at] = min(1.0, max(0.0, (t - over) / 0.1)) if t < closes else 0.0
    f.dot(DOT, state, 9.0 if state == "idle" else t, expand=expand, items=items, glow=glow, side="left",
          pressed=at if press <= t < press + 0.15 else None, **more)
    there = DOT[0] - 2 * dotart.CELL * (at + 1), DOT[1]
    if over + 0.5 <= t < closes:
        h = dotart.hint(items[at], 2.0)
        f.put(h, min(there[0] - h.width / 2, W - h.width - 10), there[1] - 36 - h.height, min(1.0, (t - over - 0.5) / 0.12))
    start = DOT[0] - 190, DOT[1] - 190
    a, b = soft((t - opens + 0.7) / 0.7), soft((t - opens - 0.25) / max(0.2, over - opens - 0.2))
    x = start[0] + (DOT[0] - start[0]) * a + (there[0] - DOT[0]) * b
    y = start[1] + (DOT[1] - start[1]) * a
    away = soft((t - closes + 0.1) / 0.8)
    f.pointer(x - 4 - 120 * away, y + 2 - 150 * away, min(1.0, max(0.0, (t - opens + 0.7) / 0.2), max(0.0, (closes + 0.9 - t) / 0.3)))


def call(said: dict, pictures: dict[str, Image.Image]) -> Scene:
    opens, over, press = 1.0, 1.5, 2.6
    begin, steps, t0 = press + 0.35, [], press + 1.0
    for n, line in enumerate(said["call"]):
        count, long = len(line["text"].split()), line["seconds"] * 0.72
        for name in (k for k in pictures if k.startswith(f"{n}:")):
            steps.append((t0 + long * int(name.split(":")[1]) / count, name))
        t0 += long + 0.25
    end = t0 + 0.9

    def draw(f: Frame, t: float) -> None:
        f.heading("Captions for your calls", "Both sides, live, in any calling app. Tell everyone on the call first.", t / 0.5)
        if t >= begin:
            name = next((name for at, name in reversed(steps) if at <= t), "empty")
            picture = pictures[name]
            f.put(picture, (W - picture.width) // 2, 250 + 24 * (1 - soft((t - begin) / 0.3)), soft((t - begin) / 0.3))
        lit = min(1.0, max(0.0, (t - press - 0.2) / 0.25))
        buttons(f, ("headphones",), t, opens, over, press, press + 0.5, 0, call=lit)

    return end, draw


def notes(said: dict, saved: Image.Image) -> Scene:
    opens, over, press = 0.9, 1.5, 2.6
    shown = press + 0.6

    def draw(f: Frame, t: float) -> None:
        f.heading("After the call: a draft for your ticket", "The transcript is saved. As a trial, an AI model on your computer can draft notes. You check them.", t / 0.5)
        p = soft((t - shown) / 0.35)
        f.put(saved, (W - saved.width) // 2, 250, 1 - p)
        if p > 0:
            f.put(card(1030, 440), 80 - 40, 160 - 40 + 20 * (1 - p), p)
            y = 207
            f.text(112, y, "Work notes", 21, "#2f6fe0", bold=True, much=p)
            y += 36
            for n, note in enumerate(said["notes"]):
                q = soft((t - shown - 0.3 - 0.35 * n) / 0.3)
                for i, line in enumerate(wrap("- " + note, font(20), 960)):
                    f.text(112 + (14 if i else 0), y, line, 20, PAPER_INK, much=q)
                    y += 29
            later = shown + 0.9 + 0.35 * len(said["notes"])
            q = soft((t - later) / 0.4)
            y += 22
            f.text(112, y, "E-mail to the caller", 21, "#2f6fe0", bold=True, much=q)
            y += 36
            for line in [f"Hi {said['greet']}," if said["greet"] else "Hello,", *wrap(said["email"], font(20), 960)]:
                f.text(112, y, line, 20, PAPER_INK, much=q)
                y += 29
        buttons(f, ("headphones", "transcript", "notes_new"), t, opens, over, press, press + 0.5, 2)

    return shown + 1.5 + 0.35 * len(said["notes"]) + 4.5, draw


def recording(said: dict) -> Scene:
    """A right-click on a video in Explorer, the window that opens, and the text beside the video."""
    name, text = said["name"], said["name"].rsplit(".", 1)[0] + ".txt"
    rows = [("Garden.jpg", "Picture"), (name, "Video"), ("Plan.docx", "Document")]
    menu = ["Open", "Open with", None, "Transcribe with LocalFlow", None, "Copy", "Delete", "Properties"]
    left, top, row = 80, 180, 44
    at = left + 190, top + 88 + row + 22  # on the name of the video
    corner = at[0] + 6, at[1] + 6
    heights = [13 if m is None else 36 for m in menu]
    entry = corner[1] + 8 + sum(heights[:3]) + 18
    clicked, over, press = 1.5, 2.5, 3.5
    begin = press + 0.35
    ticks = [begin + 1.1 + 0.8 * n for n in range(len(said["progress"]))]
    saved = ticks[-1] + 0.6
    opened = saved + 1.1

    def icon(d: ImageDraw.ImageDraw, x: float, y: float, kind: str) -> None:
        colour = {"Video": "#7c5cff", "Picture": "#22a06b", "Document": "#2f6fe0"}.get(kind, "#8a97a8")
        d.rounded_rectangle((x, y, x + 22, y + 26), 4, fill=colour)
        if kind == "Video":
            d.polygon([(x + 8, y + 7), (x + 8, y + 19), (x + 17, y + 13)], fill="#ffffff")
        else:
            for k in range(3):
                d.line((x + 5, y + 8 + 5 * k, x + 17, y + 8 + 5 * k), fill="#ffffff", width=2)

    def files(f: Frame, t: float) -> None:
        p = soft(t / 0.5)
        f.put(card(560, 330), left - 40, top - 40, p)
        layer = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(layer)
        d.text((left + 24, top + 36), "Recordings", font=font(20, True), fill=PAPER_INK, anchor="ls")
        d.text((left + 62, top + 72), "Name", font=font(15), fill=PAPER_SOFT, anchor="ls")
        d.text((left + 420, top + 72), "Type", font=font(15), fill=PAPER_SOFT, anchor="ls")
        d.line((left + 20, top + 82, left + 540, top + 82), fill="#dde3ec")
        there = rows + ([(text, "Text")] if t >= saved else [])
        for n, (words, kind) in enumerate(there):
            y = top + 88 + row * n
            if (n == 1 and clicked - 0.05 <= t < saved) or n == 3:
                d.rounded_rectangle((left + 14, y + 2, left + 546, y + row - 2), 6, fill="#d9f5e3" if n == 3 else "#dbe8ff")
            icon(d, left + 26, y + 9, kind)
            d.text((left + 62, y + row / 2), words, font=font(19, n == 3), fill=PAPER_INK, anchor="lm")
            d.text((left + 420, y + row / 2), kind, font=font(17), fill=PAPER_SOFT, anchor="lm")
        f.put(layer, 0, 0, p)

    def context_menu(f: Frame, t: float) -> None:
        p = min(1.0, max(0.0, (t - clicked) / 0.12)) * min(1.0, max(0.0, (press + 0.25 - t) / 0.12))
        if p <= 0:
            return
        wide = 320
        f.put(card(wide, sum(heights) + 16, "#ffffff", 9), corner[0] - 40, corner[1] - 40, p)
        layer = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(layer)
        y = corner[1] + 8
        for words, high in zip(menu, heights):
            if words is None:
                d.line((corner[0] + 12, y + 6, corner[0] + wide - 12, y + 6), fill="#dde3ec")
            else:
                ours = words == menu[3]
                if ours and t >= over - 0.1:
                    d.rounded_rectangle((corner[0] + 6, y + 1, corner[0] + wide - 6, y + high - 1), 6, fill="#2f6fe0")
                d.text((corner[0] + 24, y + high / 2), words, font=font(18, ours), anchor="lm",
                       fill="#ffffff" if ours and t >= over - 0.1 else PAPER_INK)
            y += high
        f.put(layer, 0, 0, p)

    def console(f: Frame, t: float) -> None:
        p = soft((t - begin) / 0.25) * (1 - soft((t - opened) / 0.3))
        if p <= 0:
            return
        x, y = 680, 215
        f.put(card(520, 260, "#10151f", 9), x - 40, y - 40, p)
        f.text(x + 22, y + 32, "LocalFlow", 15, SOFT, much=p)
        lines = [f"Transcribing {name}", "Everything stays on this PC. Keep this window open.", ""]
        lines += [f"  {clock} of audio done" for at_, clock in zip(ticks, said["progress"]) if t >= at_]
        for n, line in enumerate(lines):
            f.text(x + 22, y + 74 + 28 * n, line, 18, INK, much=p)
        if t >= saved:
            f.text(x + 22, y + 74 + 28 * 6, f"Saved: {text}", 18, GREEN, much=p)

    def page(f: Frame, t: float) -> None:
        p = soft((t - opened) / 0.35)
        if p <= 0:
            return
        x, y = 680, 180
        f.put(card(520, 440), x - 40, y - 40 + 16 * (1 - p), p)
        f.text(x + 26, y + 36, text, 17, PAPER_SOFT, much=p)
        for n, line in enumerate(wrap(said["text"], font(20), 468)):
            f.text(x + 26, y + 76 + 29 * n, line, 20, PAPER_INK, much=p)
        q = soft((t - opened - 0.5) / 0.4)
        f.text(left, 580, f"{said['took']:.0f} seconds", 44, GREEN, bold=True, much=q)
        f.text(left, 612, f"for a {said['seconds']:.0f}-second video, on the processor of a desktop PC", 19, SOFT, much=q)

    def draw(f: Frame, t: float) -> None:
        f.heading("Right-click a recording, get the text", "Audio or video. Nothing is uploaded. Switch it on once in the menu of the dot.", t / 0.5)
        files(f, t)
        console(f, t)
        page(f, t)
        context_menu(f, t)
        a, b = soft((t - 0.5) / 0.8), soft((t - clicked - 0.3) / 0.6)
        x = 620 + (at[0] - 620) * a + (corner[0] + 284 - at[0]) * b
        y = 620 + (at[1] - 620) * a + (entry - at[1]) * b
        away = soft((t - press - 0.3) / 0.7)
        f.pointer(x + 40 * away, y + 160 * away, min(1.0, max(0.0, (t - 0.4) / 0.2), max(0.0, (press + 1.0 - t) / 0.3)))
        f.text(left, 640, "In Windows 11, choose “Show more options” first.", 19, SOFT, much=soft((t - clicked) / 0.3) * (1 - soft((t - opened) / 0.3)))

    return opened + 4.2, draw


MORE = [
    ("Correct yourself", "“At 9. Sorry, at 10” becomes “At 10”."),
    ("Whisper", "Quiet speech is turned up before it is read."),
    ("Talk hands-free", "Click the dot and talk as long as you like."),
    ("Type in games", "Works in full-screen programs, too."),
    ("Teach it your words", "Names it should know, and phrases that expand."),
    ("Paste it again", "Shift+Alt+Z brings back your last text."),
]


def more(f: Frame, t: float) -> None:
    f.heading("And there is more", "All of it on your own computer.", t / 0.5)
    for n, (words, below) in enumerate(MORE):
        p = soft((t - 0.3 - 0.22 * n) / 0.35)
        x, y = 80 + 570 * (n % 2), 180 + 140 * (n // 2) + 14 * (1 - p)
        f.put(card(550, 116, "#1c2940"), x - 40, y - 40, p)
        f.text(x + 28, y + 50, words, 26, INK, bold=True, much=p)
        f.text(x + 28, y + 84, below, 19, SOFT, much=p)


def tour(f: Frame, t: float) -> None:
    f.heading("New here? A short tour shows you around", "And one click pauses everything when a game needs the computer.", t / 0.5)
    page = tourart.Page("Talk instead of typing", "Hold [Ctrl+Win], talk, and let go. Try it and say:", say="Hello, this is my first dictation.",
                        count="2 of 7", buttons=(("skip", "Skip the tour"), ("back", "Back"), ("next", "Next")))
    layout = tourart.lay_out(page, 1.5)
    r = 30
    target = (DOT[0] - r, DOT[1] - r, DOT[0] + r, DOT[1] + r)
    spot = tourart.place(layout.width, layout.height, target, target, (0, 150, W, H), 1.5)
    picture, p = tourart.draw(layout, spot), soft((t - 0.5) / 0.3)
    x, y = tourart.corner(layout, spot)
    f.put(picture, x, y + 14 * (1 - p), p)
    f.dot(DOT, "idle", 9.0)


def phone(f: Frame, t: float) -> None:
    f.heading("On Android too", "The phone uses your own computer over your private connection. No cloud in between.", t / 0.5)
    p = soft((t - 0.2) / 0.5)
    x, y = 500, 172 + 16 * (1 - p)
    f.put(card(280, 500, "#0b1019", 38), x - 40, y - 40, p)
    f.put(card(260, 480, PAPER, 30).crop((40, 40, 300, 520)), x + 10, y + 10, p)
    for i, (words, colour) in enumerate((("Running ten minutes late,", PAPER_INK), ("please start without me.", PAPER_INK))):
        f.text(x + 32, y + 84 + 28 * i, words, 18, colour, much=soft((t - 1.9) / 0.15))
    pill = Image.open(OUT / "android-dot.png").convert("RGBA").crop((90, 341, 420, 404))  # drawn by the app itself
    if t < 1.9:
        f.put(pill.resize((240, 46), Image.LANCZOS), x + 20, y + 402, p)
    else:
        f.dot((round(x + 226), round(y + 425)), "done", t - 1.9, before="processing", ran=1.0)
    for i, words in enumerate(("Hold the dot and talk.", "Let go, and the text is there.")):
        f.text(840, 400 + 38 * i, words, 25, INK, much=soft((t - 0.5 - 1.2 * i) / 0.4))


def last(f: Frame, t: float) -> None:
    f.dot((W // 2, 235), "done", t, before="processing", ran=1.0)
    f.text(W / 2, 360, "LocalFlow", 72, bold=True, anchor="ms")
    f.text(W / 2, 418, "Free, open source, and on your computer.", 29, SOFT, much=soft((t - 0.2) / 0.5), anchor="ms")
    f.text(W / 2, 486, "github.com/DatafyingTech/LocalFlow", 29, BLUE, much=soft((t - 0.5) / 0.5), anchor="ms")


def scenes(said: dict) -> list[Scene]:
    one, two = said["dictations"]
    pictures = caption_pictures(said["call"])
    return [(2.8, title),
            dictation(one, "Hold two keys and talk", "Fillers disappear, punctuation appears.", said["engine"]),
            recording(said["file"]),
            dictation(two, "A list becomes a list", "So do letters: greeting, paragraphs, signature.", said["engine"]),
            call(said, pictures), notes(said, pictures["saved"]), (5.0, more), (4.0, tour), (3.6, phone), (3.4, last)]


# ---------------------------------------------------------------- the clip
def picture_at(film: list[Scene], t: float) -> Image.Image:
    for seconds, draw in film:
        if t < seconds:
            f = Frame()
            draw(f, t)
            edge = min(1.0, t / 0.2, (seconds - t) / 0.2)  # scenes fade into each other through the empty desk
            return Image.blend(desk(), f.image, soft(edge)) if edge < 1 else f.image
        t -= seconds
    return desk()


def ffmpeg() -> str:
    found = shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe"
    if not Path(found).exists():
        raise SystemExit("ffmpeg was not found")
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", nargs="?", const="all", choices=("all", "file"), help="ask the models again")
    ap.add_argument("--still", type=float, nargs="*", help="only these seconds, as pictures in docs/images/_tmp")
    args = ap.parse_args()
    if args.listen:
        (listen_file if args.listen == "file" else listen)()
        return 0
    film = scenes(json.loads(SAID.read_text(encoding="utf-8")))
    length = sum(s for s, _ in film)
    print(f"{length:.1f} s")
    if args.still is not None:
        (OUT / "_tmp").mkdir(exist_ok=True)
        for t in args.still:
            picture_at(film, t).convert("RGB").save(OUT / "_tmp" / f"still-{t:05.1f}.png")
        return 0
    mp4, gif = OUT / "demo.mp4", OUT / "demo.gif"
    run = subprocess.Popen([ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)],
                           stdin=subprocess.PIPE)
    for n in range(int(length * FPS)):
        run.stdin.write(picture_at(film, n / FPS).convert("RGB").tobytes())
    run.stdin.close()
    if run.wait():
        return 1
    look = "fps=12,scale=800:-2:flags=lanczos"
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(mp4), "-lavfi",
                    f"{look},split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
                    "-loop", "0", str(gif)], check=True)
    for path in (mp4, gif):
        print(path.name, f"{path.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
