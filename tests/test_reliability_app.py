"""Fast results between fallbacks, part 2: the pipeline, the phone API and restart.

See tests/test_reliability.py for the story; these need numpy (and, for the App tests, the
Windows runtime stack), so they live apart from the pure-Python ones that run everywhere.
"""
from __future__ import annotations

import copy
import io
import json
import logging
import socket
import sys
import threading
import time
import types
import urllib.error
import urllib.request
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

np = pytest.importorskip("numpy", reason="numpy is a runtime dependency (requirements.txt)")

from localflow.locks import FairLock  # noqa: E402

# ---------------------------------------------------------------- the pipeline honours the breaker

class _Rec:
    sr = 16000

    def is_usable(self, audio):
        return True, "ok"

    def prepare(self, audio):
        return audio


def _bare_app(llm_client, engine_text="send it to Sarah and cc me", tmp_path=None):
    pytest.importorskip("pynput")
    pytest.importorskip("sounddevice")
    import localflow.__main__ as lf
    from localflow import config as cfgmod
    from localflow.history import History

    app = lf.App.__new__(lf.App)
    app.cfg = copy.deepcopy(cfgmod.DEFAULTS)
    app.cfg["cleanup"]["level"] = "medium"
    app.recorder = _Rec()
    app.tour = types.SimpleNamespace(show=None)
    app.engine = types.SimpleNamespace(name="parakeet", transcribe=lambda a: engine_text, on_gpu=lambda: True)
    app.llm = llm_client
    app.llm_mon = types.SimpleNamespace(ok=True, mark_down=lambda why="": None, check=lambda **k: True)
    app.debug = False
    app.set_state = lambda *a, **k: None
    app.tray = types.SimpleNamespace(notify=lambda *a, **k: None)
    app._pipe_lock = FairLock()
    if tmp_path is not None:
        app.history = History({"enabled": True, "path": str(tmp_path / "history.jsonl")})
    return app


class _LLMSpy:
    model = "gemma3:4b"

    def __init__(self, open_):
        self.open_, self.calls = open_, 0

    def breaker_open(self):
        return self.open_

    def resident(self, max_age_s=2.0):
        return True

    def warm_now(self, level="light"):
        return True

    def cleanup(self, text, level, **kw):
        self.calls += 1
        from localflow.llm import LLMResult
        return LLMResult("Send it to Sarah and CC me.", True, 5.0, "ok")


def test_pipeline_skips_the_model_entirely_while_the_breaker_is_open():
    spy = _LLMSpy(open_=True)
    app = _bare_app(spy)
    res = app.run_pipeline(np.ones(16000, np.float32) * 0.1)
    assert spy.calls == 0
    assert res.text and res.llm_used is False


def test_pipeline_uses_the_model_and_passes_the_start_time_when_closed():
    spy = _LLMSpy(open_=False)
    seen = {}
    orig = spy.cleanup

    def cl(text, level, **kw):
        seen.update(kw)
        return orig(text, level, **kw)

    spy.cleanup = cl
    app = _bare_app(spy)
    res = app.run_pipeline(np.ones(16000, np.float32) * 0.1)
    assert spy.calls == 1 and res.llm_used is True
    assert isinstance(seen.get("started"), float) and seen["started"] <= time.perf_counter()


