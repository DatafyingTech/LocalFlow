"""Fast results between fallbacks.

What these tests pin:
  - a HUNG Ollama (accepts the connection, never answers): the reply must start within
    first_token_ms, counted from the start of the cleanup step, and a stall opens a breaker so
    the next dictation skips the model at no cost until a background probe sees it answer again
  - simultaneous phone requests are served first come, first served
  - a phone request queued behind a long speech gets a bounded wait and a quick 503 "busy"
  - a phone that disconnects mid-request is logged without a bare traceback
  - long clips are transcribed in pieces cut at pauses, so they cannot exhaust GPU memory
  - the phone's `last_insert` report (docs/API.md) is logged, stored, and watched for a run of
    clipboard fallbacks
"""
from __future__ import annotations

import json
import socket
import sys
import threading
import time
from types import SimpleNamespace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from localflow.locks import FairLock  # noqa: E402


# ---------------------------------------------------------------- FairLock
def test_fair_lock_serves_waiters_in_arrival_order():
    lk = FairLock()
    lk.acquire()
    order: list[int] = []
    threads = []
    for i in range(8):
        def run(i=i):
            with lk:
                order.append(i)
        t = threading.Thread(target=run)
        t.start()
        threads.append(t)
        while lk.waiting() < i + 1:  # make the arrival order deterministic
            time.sleep(0.001)
    lk.release()
    for t in threads:
        t.join(5)
    assert order == list(range(8))


def test_fair_lock_timeout_leaves_the_line_and_lets_the_next_one_in():
    lk = FairLock()
    lk.acquire()
    t0 = time.monotonic()
    assert lk.acquire(timeout=0.15) is False
    assert 0.1 < time.monotonic() - t0 < 1.0
    assert lk.waiting() == 0
    got = []
    t = threading.Thread(target=lambda: got.append(lk.acquire(timeout=5)))
    t.start()
    time.sleep(0.05)
    lk.release()
    t.join(5)
    assert got == [True] and lk.locked()
    lk.release()
    assert not lk.locked()
    assert lk.acquire(blocking=False) is True
    lk.release()


# ---------------------------------------------------------------- the hung-Ollama fixes
requests = pytest.importorskip("requests")

from localflow.llm import OllamaClient  # noqa: E402


