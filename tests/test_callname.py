"""Names for call transcripts, with made-up calls and a stand-in for Ollama."""
import json
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from localflow import callname

AFTERNOON = datetime(2026, 12, 23, 13, 5)


def call(text):
    return [("Me" if line.startswith("M") else "Caller", line[2:]) for line in text.split("|")]


@pytest.mark.parametrize("text, who", [
    ("C:Hi, this is Sandra from Lakeside Dental.|M:Hi Sandra, this is Alex.", "Sandra"),
    ("M:Good morning, Alex speaking.|C:Hey Alex, it's Marcus Webb over at Hill Street Auto.", "Marcus Webb"),
    ("M:Hey Priya, good, how are you?|C:Perfect, thanks Alex.", "Priya"),
    ("C:Hello, my name is Jo.|M:Hi Jo.|C:Jo Marsh, with an R.|C:Yes, this is Jo Marsh.", "Jo Marsh"),
    ("C:Yes, my name is Mr. Alvarez. I was charged twice.", "Mr. Alvarez"),
    ("C:Good afternoon, Dawn here from the county clerk's office.", "Dawn"),
    ("C:Yo, it's Tyler.|M:What's up man.", "Tyler"),
    ("C:Hi Alex, Hannah Reyes calling from Oak Dental.", "Hannah Reyes"),
    # nobody says who is calling
    ("C:Hey Alex, did you get my email?|M:Yes, it's Monday night then.", ""),
    ("C:Thank you Alex.|M:Hello There.|C:This is Microsoft support.", ""),
    ("M:Hello, this is Alex.|C:Hi. It's great to hear you.", ""),
])
def test_the_name_from_how_people_introduce_and_greet_each_other(text, who):
    assert callname.who_by_rules(call(text), "Me") == who


@pytest.mark.parametrize("text, model, who", [
    ("C:Hey Alex, it's about Saturday.", "Alex", ""),  # that is the owner of the phone
    ("C:Your Google listing is not verified.", "Google", ""),
    ("C:Are we still on for Saturday?", "Robert", ""),  # never said
    ("C:Are we still on for Saturday?", "Caller", ""),
    ("C:Hi, this is Sandra.|C:Reyes is my last name.", "Sandra Reyes", "Sandra Reyes"),
    ("C:Hi, this is Sandra.|M:Did Bob call you?", "Bob", "Sandra"),
    ("C:Bob again, sorry.", "Bob from Oak Dental", "Bob"),
])
def test_the_answer_of_the_model_is_checked(text, model, who):
    answer = {"caller": model, "company": "", "about": "Something"}
    assert callname.who_and_about(call(text), "Me", "Caller", answer)[0] == who


def test_a_company_stands_in_for_a_missing_name_and_short_calls_get_no_subject():
    answer = {"caller": "", "company": "Oak Dental", "about": "Appointment"}
    lines = call("C:Oak Dental, about your appointment tomorrow at two thirty in the afternoon, please come early.")
    assert callname.who_and_about(lines, "Me", "Caller", answer) == ("Oak Dental", "Appointment")
    assert callname.who_and_about(call("C:Can you hear me?|M:Yes."), "Me", "Caller", answer) == ("", "")


@pytest.mark.parametrize("hour, clock", [(0, "12.05 AM"), (9, "9.05 AM"), (12, "12.05 PM"), (13, "1.05 PM")])
def test_the_file_name(hour, clock):
    at = AFTERNOON.replace(hour=hour)
    assert callname.stem(at, "Pat Lee", "printer offline") == f"{clock} - Pat Lee - Printer offline - 2026-12-23"
    assert callname.stem(at) == f"{clock} - 2026-12-23"


def test_a_file_name_that_windows_accepts():
    name = callname.stem(AFTERNOON, 'A/B "C": <D>?', "x\\y | " + "very long subject " * 9 + "...")
    assert not set(name) & set('<>:"/\\|?*') and len(name) < 130 and callname.NAMED.fullmatch(name)
    assert callname.NAMED.fullmatch("2026-12-23 13-05 call (2)") and not callname.NAMED.fullmatch("shopping list")


# ---------------------------------------------------------------- the files
TEXT = """Call transcript
2026-12-23, 13:05 to 13:09 (4 min)

[13:05:01] Caller: Hi, this is Sandra from Lakeside Dental. Our printer at the front desk is offline.
[13:05:09] Me: Hi Sandra, let me take a look at it.
"""