# ---------------------------------------------------------------- long clips: ASR in pieces
def test_split_on_pauses_cuts_at_the_quiet_part():
    pytest.importorskip("sounddevice")  # localflow.audio imports the audio stack
    from localflow.audio import split_on_pauses

    sr = 16000
    loud = np.full(sr * 25, 0.3, np.float32)
    quiet = np.zeros(sr // 2, np.float32)
    x = np.concatenate([loud, quiet, loud, quiet, loud])  # 76 s, pauses at ~25 s and ~50.5 s
    pieces = split_on_pauses(x, sr, max_s=30, min_s=20)
    assert sum(p.size for p in pieces) == x.size, "no audio may be dropped or duplicated"
    assert all(p.size <= 30 * sr for p in pieces)
    first_cut = pieces[0].size / sr
    assert 25.0 <= first_cut <= 25.5, f"cut at {first_cut:.2f} s, not in the pause"
    assert split_on_pauses(x[: sr * 10], sr, max_s=30)[0].size == sr * 10


def test_a_long_parakeet_clip_is_transcribed_in_pieces():
    lengths = []
    app = _bare_app(_LLMSpy(True))
    app.engine = types.SimpleNamespace(name="parakeet", transcribe=lambda a: (lengths.append(a.size), "")[1])
    assert app._transcribe(np.ones(16000 * 75, np.float32) * 0.1) == ""
    assert len(lengths) >= 4 and max(lengths) <= 16000 * 20 and sum(lengths) >= 16000 * 75


def test_whisper_gets_the_whole_clip():
    lengths = []
    app = _bare_app(_LLMSpy(True))
    app.engine = types.SimpleNamespace(name="whisper", transcribe=lambda a: (lengths.append(a.size), "x")[1])
    app._transcribe(np.ones(16000 * 75, np.float32))
    assert lengths == [16000 * 75]


def test_a_recording_that_cannot_be_transcribed_is_saved(monkeypatch, tmp_path):
    pytest.importorskip("pynput")
    pytest.importorskip("sounddevice")
    import localflow.__main__ as lf

    monkeypatch.setattr(lf, "FAILED_AUDIO_DIR", tmp_path / "failed")

    class Broken:
        name = "parakeet"

        def load(self): pass
        def unload(self): pass
        def on_gpu(self): return True
        def transcribe(self, a): raise RuntimeError("CUDA failure 999")

    monkeypatch.setattr(lf, "create_engine", lambda cfg: Broken())
    app = _bare_app(_LLMSpy(True))
    app.engine = Broken()
    with pytest.raises(lf.ASRError):
        app.run_pipeline(np.ones(16000, np.float32) * 0.1)
    saved = list((tmp_path / "failed").glob("*.wav"))
    assert len(saved) == 1
    with wave.open(str(saved[0])) as w:
        assert w.getnframes() == 16000


# ---------------------------------------------------------------- last_insert (docs/API.md)
def test_last_insert_goes_into_the_log_line_and_the_history_record(tmp_path, caplog):
    pytest.importorskip("pynput")
    pytest.importorskip("sounddevice")
    import localflow.__main__ as lf

    app = _bare_app(_LLMSpy(False), tmp_path=tmp_path)
    with caplog.at_level(logging.INFO, logger="localflow"):
        app.dictate_remote(np.ones(16000, np.float32) * 0.1, "ptt", None, "com.whatsapp", last_insert="clipboard")
        app.dictate_remote(np.ones(16000, np.float32) * 0.1, "ptt", None, "com.whatsapp")
    assert "| prev insert: clipboard |" in caplog.text
    recs = [json.loads(ln) for ln in (tmp_path / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    assert recs[0]["prev_insert"] == "clipboard"
    assert "prev_insert" not in recs[1], "absent stays absent"
    assert lf.CLIPBOARD_WARN_EVERY == 5


def test_every_fifth_clipboard_fallback_in_a_row_from_one_app_is_a_warning(caplog):
    app = _bare_app(_LLMSpy(False))
    with caplog.at_level(logging.INFO, logger="localflow"):
        for i in range(4):
            app.note_last_insert("com.slack", "clipboard" if i % 2 else "paste")
            app.note_last_insert("com.other", "clipboard")  # another app does not break the run
        assert not [r for r in caplog.records if r.levelno == logging.WARNING and "com.slack" in r.getMessage()]
        app.note_last_insert("com.slack", "none")  # nothing delivered: neither extends nor breaks it
        app.note_last_insert("com.slack", "clipboard")
        warns = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING and "com.slack" in r.getMessage()]
        assert len(warns) == 1 and "5 times in a row" in warns[0]
        app.note_last_insert("com.slack", "commit")  # typed properly: the run is over
        for _ in range(4):
            app.note_last_insert("com.slack", "clipboard")
        warns = [r for r in caplog.records if r.levelno == logging.WARNING and "com.slack" in r.getMessage()]
        assert len(warns) == 1
        for _ in range(6):
            app.note_last_insert("com.slack", "clipboard")
        warns = [r for r in caplog.records if r.levelno == logging.WARNING and "com.slack" in r.getMessage()]
        assert len(warns) == 3  # the 5th and 10th of this run as well as the first run's 5th


def test_server_status_for_dictate_does_not_probe_synchronously():
    app = _bare_app(_LLMSpy(False))
    calls = []
    app.llm_mon = types.SimpleNamespace(ok=False, check=lambda **k: (calls.append("sync"), time.sleep(1))[0])
    app.probe_llm_async = lambda: calls.append("async")
    app.engine = types.SimpleNamespace(name="parakeet", on_gpu=lambda: True)
    app.ready, app.paused, app.load_error = True, False, ""
    t = time.perf_counter()
    st = app.server_status(probe=False)
    assert time.perf_counter() - t < 0.1 and calls == ["async"]
    assert st["ready"] is True


def test_restart_lets_the_dictation_in_flight_finish_first():
    app = _bare_app(_LLMSpy(False))
    app.engine = types.SimpleNamespace(name="parakeet", on_gpu=lambda: True)
    app.ready, app.paused, app.load_error = True, False, ""
    import queue as _q

    app._queue = _q.Queue()
    finished = []

    def in_flight():
        with app._pipe_lock:
            time.sleep(0.4)
            finished.append(time.perf_counter())

    t = threading.Thread(target=in_flight)
    t.start()
    time.sleep(0.05)
    t0 = time.perf_counter()
    assert app._finish_in_flight(timeout=5) is True
    assert finished and finished[0] <= time.perf_counter()
    assert time.perf_counter() - t0 >= 0.3
    st = app.server_status(probe=False)
    assert st["ready"] is False and "restarting" in st["error"]
    t.join()


def test_restart_does_not_wait_forever_for_a_wedged_pipeline():
    app = _bare_app(_LLMSpy(False))
    app._pipe_lock.acquire()  # wedged
    t = time.perf_counter()
    assert app._finish_in_flight(timeout=0.3) is False
    assert time.perf_counter() - t < 1.0


# ---------------------------------------------------------------- the phone API
from localflow import server as srv  # noqa: E402

TOKEN = "test-token-0123456789abcdefghij"


class _Res:
    def __init__(self, text="Hello world."):
        self.text, self.raw, self.level, self.llm_used = text, text, "medium", False
        self.press_enter, self.empty, self.audio_s = False, False, 1.0
        self.timings = {"asr_ms": 1, "rules_ms": 0.1, "llm_ms": 0, "total_ms": 2}


def _status():
    return {"version": "x", "engine": "parakeet", "gpu": True, "llm": "g", "llm_ok": True,
            "ready": True, "paused": False, "error": ""}


@pytest.fixture
def server():
    made = []

    def make(pipeline, **kw):
        s = srv.DictationServer({"bind": "127.0.0.1", "port": 0, "token": TOKEN, "tailscale_serve": False},
                                pipeline=pipeline, status=_status, **kw)
        s.start()
        made.append(s)
        return s

    yield make
    for s in made:
        s.stop()


def _wav(seconds=1.0):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.ones(int(16000 * seconds)) * 3000).astype("<i2").tobytes())
    return buf.getvalue()


