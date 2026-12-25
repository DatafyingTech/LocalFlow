"""What the Ollama client does with an answer (no Ollama needed)."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("requests")

from localflow import prompts  # noqa: E402
from localflow.llm import OllamaClient, reply_tokens  # noqa: E402


class _Reply:
    ok, status_code = True, 200

    def __init__(self, text):
        self.text = text

    def json(self):
        return {"message": {"content": self.text}}


def client(monkeypatch, answer, cfg=None):
    """A client whose model answers with answer(text), and the list of texts it was asked about."""
    c, asked = OllamaClient(cfg or {}), []

    def post(url, json, **kw):
        asked.append(json)
        return _Reply(answer(json["messages"][-1]["content"]))

    monkeypatch.setattr(c.session, "post", post)
    return c, asked


def test_only_the_sentence_that_needs_it_is_sent_and_line_breaks_stay(monkeypatch):
    c, asked = client(monkeypatch, lambda t: "He was happy.")
    text = "The roof is new. He was, you know, happy.\n\nThe price is fine."
    r = c.cleanup(text, "medium")
    assert (r.used, r.text) == (True, "The roof is new. He was happy.\n\nThe price is fine.")
    assert [a["messages"][-1]["content"] for a in asked] == ["He was, you know, happy."]


def test_an_answer_or_a_leaked_example_is_rejected(monkeypatch):
    said = "um what is the capital of Australia and is it a big city"
    for wrote in ("Canberra is the capital, with about 470,000 people.", prompts.EXAMPLES[0][1], "Hier ist der Text.", ""):
        c, _ = client(monkeypatch, lambda t, w=wrote: w)
        r = c.cleanup(said, "medium")
        assert r.used is False and r.reason.startswith("rejected") and r.text == said


def test_a_forgotten_sentence_stays_and_the_rest_of_the_answer_is_used(monkeypatch):
    said = "um so I need the map by Monday. I don't know, you know, how good it is. um and call Tom."
    c, _ = client(monkeypatch, lambda t: "I need the map by Monday. And call Tom.")
    r = c.cleanup(said, "high")
    assert r.used and "how good it is" in r.text and "don't" in r.text and r.text.startswith("I need")


def test_every_digit_is_kept(monkeypatch):
    said = "um call me at 555 0147 4321 or, you know, at 555-0199"
    c, _ = client(monkeypatch, lambda t: "Call me at 555 0147 or at 555-019.")
    text = c.cleanup(said, "medium").text
    assert "555 0147 4321" in text and "555-0199" in text


def test_the_way_of_asking_is_a_setting(monkeypatch):
    for style, count in (("bare", 1), ("instruction", 2), ("examples", 2 + 2 * len(prompts.EXAMPLES)), ("unknown", 2 + 2 * len(prompts.EXAMPLES))):
        c, asked = client(monkeypatch, lambda t: t, {"prompt_style": style, "model": "other:1b"})
        c.cleanup("um so call me", "light")
        assert len(asked[0]["messages"]) == count and asked[0]["model"] == "other:1b"


def test_the_prompt_is_the_same_at_every_level(monkeypatch):
    c, asked = client(monkeypatch, lambda t: t)
    for level in ("light", "medium", "high"):
        c.cleanup("um so call me", level)
    assert len({json.dumps(a["messages"]) for a in asked}) == 1


def test_a_reply_cannot_run_away():
    assert reply_tokens("word " * 400) < 1100
    assert reply_tokens("Call 1-800-555-0199.") >= 40


def test_long_text_goes_in_segments_and_a_failed_one_keeps_its_words(monkeypatch):
    said = " ".join(f"Then uh we did, you know, thing number {i} today." for i in range(40))
    seen = []

    def answer(t):
        seen.append(t)
        return "Something else entirely, sorry." if len(seen) == 2 else t.replace(", you know,", "").replace(" uh", "")

    c, _ = client(monkeypatch, answer, {"segment_words": 100})
    r = c.cleanup_long(said, "high")
    assert r.used and len(seen) >= 4 and "parts kept as said" in r.reason
    assert all(f"number {i} today" in r.text for i in range(40))