@pytest.fixture
def ollama():
    """Answers like Ollama, after `delay` seconds."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            server.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            time.sleep(server.delay)
            data = json.dumps({"message": {"content": json.dumps(server.answer)}}).encode()
            try:
                self.send_response(server.code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.asked, server.delay, server.code = [], 0.0, 200
    server.answer = {"caller": "Sandra", "company": "Lakeside Dental", "about": "printer offline"}
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    server.client = SimpleNamespace(model="m", num_ctx=4096, host=f"http://127.0.0.1:{server.server_port}")
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def namer(tmp_path, ollama):
    made = callname.Namer("Me", "Caller", model=lambda: (ollama.client, 1800), busy=lambda: made.is_busy,
                          renamed=lambda old, new: made.moves.append((old.name, new.name)), quiet_s=0.1)
    made.is_busy, made.moves = False, []
    made.path = tmp_path / "2026-12-23 13-05 call.txt"
    made.path.write_text(TEXT, encoding="utf-8")
    made.names = lambda: sorted(p.name for p in tmp_path.iterdir())
    return made


def test_a_transcript_gets_its_name_at_once_and_its_subject_from_the_model(namer, ollama):
    namer.name(namer.path).join(5)
    assert namer.names() == ["1.05 PM - Sandra - Printer offline - 2026-12-23.txt"]
    assert [new for _, new in namer.moves] == ["1.05 PM - Sandra - 2026-12-23.txt", *namer.names()]
    assert ollama.asked[0]["options"]["num_ctx"] == 4096 and "front desk" in str(ollama.asked[0]["messages"])


def test_a_name_that_is_taken_gets_a_number(namer, tmp_path):
    (tmp_path / "1.05 PM - Sandra - Printer offline - 2026-12-23.txt").write_text("other")
    namer.name(namer.path).join(5)
    assert namer.names()[0] == "1.05 PM - Sandra - Printer offline - 2026-12-23 (2).txt"


@pytest.mark.parametrize("trouble", ["no model", "server error", "gone"])
def test_without_the_model_the_name_still_has_time_caller_and_date(namer, ollama, trouble):
    if trouble == "no model":
        namer._model = lambda: None
    elif trouble == "server error":
        ollama.code = 500
    else:
        ollama.client.host = "http://127.0.0.1:9"
    namer.name(namer.path).join(10)
    assert namer.names() == ["1.05 PM - Sandra - 2026-12-23.txt"]


def test_dictation_interrupts_the_model_and_the_name_comes_later(namer, ollama):
    ollama.delay = 1.0
    thread = namer.name(namer.path)
    while not ollama.asked:
        time.sleep(0.01)
    namer.is_busy = True
    began = time.monotonic()
    time.sleep(0.3)  # the connection is closed long before the answer would have come
    assert namer.names() == ["1.05 PM - Sandra - 2026-12-23.txt"] and time.monotonic() - began < 0.7
    ollama.delay, namer.is_busy = 0.0, False
    thread.join(10)
    assert len(ollama.asked) == 2 and "Printer offline" in namer.names()[0]


def test_a_transcript_that_is_to_be_opened_waits_only_a_moment_for_its_name(namer, ollama, monkeypatch):
    opened = []
    namer.name(namer.path, opened.append).join(5)
    assert [p.name for p in opened] == namer.names() == ["1.05 PM - Sandra - Printer offline - 2026-12-23.txt"]
    monkeypatch.setattr(callname, "OPEN_AFTER_S", 0.6)
    ollama.delay = 3.0
    namer.path.write_text(TEXT, encoding="utf-8")
    began = time.monotonic()
    namer.name(namer.path, opened.append).join(5)
    assert opened[1].name == "1.05 PM - Sandra - 2026-12-23.txt" and opened[1].exists() and time.monotonic() - began < 2


def test_a_slow_model_is_not_asked_when_the_transcript_opens(namer, ollama):
    namer._model = lambda: (ollama.client, 0)  # 0: unloaded right after, as on a computer where it is slow
    opened = []
    namer.name(namer.path, opened.append).join(5)
    assert opened[0].name == "1.05 PM - Sandra - 2026-12-23.txt" and not ollama.asked


def test_long_calls_are_shortened_for_the_model(ollama):
    lines = [("Caller", "word " * 50)] * 100 + [("Me", "The very last words.")]
    callname.ask(ollama.client, 0, lines, "Me", "Caller", lambda: False)
    sent = ollama.asked[0]["messages"][1]["content"]
    assert len(sent.split()) < 1500 and sent.endswith("The very last words.")