def _post(s, query="", body=None, timeout=10):
    req = urllib.request.Request(f"http://127.0.0.1:{s.port}/v1/dictate{query}", data=body or _wav(), method="POST",
                                 headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "audio/wav"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_last_insert_is_handed_to_the_pipeline(server):
    got = []

    def pipeline(audio, mode, level, app, last_insert=None):
        got.append(last_insert)
        return _Res()

    s = server(pipeline)
    assert _post(s, "?last_insert=clipboard")[0] == 200
    assert _post(s, "?last_insert=SetText")[0] == 200
    assert _post(s, "?last_insert=weird%0Avalue")[0] == 200  # unknown: kept, but cannot forge a log line
    assert _post(s)[0] == 200
    assert got == ["clipboard", "settext", "weirdvalue", None]


def test_old_four_argument_pipelines_still_work_without_last_insert(server):
    s = server(lambda audio, mode, level, app: _Res())
    assert _post(s)[0] == 200


def test_a_request_behind_a_long_dictation_gets_a_quick_503_busy(server):
    lock = FairLock()
    s = server(lambda *a, **k: _Res(), lock=lock, busy_wait_s={"ptt": 0.3, "handsfree": 0.6})
    lock.acquire()  # a two-minute speech is being transcribed
    try:
        t = time.perf_counter()
        code, body = _post(s)
        took = time.perf_counter() - t
    finally:
        lock.release()
    assert code == 503 and body["error"].startswith("busy")
    assert took < 2.0
    assert _post(s)[0] == 200, "and the lock is not left held"


def test_parallel_requests_are_all_answered_in_arrival_order(server):
    order = []

    def pipeline(audio, mode, level, app, **kw):
        order.append(app)
        time.sleep(0.03)
        return _Res(app)

    lock = FairLock()
    s = server(pipeline, lock=lock)
    lock.acquire()
    results = {}
    threads = []
    for i in range(10):
        t = threading.Thread(target=lambda i=i: results.__setitem__(i, _post(s, f"?app=req{i}")))
        t.start()
        threads.append(t)
        while lock.waiting() < i + 1:
            time.sleep(0.002)
    lock.release()
    for t in threads:
        t.join(10)
    assert all(results[i][0] == 200 and results[i][1]["text"] == f"req{i}" for i in range(10))
    assert order == [f"req{i}" for i in range(10)]


def test_a_client_that_disconnects_mid_request_does_not_hold_the_lock(server, caplog):
    started = threading.Event()

    def pipeline(audio, mode, level, app, **kw):
        started.set()
        time.sleep(0.3)
        return _Res()

    lock = FairLock()
    s = server(pipeline, lock=lock)
    body = _wav()
    head = (f"POST /v1/dictate HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {TOKEN}\r\n"
            f"Content-Type: audio/wav\r\nContent-Length: {len(body)}\r\n\r\n").encode()
    with caplog.at_level(logging.INFO, logger="localflow.server"):
        c = socket.create_connection(("127.0.0.1", s.port))
        c.sendall(head + body)
        assert started.wait(5)
        c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")  # RST on close
        c.close()
        time.sleep(0.6)
    assert not lock.locked()
    assert _post(s)[0] == 200
    # a second one that gives up half-way through the upload
    c = socket.create_connection(("127.0.0.1", s.port))
    c.sendall(head + body[: len(body) // 2])
    c.close()
    time.sleep(0.2)
    assert _post(s)[0] == 200 and not lock.locked()


def test_a_phone_that_stalls_mid_upload_is_dropped_after_the_socket_timeout(server, monkeypatch):
    monkeypatch.setattr(srv._Handler, "timeout", 0.3)
    s = server(lambda *a, **k: _Res())
    body = _wav()
    c = socket.create_connection(("127.0.0.1", s.port))
    c.sendall((f"POST /v1/dictate HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {TOKEN}\r\n"
               f"Content-Type: audio/wav\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body[:100])
    c.settimeout(3)
    t = time.perf_counter()
    data = c.recv(100)  # the server closes the connection instead of waiting forever
    assert data == b"" and time.perf_counter() - t < 2.5
    c.close()


def test_dictate_uses_the_quick_status_not_the_probing_one(server):
    probes = []

    def slow_status():
        probes.append(1)
        time.sleep(0.5)
        return _status()

    s = srv.DictationServer({"bind": "127.0.0.1", "port": 0, "token": TOKEN, "tailscale_serve": False},
                            pipeline=lambda *a, **k: _Res(), status=slow_status, quick_status=_status)
    s.start()
    try:
        t = time.perf_counter()
        assert _post(s)[0] == 200
        assert time.perf_counter() - t < 0.4 and probes == []
    finally:
        s.stop()


def test_503_carries_the_restarting_reason(server):
    s = srv.DictationServer({"bind": "127.0.0.1", "port": 0, "token": TOKEN, "tailscale_serve": False},
                            pipeline=lambda *a, **k: _Res(),
                            status=lambda: dict(_status(), ready=False, error="LocalFlow is restarting; try again"))
    s.start()
    try:
        code, body = _post(s)
        assert code == 503 and "restarting" in body["error"]
    finally:
        s.stop()


# ---------------------------------------------------------------- when the model is asked, and where lines break
def test_text_that_is_already_clean_is_not_sent_to_the_model():
    spy = _LLMSpy(open_=False)
    app = _bare_app(spy, "The plumber comes tomorrow, so please leave the door open.")
    res = app.run_pipeline(np.ones(16000, np.float32) * 0.1)
    assert spy.calls == 0 and res.llm_used is False
    assert res.text == "The plumber comes tomorrow, so please leave the door open."


def test_lists_look_the_same_with_and_without_the_model():
    said = "I need to get milk, eggs, and bread."
    for open_ in (True, False):
        app = _bare_app(_LLMSpy(open_=open_), said)
        assert app.run_pipeline(np.ones(16000, np.float32) * 0.1).text == "I need to get:\n- Milk\n- Eggs\n- Bread"


@pytest.mark.parametrize("method, process, breaks", [
    ("paste", "notepad.exe", True), ("paste", "WindowsTerminal.exe", False), ("scancode", "game.exe", False), ("type", "notepad.exe", False),
])
def test_no_line_breaks_for_terminals_and_typed_text(monkeypatch, tmp_path, method, process, breaks):
    app = _bare_app(_LLMSpy(open_=True), "I need to get milk, eggs, and bread.", tmp_path)
    import localflow.__main__ as lf

    sent = []
    monkeypatch.setattr(lf.inject, "resolve_method", lambda *a, **k: method)
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "window")
    monkeypatch.setattr(lf.winfocus, "foreground", lambda: lf.winfocus.ForegroundInfo(process=process))
    monkeypatch.setattr(lf.inject, "inject", lambda text, **k: sent.append(text) or True)
    app.handsfree = False
    app.recorder.recording = False
    app._process(np.ones(16000, np.float32) * 0.1)
    assert ("\n" in sent[0]) is breaks


def test_the_phone_path_lays_text_out_for_a_phone(tmp_path):
    audio = np.ones(16000, np.float32) * 0.1
    app = _bare_app(_LLMSpy(open_=True), "I need to get milk, eggs, and bread.", tmp_path)
    assert "\n" not in app.dictate_remote(audio, "ptt", None, "phone").text
    assert "\n" not in app.dictate_remote(audio, "handsfree", "high", "com.google.android.apps.messaging").text
    assert "\n- Milk" in app.dictate_remote(audio, "ptt", "none", "com.google.android.keep").text
    assert "\n" not in app.dictate_remote(audio, "ptt", "none", "com.google.android.keep", one_line=True).text
    assert "\n- Milk" in app.run_pipeline(audio, app_title="notes.txt - Notepad").text


def test_repasting_into_a_terminal_brings_no_laid_out_lines(monkeypatch, tmp_path):
    app = _bare_app(_LLMSpy(open_=True), "I need to get milk, eggs, and bread.", tmp_path)
    import localflow.__main__ as lf

    sent, process = [], ["notepad.exe"]
    monkeypatch.setattr(lf.inject, "resolve_method", lambda *a, **k: "paste")
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "window")
    monkeypatch.setattr(lf.winfocus, "foreground", lambda: lf.winfocus.ForegroundInfo(process=process[0]))
    monkeypatch.setattr(lf.inject, "inject", lambda text, **k: sent.append(text) or True)
    app.handsfree = app.recorder.recording = False
    app.repaste()
    assert sent == []  # nothing dictated yet
    app._process(np.ones(16000, np.float32) * 0.1)
    process[0] = "WindowsTerminal.exe"
    app.repaste()
    process[0] = "notepad.exe"
    app.repaste()
    assert sent[1] == "I need to get milk, eggs, and bread." and sent[0] == sent[2] and "\n- Milk" in sent[0]


# ---------------------------------------------------------------- the clean-up menu
def _cleanup_menu(app):
    app.handsfree = app.paused = False
    app.state, app._autostart_on = "idle", False
    app.pill = types.SimpleNamespace(enabled=True)
    app.calls = types.SimpleNamespace(active=False, unsaved=False, open_folder=None, notes_state="")
    app._llm_off = lambda: ""
    return next(i[2] for i in app.menu_spec() if i[0] == "menu" and i[1] == "Clean up what I say")


@pytest.mark.parametrize("stored", ["none", "light", "medium", "high"])
def test_the_menu_offers_two_ways_and_keeps_the_stored_level(stored):
    app = _bare_app(_LLMSpy(open_=True))
    app.cfg["cleanup"]["level"] = stored
    calls = []
    app.set_ai = lambda on: (calls.append(on), app.cfg["cleanup"].update(level="medium" if on else "none"))
    app.cfg["cleanup"]["handsfree_level"] = "high"
    rules, ai = [i for i in _cleanup_menu(app) if i[0] == "radio"]
    assert (rules[2](), ai[2]()) == (stored == "none", stored != "none")
    ai[3]()
    assert calls == ([True] if stored == "none" else [])
    rules[3]()
    assert app.cfg["cleanup"]["level"] == "none" and rules[2]() and not ai[2]()
    labels = lambda: " ".join(i[1] for i in _cleanup_menu(app) if i[0] == "label")
    assert "Hands-free speech still uses AI" in labels()  # it has its own level, which the menu does not change
    app.cfg["cleanup"]["handsfree_level"] = "none"
    assert "Hands-free" not in labels()
    assert any("Ctrl+Win+Alt" in i[1] for i in _cleanup_menu(app) if i[0] == "label")


@pytest.mark.parametrize("there", [True, False])
def test_the_polish_hotkey_always_types_something(monkeypatch, tmp_path, there):
    spy = _LLMSpy(open_=False)
    from localflow.llm import LLMResult
    spy.polish = lambda text: LLMResult("Send it to Sarah, and CC me.", True, 5.0, "ok")
    app = _bare_app(spy, "Send it to Sarah and cc me.", tmp_path)
    import localflow.__main__ as lf

    sent = []
    monkeypatch.setattr(lf.inject, "resolve_method", lambda *a, **k: "paste")
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "window")
    monkeypatch.setattr(lf.winfocus, "foreground", lambda: lf.winfocus.ForegroundInfo(process="notepad.exe"))
    monkeypatch.setattr(lf.inject, "inject", lambda text, **k: sent.append(text) or True)
    app.cfg["cleanup"].update(level="none", handsfree_level="none")
    app.handsfree = app.recorder.recording = False
    app._polish_model = lambda tell: there
    app._process(np.ones(16000, np.float32) * 0.1, True)
    assert sent == ["Send it to Sarah, and CC me." if there else "Send it to Sarah and cc me."]


@pytest.mark.parametrize("speech, told", [(3.0, 1), (0.0, 0)])
def test_speech_that_stays_without_words_is_told(monkeypatch, speech, told):
    """Nothing typed and nothing said about it looks like a broken app; for a breath it is right."""
    app = _bare_app(_LLMSpy(open_=True), engine_text="")
    import localflow.__main__ as lf

    notes, played, states = [], [], []
    monkeypatch.setattr(lf.voice, "unheard", lambda audio, times: speech)
    monkeypatch.setattr(lf.sounds, "play", lambda name, *a: played.append(name))
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "")
    app.tray.notify = lambda text, *a: notes.append(text)
    app.handsfree, app._ahead, app.recorder.recording = False, None, False
    app.set_state = states.append
    app._process(np.full(48000, 0.1, np.float32))
    assert len(notes) == told and played == ["error"] * told
    assert states[-1] == ("error" if told else "idle")


@pytest.mark.parametrize("broken", ["clean", "finish"])
def test_a_text_rule_that_fails_costs_no_dictation(monkeypatch, broken):
    import localflow.__main__ as lf

    app = _bare_app(_LLMSpy(open_=True))
    monkeypatch.setattr(lf.cleanup, broken, lambda *a, **k: [][0])
    assert app.run_pipeline(np.ones(16000, np.float32) * 0.1).text.lower().startswith("send it to sarah")


def test_two_dictations_in_a_row_do_not_run_together(monkeypatch, tmp_path):
    app = _bare_app(_LLMSpy(open_=True), "See you at 10.", tmp_path)
    import localflow.__main__ as lf

    sent, window = [], [7]
    monkeypatch.setattr(lf.inject, "resolve_method", lambda *a, **k: "paste")
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "window")
    monkeypatch.setattr(lf.winfocus, "foreground", lambda: lf.winfocus.ForegroundInfo(hwnd=window[0], process="notepad.exe"))
    monkeypatch.setattr(lf.winfocus, "foreground_window", lambda: window[0])
    monkeypatch.setattr(lf.inject, "inject", lambda text, lead="", **k: sent.append(lead + text) or True)
    app.handsfree = app.recorder.recording = False
    app.hotkeys = types.SimpleNamespace(touched_at=0.0)

    def say():
        app._process(np.ones(16000, np.float32) * 0.1)
        return sent[-1]

    assert say() == "See you at 10." and say() == " See you at 10."
    window[0] = 8
    assert say() == "See you at 10."  # another window
    app.hotkeys.touched_at = time.monotonic() + 1
    assert say() == "See you at 10."  # a key or a click: the cursor may stand anywhere
    app.hotkeys.touched_at = 0.0
    app.repaste()
    assert sent[-1] == "See you at 10." and say() == " See you at 10."
    app.cfg["inject"]["join_dictations"] = False
    assert say() == "See you at 10."


@pytest.mark.parametrize("start", ["start_recording", "toggle_handsfree"])
def test_no_microphone_is_said_out_loud(monkeypatch, tmp_path, start):
    app = _bare_app(_LLMSpy(open_=True), "Hello.", tmp_path)
    import localflow.__main__ as lf

    def broken(**k):
        raise OSError("no device")

    played, told, states = [], [], []
    monkeypatch.setattr(lf.sounds, "play", lambda name, *a: played.append(name))
    monkeypatch.setattr(lf.inject, "foreground_window_title", lambda: "window")
    app.recorder = types.SimpleNamespace(start=broken, recording=False)
    app.tray = types.SimpleNamespace(notify=lambda text, *a: told.append(text))
    app.ready, app.paused, app.handsfree, app.state = True, False, False, "idle"
    app.set_state = lambda state, *a: states.append(state)
    app._prepare_llm = lambda level: None
    getattr(app, start)()
    assert played == ["error"] and states == ["error"] and len(told) == 1 and "microphone" in told[0] and not app.handsfree