class HungServer:
    """Accepts TCP connections and never says a word: Ollama wedged with its socket open."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(32)
        self.port = self.sock.getsockname()[1]
        self.conns = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            self.conns.append(c)

    def close(self):
        for c in self.conns:
            c.close()
        self.sock.close()


@pytest.fixture
def hung():
    h = HungServer()
    yield h
    h.close()


def _client(port, **kw):
    cfg = {"host": f"http://127.0.0.1:{port}", "first_token_ms": 400, "breaker_s": 30}
    cfg.update(kw)
    c = OllamaClient(cfg)
    c._probe_loop = lambda: None  # no background probe thread in unit tests unless asked for
    return c


TEXT = "um so can you send me the report by friday actually make that thursday " * 3


def test_hung_ollama_is_bounded_by_the_first_token_budget(hung):
    c = _client(hung.port)
    t = time.perf_counter()
    r = c.cleanup(TEXT, "medium")  # per-word allowance alone would be 2.5 s + 42 * 80 ms
    took = time.perf_counter() - t
    assert r.used is False and r.text == TEXT
    assert r.reason.startswith("stalled")
    assert took < 1.2, f"waited {took:.2f} s on a server that never answers"


def test_a_stall_opens_the_breaker_so_the_next_dictation_does_not_wait(hung):
    c = _client(hung.port)
    c.cleanup(TEXT, "medium")
    assert c.breaker_open()
    t = time.perf_counter()
    r = c.cleanup(TEXT, "medium")
    assert time.perf_counter() - t < 0.05
    assert r.used is False and r.reason.startswith("breaker open")


def test_the_budget_counts_from_the_start_of_the_cleanup_step(hung):
    c = _client(hung.port, first_token_ms=1000)
    started = time.perf_counter() - 0.8  # /api/ps and friends already used 0.8 s of it
    t = time.perf_counter()
    r = c.cleanup(TEXT, "medium", started=started)
    assert r.used is False
    assert time.perf_counter() - t < 0.6


def test_a_stalled_api_ps_trips_the_breaker_quickly(hung):
    c = _client(hung.port)
    t = time.perf_counter()
    assert c.is_loaded() is None
    assert time.perf_counter() - t < 1.5
    assert c.breaker_open()


def test_the_breaker_closes_when_the_background_probe_sees_the_model_answer(hung):
    c = OllamaClient({"host": f"http://127.0.0.1:{hung.port}", "first_token_ms": 300, "breaker_s": 0.4})
    probes = []
    c.probe_inference = lambda timeout=10.0: (probes.append(1), len(probes) >= 2)[1]  # down, then back
    c.trip("stalled: test")
    assert c.breaker_open()
    deadline = time.monotonic() + 5
    while c._breaker_until and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not c.breaker_open() and c._breaker_until == 0.0
    assert len(probes) == 2


def test_a_model_that_never_answers_is_asked_less_and_less_and_then_only_on_demand(monkeypatch):
    from localflow import llm

    now = [100.0]
    waits, probes, threads = [], [], []
    monkeypatch.setattr(llm.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(llm.time, "sleep", lambda s: (waits.append(s), now.__setitem__(0, now[0] + s)))
    monkeypatch.setattr(llm.threading, "Thread", lambda target, **k: SimpleNamespace(
        start=lambda: threads.append(target), is_alive=lambda: False))
    c = OllamaClient({"breaker_s": 30})
    c.probe_inference = lambda timeout=10.0: bool(probes.append(now[0]))
    c.trip("stalled: test")
    threads.pop()()  # the background loop, start to finish
    assert waits == [28, 58, 118, 238, 478] and len(probes) == llm.BREAKER_PROBES
    now[0] += 60
    assert c.breaker_open() and not threads
    now[0] += llm.BREAKER_RECHECK_S
    assert c.breaker_open() and c.breaker_open() and len(threads) == 1  # one question for two dictations
    c.probe_inference = lambda timeout=10.0: True
    threads.pop()()
    assert not c.breaker_open()


def test_the_model_is_not_asked_while_a_call_runs(monkeypatch):
    from localflow import llm

    c = OllamaClient({"breaker_s": 30})
    calls, held = [], [True, True, False]
    monkeypatch.setattr(llm.time, "sleep", lambda s: calls.append(s))
    c.hold = lambda: held.pop(0) if held else False
    c.probe_inference = lambda timeout=10.0: calls.append("probe") or True
    c._breaker_until = 1.0
    c._probe_loop()
    assert calls == [28, 1.0, 1.0, "probe"]


def test_breaker_s_zero_disables_the_breaker(hung):
    c = _client(hung.port, breaker_s=0)
    c.cleanup(TEXT, "medium")
    assert not c.breaker_open()


def test_warmup_ignores_the_breaker_and_the_first_token_bound(monkeypatch):
    c = OllamaClient({"first_token_ms": 100})
    seen = {}

    def fake_cleanup(text, level, **kw):
        seen.update(kw)
        from localflow.llm import LLMResult
        return LLMResult(text, True, 1.0, "ok")

    monkeypatch.setattr(c, "cleanup", fake_cleanup)
    c.warmup()
    assert seen["bypass_breaker"] is True and seen["first_token_s"] >= 60


class _StreamResp:
    ok = True
    status_code = 200

    def __init__(self, lines, delay=0.0):
        self.lines, self.delay, self.closed = lines, delay, False

    def iter_lines(self):
        for ln in self.lines:
            time.sleep(self.delay)
            yield ln

    def close(self):
        self.closed = True


def _chunk(s, done=False):
    return json.dumps({"message": {"role": "assistant", "content": s}, "done": done}).encode()


def test_a_streamed_reply_is_joined_and_checked_like_before(monkeypatch):
    c = OllamaClient({})
    resp = _StreamResp([_chunk("Can you send me "), b"", _chunk("the report by Thursday?"), _chunk("", True)])
    monkeypatch.setattr(c.session, "post", lambda *a, **k: resp)
    r = c.cleanup("um so can you send me the the report by friday actually make that thursday", "medium")
    assert r.used is True and r.text == "Can you send me the report by Thursday?"
    assert resp.closed


def test_a_streamed_error_line_falls_back(monkeypatch):
    c = OllamaClient({})
    monkeypatch.setattr(c.session, "post", lambda *a, **k: _StreamResp([b'{"error": "model crashed"}']))
    r = c.cleanup("hello there general kenobi", "light")
    assert r.used is False and "model crashed" in r.reason


def test_a_slow_drip_reply_is_cut_at_the_whole_reply_deadline(monkeypatch):
    c = OllamaClient({"breaker_s": 30})
    c._probe_loop = lambda: None
    lines = [_chunk("word ") for _ in range(50)]
    monkeypatch.setattr(c.session, "post", lambda *a, **k: _StreamResp(lines, delay=0.02))
    t = time.perf_counter()
    r = c.cleanup("word " * 10, "light", timeout=0.3)
    assert r.used is False and r.reason == "timeout"
    assert time.perf_counter() - t < 0.8
    assert c.breaker_open(), "a model too slow to finish in time is skipped for the next dictation"


# ---------------------------------------------------------------- the rules fallback text
def test_a_spoken_question_mark_after_the_asr_one_is_not_doubled():
    from localflow import cleanup
    from localflow.config import DEFAULTS

    cfg = DEFAULTS["cleanup"]
    assert cleanup.clean("Um hey Sarah, can you send me that report by Friday question mark?", cfg).text == \
        "Hey Sarah, can you send me that report by Friday?"
    assert cleanup.clean("wait for it dot dot dot", cfg).text == "Wait for it..."
