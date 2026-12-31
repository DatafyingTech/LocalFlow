"""python3.14 ios/scripts/check_same.py: is the iPhone app still the same as Android and the PC?

- the models: the table in SpeechModel.swift against the one in SpeechModel.kt;
- the text: what the app on the simulator made of each clip (ios/build/speech-*.json, from EngineEndToEndTests)
  against what the PC's rules, and Android's phone.py from beginning to end, make here of the same raw text.
"""
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ANDROID = ROOT / "android/app/src/main"
sys.path[:0] = [str(ROOT), str(ANDROID / "python")]

import phone  # noqa: E402

from localflow import cleanup  # noqa: E402

RULES = (ANDROID / "assets/cleanup.json").read_text(encoding="utf-8")
wrong = []


def parts(file):
    found = re.findall(r'Part\((?:name: )?"([^"]+)", (?:size: )?([\d_]+), (?:sha256: )?"(\w{64})"\)', file.read_text(encoding="utf-8"))
    return [(name, int(size), sha) for name, size, sha in found]


class Model:
    """Hears in every clip what the iPhone heard."""

    def __init__(self, raw):
        self.raw = raw

    def transcribe(self, samples):
        return self

    def getText(self):
        return self.raw

    def getStarts(self):
        return None

    def voice(self, samples):
        return np.ones(len(samples) // 2048, np.float32).tobytes()


class Recording:
    def __init__(self, file):
        with wave.open(str(file)) as w:
            self.samples = np.frombuffer(w.readframes(w.getnframes()), "<i2")

    def since(self, first):
        return self.samples[first:].tobytes()


if parts(ROOT / "ios/Engine/SpeechModel.swift") != parts(ANDROID / "kotlin/tech/datafying/localflow/SpeechModel.kt"):
    wrong.append("the models are not those of Android")

results = sorted((ROOT / "ios/build").glob("speech-*.json"))
if not results:
    wrong.append("no results from the simulator")
for file in results:
    for clip in json.loads(file.read_text(encoding="utf-8")):
        raw, text = clip["raw"], clip["text"]
        pc = cleanup.clean(raw, json.loads(RULES), app="", line_breaks=True, phone=True)
        there = {"the PC's rules": (pc.text, pc.press_enter)}
        if clip["seconds"] < 15:  # longer ones are heard in windows, which the made-up model does not know
            phone.setup(Model(raw), RULES)
            android = json.loads(phone.Listener(Recording(ROOT / f"ios/build/clips/{clip['clip']}.wav")).finish("", True))
            there["Android's phone.py"] = android["text"], android["press_enter"]
        for who, answer in there.items():
            same = answer == (text, clip["pressEnter"])
            print(f"{file.stem} {clip['clip']}: {who}: {'same' if same else 'DIFFERENT'}")
            if not same:
                wrong.append(f"{file.stem} {clip['clip']}\n  iPhone: {text!r} {clip['pressEnter']}\n  {who}: {answer!r}")
print("\n".join(wrong) or "all the same")
sys.exit(bool(wrong))
