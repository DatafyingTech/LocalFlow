"""AI cleanup on a computer without an NVIDIA card: one timed trial decides, and "off" means off."""
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("requests")

from localflow.llm import LLMResult  # noqa: E402
from localflow.llmtrial import LlmTrial  # noqa: E402

FAST = LLMResult("text", True, 900.0, "ok")
SLOW = LLMResult("text", False, 1500.0, "stalled: no reply in 1500 ms")


class Client:
    host, model = "http://127.0.0.1:11434", "gemma3:4b"

    def __init__(self, *replies):
        self.replies, self.log = list(replies), []

    def warmup(self, level):
        self.log.append("load")

    def cleanup(self, text, level, bypass_breaker):
        self.log.append("time")
        return self.replies.pop(0)

    def unload(self):
        self.log.append("unload")


@pytest.fixture
def path(tmp_path, nvidia):
    nvidia(False)
    return tmp_path / "trial.json"


def run(trial, idle=lambda: True):
    return trial.run("light", idle, sleep=lambda s: None)


def test_a_fast_model_is_used_and_remembered(path):
    trial = LlmTrial({}, Client(FAST), path)
    assert trial.pending() and not trial.off()
    assert run(trial) == ""
    for t in (trial, LlmTrial({}, Client(), path)):
        assert not t.pending() and not t.off()


def test_a_slow_model_gets_a_second_chance_and_is_then_unloaded_and_remembered(path):
    client = Client(SLOW, SLOW)
    trial = LlmTrial({}, client, path)
    run(trial)
    assert client.log == ["load", "time", "load", "time", "unload"]
    for t in (trial, LlmTrial({}, Client(), path)):
        assert not t.pending() and "too slow" in t.off()
    passes = LlmTrial({}, Client(SLOW, FAST), path.with_name("other.json"))
    run(passes)
    assert not passes.off() and not passes.pending()


@pytest.mark.parametrize("change", [{"model": "gemma3:1b"}, {"host": "http://other:11434"}])
def test_another_model_or_host_is_tried_again(path, change):
    run(LlmTrial({}, Client(SLOW, SLOW), path))
    client = Client()
    for k, v in change.items():
        setattr(client, k, v)
    assert LlmTrial({}, client, path).pending()


def test_a_new_trial_version_runs_again(path, monkeypatch):
    run(LlmTrial({}, Client(SLOW, SLOW), path))
    monkeypatch.setattr("localflow.llmtrial.VERSION", 99)
    assert LlmTrial({}, Client(), path).pending()


@pytest.mark.parametrize("text", ["", "not json", "[]", "null", '{"fast": "yes"}'])
def test_a_damaged_result_file_means_another_trial(path, text):
    path.write_text(text)
    assert LlmTrial({}, Client(), path).pending()


def test_ollama_that_goes_away_decides_nothing(path):
    trial = LlmTrial({}, Client(LLMResult("", False, 1.0, "error ConnectTimeout")), path)
    assert run(trial) == "error ConnectTimeout"
    assert trial.pending() and not path.exists()


class Day(Client):
    """A client that notes when it is contacted, and a clock with dictations at `busy`: (from, to)."""

    def __init__(self, *replies, busy=(), dictate_during=0):
        super().__init__(*replies)
        self.now, self.busy, self.dictate_during, self.at = 0.0, list(busy), dictate_during, []

    def sleep(self, s): self.now += s
    def idle(self): return not any(a <= self.now < b for a, b in self.busy)

    def warmup(self, level):
        self.at.append(self.now)

    def cleanup(self, *a, **k):
        self.at.append(self.now)
        if self.dictate_during:
            self.dictate_during -= 1
            self.busy.append((self.now, self.now + 3))
        return self.replies.pop(0)


def test_nothing_is_contacted_until_nobody_has_dictated_for_30_seconds(path):
    day = Day(SLOW, FAST, busy=[(10, 12), (41, 43)])  # the second one ends the first wait a second early
    LlmTrial({}, day, path).run("light", day.idle, day.sleep)
    first, second = day.at[0], day.at[2]
    assert first == pytest.approx(73, abs=1) and second == pytest.approx(first + 30, abs=1)


def test_a_slow_answer_during_a_dictation_does_not_count_and_the_next_try_waits_again(path):
    day = Day(SLOW, SLOW, SLOW, FAST, dictate_during=2)
    trial = LlmTrial({}, day, path)
    trial.run("light", day.idle, day.sleep)
    assert not trial.off() and not trial.pending()
    assert day.at[0::2] == pytest.approx([30, 63, 96, 126], abs=1)


@pytest.mark.parametrize("value, off", [(True, False), ("on", False), (False, True), ("off", True), ("False", True)])
def test_the_setting_overrides_the_trial(path, nvidia, value, off):
    run(LlmTrial({}, Client(SLOW, SLOW), path))
    for card in (False, True):
        nvidia(card)
        trial = LlmTrial({"enabled": value}, Client(), path)
        assert bool(trial.off()) == off and not trial.pending()


def test_an_nvidia_card_needs_no_trial(path, nvidia):
    run(LlmTrial({}, Client(SLOW, SLOW), path))
    nvidia(True)
    assert not LlmTrial({}, Client(), path).off() and not LlmTrial({"enabled": "auto"}, Client(), path).pending()
