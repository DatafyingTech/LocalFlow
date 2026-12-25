"""Setting up the model for call notes and asking it, with small files from a server in this process and a
stand-in for the program of llama.cpp."""
import hashlib
import io
import json
import logging
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from localflow import callname, config, notesmodel
from localflow.notesmodel import Cancelled, Download, Problem, fetch

if sys.platform != "win32":
    pytest.skip("the model's program is started the Windows way", allow_module_level=True)

STAND_IN = '''
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
mode = sys.argv[2]
if mode == "ends":
    sys.exit(3)

class Handler(BaseHTTPRequestHandler):
    def _send(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send({"status": "ok"})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers["Authorization"] != "Bearer " + os.environ["LLAMA_API_KEY"]:
            return self._send({}, 401)
        if mode == "stalls":
            time.sleep(60)
        answer = {"empty": "", "good": "Three."}.get(mode, "Hi!")
        self.send_response(200)
        self.end_headers()
        try:
            for piece in [*answer, *(["\\nproblem: It is slow."] * 5000 if mode == "loops" else [])]:
                self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}).encode() + b"\\n\\n")
            self.wfile.write(b'data: {"choices": []}\\n\\ndata: [DONE]\\n\\n')
        except OSError:
            pass

    def log_message(self, *args):
        pass

HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
'''


