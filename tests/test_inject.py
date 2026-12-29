"""Unit tests for injection-method selection and the scancode mapping (no keys are sent)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# These tests exercise Windows-only modules (ctypes.wintypes, user32) and the desktop deps
# (pynput, pyperclip). Skip the whole module elsewhere so CI on Linux/macOS stays green.
if sys.platform != "win32":
    pytest.skip("Windows-only (inject/winfocus use user32)", allow_module_level=True)
pytest.importorskip("pynput", reason="desktop dependency not installed")
pytest.importorskip("pyperclip", reason="desktop dependency not installed")

from localflow import inject, winfocus  # noqa: E402
from localflow.config import DEFAULTS  # noqa: E402

# inject.type_apps ships empty (see test_defaults); this is the documented FiveM example, kept
# here because the prefix/substring matching is what these tests are actually about.
TYPE_APPS = ["FiveM"]


def _info(process="", title="", fullscreen=False):
    return winfocus.ForegroundInfo(hwnd=1, title=title, process=process, pid=1, fullscreen=fullscreen)


@pytest.mark.parametrize(
    "process, expected",
    [
        ("FiveM.exe", True),
        ("FiveM_GTAProcess.exe", True),
        ("FiveM_b3788_GTAProcess.exe", True),
        ("fivem_b1234_gtaprocess.exe", True),
        ("notepad.exe", False),
        ("chrome.exe", False),
    ],
)
def test_type_apps_prefix_match(process, expected):
    assert winfocus.matches_app(_info(process=process), TYPE_APPS) is expected


def test_type_apps_title_substring():
    assert winfocus.matches_app(_info(process="code.exe", title="main.py - Visual Studio Code"), ["Visual Studio Code"])
    assert not winfocus.matches_app(_info(process="code.exe", title="main.py"), ["Visual Studio Code"])
    assert not winfocus.matches_app(_info(process="x.exe"), ["", None])


def test_resolve_method_auto():
    apps = TYPE_APPS
    assert inject.resolve_method("auto", apps, info=_info(process="notepad.exe")) == "paste"
    assert inject.resolve_method("auto", apps, info=_info(process="FiveM_b3788_GTAProcess.exe")) == "scancode"
    assert inject.resolve_method("auto", apps, info=_info(process="game.exe", fullscreen=True)) == "scancode"
    assert inject.resolve_method("auto", apps, info=_info(process="notepad.exe"), force_scancode=True) == "scancode"


def test_resolve_method_explicit():
    assert inject.resolve_method("paste", ["FiveM"], info=_info(process="FiveM.exe")) == "paste"
    assert inject.resolve_method("scancode", [], info=_info(process="notepad.exe")) == "scancode"
    assert inject.resolve_method("type", [], info=_info()) == "type"
    assert inject.resolve_method("bogus", [], info=_info()) == "paste"


def test_defaults():
    assert DEFAULTS["inject"]["method"] == "auto"
    # ships empty: fullscreen apps are detected on their own, and a shipped app name would force
    # keystroke typing on users who have never heard of that app
    assert DEFAULTS["inject"]["type_apps"] == []
    assert DEFAULTS["inject"]["scancode_delay_ms"] == 12
    assert DEFAULTS["inject"]["scancode_max_chars"] == 500
    assert DEFAULTS["inject"]["scancode_newlines"] is False
    assert DEFAULTS["ui"]["hide_when_fullscreen"] is False
    assert DEFAULTS["gpu"]["auto_pause_fullscreen"] is False
    assert DEFAULTS["llm"]["keep_alive"] == 300
    # The interactive budget is sized for a WARM model (measured
    # 150-600 ms). A cold one is skipped by llm.skip_when_cold instead of being waited for.
    assert (DEFAULTS["llm"]["timeout_ms"], DEFAULTS["llm"]["timeout_per_word_ms"], DEFAULTS["llm"]["timeout_max_ms"]) == (2500, 80, 20000)
    assert DEFAULTS["llm"]["skip_when_cold"] is True
    assert DEFAULTS["asr"]["gpu_mem_limit_mb"] == 3072


@pytest.mark.skipif(sys.platform != "win32", reason="win32 keyboard layout")
def test_scancode_mapping_ascii():
    # every printable ASCII character has a key (possibly shifted) in a US/most Latin layouts
    for ch in "Hello, World! It's 5pm: test (ok)?":
        sc = inject.scancode_for(ch)
        assert sc is not None, ch
        scan, mods, ext = sc
        assert 0 < scan < 0x80
        assert mods in (0, 1, 2, 4, 6)
    assert inject.scancode_for("H")[1] & 1  # shifted
    assert inject.scancode_for("h")[1] == 0
    assert inject.scancode_for("!")[1] & 1
    assert inject.scancode_for("\U0001F600") is None  # emoji: unicode fallback


def test_utf16_units():
    assert inject._utf16_units("a") == ["a"]
    assert len(inject._utf16_units("\U0001F600")) == 2  # surrogate pair


def test_llm_keep_alive_parsing():
    from localflow.llm import OllamaClient

    assert OllamaClient({"keep_alive": 600}).keep_alive_s() == 600
    assert OllamaClient({"keep_alive": -1}).keep_alive_s() is None
    assert OllamaClient({"keep_alive": "10m"}).keep_alive_s() == 600
    c = OllamaClient({"keep_alive": 600})
    assert c.needs_warm()  # never called
    import time

    c.last_ok = time.monotonic()
    assert not c.needs_warm()
    c.last_ok = time.monotonic() - 590
    assert c.needs_warm()  # within the 30 s margin of unloading


# ---------------------------------------------------------------- the clipboard is read ahead
class Clip:
    """A clipboard with a sequence number, like the one of Windows."""

    def __init__(self, monkeypatch, text="before"):
        self.text, self.number, self.reads, self.sent = text, 7, 0, []
        monkeypatch.setattr(inject, "_clip_number", lambda: self.number)
        monkeypatch.setattr(inject, "_clip_get", self.get)
        monkeypatch.setattr(inject, "_clip_set", self.set)
        monkeypatch.setattr(inject, "wait_modifiers_released", lambda: True)
        monkeypatch.setattr(inject, "_kb", self)
        monkeypatch.setattr(inject, "_seen", None)

    def get(self):
        self.reads += 1
        return self.text

    def set(self, text):
        self.text, self.number = text, self.number + 1
        return True

    def press(self, key): self.sent.append((key, self.text))
    def release(self, key): pass


def looked():
    import threading

    inject.look_at_clipboard()
    [t.join(5) for t in threading.enumerate() if t.name == "clipboard"]


def test_the_clipboard_is_not_read_again_when_nothing_changed(monkeypatch):
    clip = Clip(monkeypatch)
    looked()
    assert clip.reads == 1 and inject._clip_before() == "before" and clip.reads == 1
    assert inject._clip_before() == "before" and clip.reads == 2  # one look serves one paste


def test_something_copied_in_between_is_what_comes_back(monkeypatch):
    import time

    clip = Clip(monkeypatch)
    looked()
    clip.set("copied while the text was made")
    assert inject.inject("dictated", restore_ms=50)
    assert clip.sent[1] == ("v", "dictated")
    time.sleep(0.3)
    assert clip.text == "copied while the text was made"


def test_a_clipboard_that_changes_all_the_time_is_read_when_it_is_needed(monkeypatch):
    clip = Clip(monkeypatch)

    def restless():
        clip.number += 1
        clip.reads += 1
        return "new"

    monkeypatch.setattr(inject, "_clip_get", restless)
    looked()
    assert inject._seen is None and inject._clip_before() == "new"


def test_a_slow_paste_says_what_took_long(monkeypatch, caplog):
    import time

    clip = Clip(monkeypatch)
    monkeypatch.setattr(inject, "_clip_get", lambda: time.sleep(0.09) or "before")
    with caplog.at_level("INFO"):
        inject.inject("dictated")
        assert "slow paste" in caplog.text and "before" not in caplog.text and "dictated" not in caplog.text
        caplog.clear()
        monkeypatch.setattr(inject, "_clip_get", clip.get)
        inject.inject("dictated")
        assert "slow paste" not in caplog.text


@pytest.mark.parametrize("before, text, between", [
    ("See you at 10.", "Thank you.", " "),
    ("One word", "and another", " "),
    ("Hands-free ends with a space. ", "Next.", ""),
    ("A line\n", "Next.", ""),
    ("It is late", ", so go home.", ""),
    ("", "First.", ""),
    ("Groceries:\n- Milk\n- Eggs", "Call the vet.", "\n"),
    ("I will bring this.", "Groceries:\n- Milk\n- Eggs", "\n"),
    ("www.example.com/", "help", ""),
])
def test_what_belongs_between_two_dictations(before, text, between):
    assert inject.joint(before, text) == between


def test_typed_text_gets_no_line_break_in_between():
    assert inject.joint("- Eggs", "Call the vet.", line_breaks=False) == " "


def test_what_separates_two_dictations_is_not_pasted_again(monkeypatch):
    clip = Clip(monkeypatch)
    assert inject.inject("Thank you.", lead=" ")
    assert clip.sent[1] == ("v", " Thank you.") and inject.last_text() == "Thank you."


# ---------------------------------------------------------------- a clipboard that does not answer
def held(monkeypatch):
    """Another program offers something and does not hand it over."""
    import threading

    clip, free, typed = Clip(monkeypatch), threading.Event(), []
    monkeypatch.setattr(inject, "CLIPBOARD_S", 0.1)
    monkeypatch.setattr(inject, "_clip_read", lambda: free.wait(10) and None)
    monkeypatch.setattr(inject, "type_out", lambda text: typed.append(text) or True)
    monkeypatch.setattr(inject, "_looking", threading.Lock())
    return clip, free, typed


def test_a_clipboard_that_does_not_answer_does_not_hold_up_the_text(monkeypatch):
    import time

    clip, free, typed = held(monkeypatch)
    try:
        inject.look_at_clipboard()
        t = time.perf_counter()
        for _ in range(3):  # and the next ones do not queue up behind it
            inject.look_at_clipboard()
            assert inject.inject("dictated")
        assert time.perf_counter() - t < 2 and typed == ["dictated"] * 3 and clip.sent == []
    finally:
        free.set()


def test_the_paste_is_back_when_the_clipboard_answers_again(monkeypatch):
    import time

    clip, free, typed = held(monkeypatch)
    assert inject.inject("one") and typed == ["one"]
    free.set()
    time.sleep(0.2)
    assert inject.inject("two") and typed == ["one"] and clip.sent[1] == ("v", "two")


def test_a_clipboard_that_cannot_be_set_does_not_lose_the_text(monkeypatch):
    Clip(monkeypatch)
    typed = []
    monkeypatch.setattr(inject, "_clip_set", lambda text: False)
    monkeypatch.setattr(inject, "type_out", lambda text: typed.append(text) or True)
    assert inject.inject("dictated") and typed == ["dictated"]


def test_typed_text_has_every_character_and_never_presses_enter(monkeypatch):
    keys = []
    monkeypatch.setattr(inject, "_send", lambda *k: keys.extend(k) or True)
    text = "Dear Zo\u00eb,\n- one \U0001f600 " + "x" * 50
    assert inject.type_out(text)
    down = [k.u.ki for k in keys if not k.u.ki.dwFlags & inject.KEYEVENTF_KEYUP]
    assert len(keys) == 2 * len(down) and all(k.wVk == 0 for k in down)
    assert b"".join(k.wScan.to_bytes(2, "little") for k in down).decode("utf-16-le") == text.replace("\n", " ")