@pytest.fixture
def site():
    """Serves `files`. `cut`: ends an answer after so many bytes; `code`, `kind`: answer like a proxy."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            data = server.files[self.path.rsplit("/", 1)[1]]
            start = int((self.headers["Range"] or "bytes=0-")[6:-1])
            server.asked.append((self.path.rsplit("/", 1)[1], start))
            if server.code >= 400:
                self.send_response(server.code)
                self.end_headers()
                return
            self.send_response(206 if start else 200)
            self.send_header("Content-Type", server.kind)
            self.send_header("Content-Length", str(len(data) - start))
            self.end_headers()
            for at in range(start, len(data), 1 << 14):
                if server.cut and at - start >= server.cut:
                    self.connection.close()
                    return
                self.wfile.write(data[at:at + (1 << 14)])
                time.sleep(server.slow)

        def log_message(self, *args):
            pass

        def handle(self):
            try:
                super().handle()
            except OSError:
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.files, server.asked, server.code, server.kind, server.cut, server.slow = {}, [], 200, "application/zip", 0, 0.0
    server.handle_error = lambda *a: None
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def item(name, data):
        server.files[name] = data
        return Download(f"http://127.0.0.1:{server.server_port}/{name}", len(data), hashlib.sha256(data).hexdigest())

    server.item = item
    yield server
    server.shutdown()
    server.server_close()


def go(item, to, seen=None, stop=lambda: False):
    fetch(item, to, (seen if seen is not None else []).append, stop, sleep=lambda s: None)


# ---------------------------------------------------------------- downloads
def test_a_download_that_breaks_off_goes_on_where_it_stopped(site, tmp_path):
    data = bytes(range(256)) * 1024
    item, seen = site.item("w.gguf", data), []
    site.cut = 100_000
    go(item, tmp_path / "w.gguf", seen)
    assert (tmp_path / "w.gguf").read_bytes() == data and not (tmp_path / "w.gguf.part").exists()
    assert len(site.asked) == 3 and site.asked[1][1] > 0 and seen == sorted(seen) and seen[-1] == len(data)


def test_a_file_that_is_there_is_not_downloaded_again(site, tmp_path):
    item = site.item("w.gguf", b"weights")
    (tmp_path / "w.gguf").write_bytes(b"weights")
    go(item, tmp_path / "w.gguf")
    assert not site.asked


def test_a_download_with_other_content_is_refused(site, tmp_path):
    item = site.item("w.gguf", b"weights")
    site.files["w.gguf"] = b"malware"
    with pytest.raises(Problem, match="damaged"):
        go(item, tmp_path / "w.gguf")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("code, kind, says", [(403, "", "blocked"), (407, "", "blocked"), (200, "text/html", "blocked"), (404, "", "page cannot be reached")])
def test_a_proxy_or_a_missing_page(site, tmp_path, code, kind, says):
    site.code, site.kind = code, kind
    with pytest.raises(Problem, match=says):
        go(site.item("w.gguf", b"weights"), tmp_path / "w.gguf")


def test_no_internet(tmp_path, monkeypatch):
    monkeypatch.setattr(notesmodel, "WAITS", ())
    with pytest.raises(Problem, match="no internet"):
        go(Download("http://127.0.0.1:9/w.gguf", 5, ""), tmp_path / "w.gguf")


def test_a_full_disk(site, tmp_path, monkeypatch):
    def full(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(notesmodel, "_fetch_rest", full)
    with pytest.raises(Problem, match="free disk space"):
        go(site.item("w.gguf", b"weights"), tmp_path / "w.gguf")


def test_cancelling_keeps_what_is_there(site, tmp_path):
    site.slow = 0.01
    seen = []
    with pytest.raises(Cancelled):
        go(site.item("w.gguf", bytes(1 << 20)), tmp_path / "w.gguf", seen, stop=lambda: len(seen) > 2)
    assert 0 < (tmp_path / "w.gguf.part").stat().st_size < 1 << 20


# ---------------------------------------------------------------- the setup
@pytest.fixture
def setup(site, monkeypatch, tmp_path):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("llama/" + notesmodel.SERVER, "the program")
        z.writestr("llama/ggml.dll", "its library")
        z.writestr("llama/llama-bench.exe", "not needed")
    monkeypatch.setattr(notesmodel, "RUNTIME", site.item("llama.zip", archive.getvalue()))
    monkeypatch.setattr(notesmodel, "WEIGHTS", site.item("w.gguf", bytes(1 << 19)))
    monkeypatch.setattr(notesmodel, "WAITS", (0, 0))
    monkeypatch.setattr(notesmodel, "ROOM", 0)
    monkeypatch.setattr(notesmodel, "_free_memory_gb", lambda: 8.0)
    program = tmp_path / "stand_in.py"
    program.write_text(STAND_IN)
    monkeypatch.setattr(notesmodel, "_start", lambda port: [sys.executable, "-S", str(program), str(port), made.mode])
    results = []
    made = notesmodel.Setup(results.append)
    made.mode, made.results = "good", results

    def wait():
        until = time.monotonic() + 20
        while made.running:
            assert time.monotonic() < until
            time.sleep(0.01)
        made._thread.join(5)
        return results

    made.wait = wait
    yield made
    made.cancel(5)


def test_everything_is_downloaded_tried_and_then_ready(setup, site):
    assert not notesmodel.installed() and notesmodel.on_disk() == 0
    setup.start()
    setup.start()  # a second click
    assert setup.wait() == [""] and setup.problem == "" and setup.done == setup.total
    assert notesmodel.installed() and len(site.asked) == 2
    assert sorted(p.name for p in notesmodel.folder().iterdir()) == ["ready.json", "runtime", "w.gguf"]
    assert sorted(p.name for p in (notesmodel.folder() / "runtime").iterdir()) == ["ggml.dll", notesmodel.SERVER]
    assert notesmodel.NotesModel(config.DEFAULTS).ready
    assert notesmodel.remove() and not notesmodel.installed() and not notesmodel.folder().exists()


@pytest.mark.parametrize("mode", ["ends", "nonsense", "empty"])
def test_a_program_that_does_not_work_here_is_not_called_ready(setup, mode):
    setup.mode = mode
    setup.start()
    assert setup.wait() == [notesmodel.NO_START] and setup.problem and not notesmodel.installed()
    setup.mode = "good"
    setup.start()
    assert setup.wait()[-1] == "" and notesmodel.installed()


def test_a_program_that_the_company_forbids(setup, monkeypatch):
    def forbidden(*args, **kwargs):
        raise OSError(22, "blocked by group policy", None, 1260)

    monkeypatch.setattr(notesmodel.subprocess, "Popen", forbidden)
    setup.start()
    assert setup.wait() == [notesmodel.FORBIDDEN]


def test_too_little_disk_or_memory_is_said_before_anything_happens(setup, site, monkeypatch):
    monkeypatch.setattr(notesmodel, "ROOM", 10 ** 15)
    setup.start()
    assert "free disk space" in setup.wait()[0] and not site.asked
    monkeypatch.setattr(notesmodel, "ROOM", 0)
    monkeypatch.setattr(notesmodel, "_free_memory_gb", lambda: 0.5)
    setup.start()
    assert setup.wait()[1] == notesmodel.NO_MEMORY


def test_a_cancelled_setup_says_nothing_and_goes_on_later(setup, site):
    site.slow = 0.02
    setup.start()
    while setup.done < 100_000:
        time.sleep(0.005)
    setup.cancel()
    assert not setup.running
    site.slow = 0.0
    setup.start()
    assert setup.wait() == [""] and notesmodel.installed()
    assert site.asked[-1][0] == "w.gguf" and site.asked[-1][1] > 0


def test_another_version_of_the_model_is_set_up_again(setup, site, monkeypatch):
    setup.start()
    setup.wait()
    monkeypatch.setattr(notesmodel, "WEIGHTS", site.item("new.gguf", b"new weights"))
    assert not notesmodel.installed()
    setup.start()
    setup.wait()
    assert notesmodel.installed() and not (notesmodel.folder() / "w.gguf").exists()


# ---------------------------------------------------------------- asking
@pytest.fixture
def ready(setup):
    setup.start()
    setup.wait()
    return setup


def test_the_program_is_ended_when_the_answer_is_there(ready, monkeypatch):
    started, start = [], notesmodel.subprocess.Popen
    monkeypatch.setattr(notesmodel.subprocess, "Popen", lambda *a, **k: started.append(start(*a, **k)) or started[-1])
    with notesmodel.NotesModel(config.DEFAULTS)._asking(lambda: False) as ask:
        assert ask([{"role": "user", "content": "x"}], 5) == "Three."
        assert started[0].poll() is None
    assert started[0].poll() is not None


def test_somebody_who_dictates_does_not_wait_for_it(ready, monkeypatch):
    started, start = [], notesmodel.subprocess.Popen
    monkeypatch.setattr(notesmodel.subprocess, "Popen", lambda *a, **k: started.append(start(*a, **k)) or started[-1])
    ready.mode, busy = "stalls", threading.Event()
    threading.Timer(1.5, lambda: (busy.set(), began.append(time.monotonic()))).start()
    began = []
    with pytest.raises(callname.Interrupted), notesmodel._own_server(busy.is_set) as ask:
        ask([{"role": "user", "content": "x"}], 5)
    assert time.monotonic() - began[0] < 0.5 and started[0].poll() is not None


def test_the_program_ends_when_the_app_is_killed():
    import subprocess

    child = subprocess.Popen([sys.executable, "-S", "-c", "import time; time.sleep(60)"], creationflags=notesmodel.NO_WINDOW)
    try:
        notesmodel._end_with_us(child)()  # closing the handle is what Windows does when a process ends
        assert child.wait(5) is not None
    finally:
        child.kill()


@pytest.mark.parametrize("own, nvidia_card, in_ollama, uses", [
    (False, False, True, "gemma3:4b in Ollama"), (True, False, True, "w.gguf"), (True, True, True, "gemma3:4b in Ollama"),
    (True, True, False, "w.gguf")])
def test_which_model_is_used(setup, nvidia, monkeypatch, own, nvidia_card, in_ollama, uses):
    nvidia(nvidia_card)
    monkeypatch.setattr(notesmodel, "installed", lambda: own)
    monkeypatch.setattr(notesmodel, "GOOD_IN_OLLAMA", ("gemma3:4b",))
    monkeypatch.setattr(notesmodel, "_ollama_models", lambda host: ["llama3:8b", "gemma3:4b"] if in_ollama else ["llama3:8b"])
    model = notesmodel.NotesModel(config.DEFAULTS)
    model.refresh()
    assert model.ready and model.name == uses


@pytest.mark.parametrize("llm", [{"enabled": False}, {"host": "http://192.168.1.20:11434"}])
def test_calls_never_go_to_another_computer_or_to_an_ai_that_is_switched_off(monkeypatch, llm):
    monkeypatch.setattr(notesmodel, "GOOD_IN_OLLAMA", ("gemma3:4b",))
    monkeypatch.setattr(notesmodel, "_ollama_models", lambda host: ["gemma3:4b"])
    model = notesmodel.NotesModel(config._deep_merge(config.DEFAULTS, {"llm": llm}))
    model.refresh()
    assert not model.ready
    with pytest.raises(Problem), model._asking(lambda: False):
        pass


def test_an_answer_that_only_repeats_itself_is_cut_off(ready):
    ready.mode = "loops"
    with notesmodel._own_server(lambda: False) as ask:
        assert ask([{"role": "user", "content": "x"}], 5).count("slow") < 200


def test_ollama_is_asked_and_unloaded_again(monkeypatch, nvidia):
    sent = []

    def post(address, body, busy, timeout, headers=None, read=None):
        sent.append((address, body))
        return read([b'{"message": {"content": "Thr"}}\n', b'{"message": {"content": "ee."}, "done": true}\n'])

    monkeypatch.setattr(callname, "post", post)
    for card, level in ((False, "medium"), (True, "none"), (True, "medium")):
        nvidia(card)
        cfg = config._deep_merge(config.DEFAULTS, {"cleanup": {"level": level}})
        assert notesmodel.NotesModel(cfg)._ollama("gemma3:4b", lambda: False)([], 5) == "Three."
    assert [body["keep_alive"] for _, body in sent] == [0, 0, config.DEFAULTS["llm"]["keep_alive"]]
    assert sent[0][0] == "http://127.0.0.1:11434/api/chat" and sent[0][1]["options"]["num_ctx"] == notesmodel.CONTEXT


def test_no_call_text_in_the_log(ready, caplog):
    caplog.set_level(logging.DEBUG)
    with notesmodel._own_server(lambda: False) as ask:
        ask([{"role": "user", "content": "Sandra said"}], 5)
    assert "Sandra" not in caplog.text


def test_a_file_that_is_still_being_read_is_waited_for(tmp_path, monkeypatch):
    """A virus scanner opens every new file for a moment."""
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("llama/" + notesmodel.SERVER, "the program")
    real, tries = notesmodel.os.replace, []

    def busy_twice(a, b):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError(13, "in use")
        real(a, b)

    monkeypatch.setattr(notesmodel.os, "replace", busy_twice)
    monkeypatch.setattr(notesmodel.time, "sleep", lambda s: None)
    notesmodel._unpack(archive, tmp_path / "runtime")
    assert len(tries) == 3 and (tmp_path / "runtime" / notesmodel.SERVER).read_text() == "the program"
