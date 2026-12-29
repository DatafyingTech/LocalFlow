"""Whole calls with fake devices, a fake clock and a fake engine."""
import datetime as dt
import logging
import threading
import time

import pytest

np = pytest.importorskip("numpy")

from localflow import call as call_mod  # noqa: E402
from localflow import callname, callnotes, calltranscript, config  # noqa: E402
from localflow.callaudio import RATE, energy_detector  # noqa: E402
from localflow.notes_draft import Draft  # noqa: E402

# the fake engine knows who said what by how loud it is
TEXTS = {0.05: "Hi, this is Ann.", 0.1: "Hello Ann.", 0.15: "Can you hear me?", 0.2: "Yes, clearly."}


class Engine:
    own_thread = False

    def __init__(self):
        self.gate = threading.Event()
        self.gate.set()
        self.fail = 0

    def prepare(self): pass
    def ready(self): return True
    def dictation_waiting(self): return False
    def dictating(self): return False
    def key_held(self): return False
    def partial(self, seg_id, audio): return self._text(audio)

    def final(self, seg_id, audio):
        self.gate.wait(20)
        if self.fail:
            self.fail -= 1
            raise RuntimeError("engine")
        return self._text(audio)

    def _text(self, audio):
        level = np.percentile(np.abs(audio), 98) / 2.33
        return TEXTS[min(TEXTS, key=lambda k: abs(k - level))]


class Captions:
    visible = True

    def __init__(self):
        self.rows, self.messages, self.states, self.order = {}, [], [], []

    def begin(self): self.rows.clear()
    def show(self, seg_id, kind, t0, text, live): self.rows[seg_id] = (kind, t0, text, live)
    def remove(self, seg_id): self.rows.pop(seg_id, None)
    def status(self, text, seconds, levels):
        self.states.append(text)
        self.order.append("status")

    def finishing(self): self.order.append("finishing")
    def unsaved(self): self.order.append("unsaved")
    def saved(self, has_file, message): self.messages.append((has_file, message))
    def toggle(self): self.visible = not self.visible
    def hide(self): self.visible = False
    def reveal(self): self.visible = True


class Tape:
    """Plays prepared audio; every read moves the clock on. Speakers send nothing while silent."""

    has_mic, opened = True, 2

    def __init__(self, clock, me, caller, on_end, sleeps=()):
        self.clock, self.tracks = clock, {"mic": ("me", me), "out1": ("caller", caller)}
        self.start, self.on_end, self.sleeps = clock.now, on_end, list(sleeps)
        self.lose, self.reopened, self.closed = {}, 0, False

    def read(self, step=0.05):
        a = self.clock.now - self.start
        if self.sleeps and a >= self.sleeps[0][0]:
            self.clock.now += self.sleeps.pop(0)[1]
            a = self.clock.now - self.start
        self.clock.now += step
        out = []
        for sid, (kind, audio) in self.tracks.items():
            x = audio[round(a * RATE) : round((a + step) * RATE)]
            if sid in self.lose and a >= self.lose[sid]:
                del self.lose[sid]
                out.append((kind, sid, None))
            elif x.size and (kind == "me" or x.any()):
                out.append((kind, sid, [((self.start + a) * 1e7, 0, x)]))
        if a * RATE > max(t[1].size for t in self.tracks.values()):
            self.on_end()
        return out

    def reopen(self): self.reopened += 1
    def close(self): self.closed = True


class NotesModel:
    """`gate`: the model is still writing. It gives way as soon as somebody needs the computer."""

    def __init__(self):
        self.ready, self.asked, self.draft = True, 0, Draft(["Answered a question."], "", "", [])
        self.gate = threading.Event()
        self.gate.set()

    def refresh(self): pass

    def write(self, lines, me, busy):
        self.asked += 1
        while not self.gate.wait(0.01):
            if busy():
                raise callname.Interrupted
        return self.draft


class Clock:
    now = 5000.0

    def __call__(self):
        return self.now


def track(seconds, *said, seed=0):
    """`said`: (start, length, level)."""
    rng = np.random.default_rng(seed)
    x = np.zeros(int(seconds * RATE), np.float32)
    for start, length, level in said:
        n = int(length * RATE)
        x[int(start * RATE) :][:n] = rng.normal(0, level, n)
    return x


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(call_mod, "POLL_S", 0)
    monkeypatch.setattr(call_mod, "SAVE_RETRY_S", 0.05)
    monkeypatch.setattr(callnotes, "MIN_WORDS", 5)

    class Rig:
        cfg = config._deep_merge(config.DEFAULTS, {"call": {"folder": str(tmp_path), "name_files": False, "open_when_done": False, "notes": "always"},
                                              "debug": True})
        clock, engine, captions = Clock(), Engine(), Captions()
        notes, active, opened, tapes = [], [], [], []

        def __init__(self):
            self.model = NotesModel()
            self.model.ready = False
            self.manager = self.new_manager()
            self.manager._notes._quiet_s = 0.1

        def new_manager(self):
            return call_mod.CallManager(
                self.cfg, self.engine, captions=self.captions, notify=self.notes.append, on_active=self.active.append,
                devices=lambda: self.tapes[-1], open_file=self.opened.append, detector=lambda: energy_detector,
                clock=self.clock, notes_model=self.model)

        def play(self, me, caller, wait=True, ends=True, **kw):
            self.tapes.append(Tape(self.clock, me, caller, self.manager.stop if ends else lambda: None, **kw))
            self.manager.start()
            if wait:
                self.wait()
            return self.tapes[-1]

        def wait(self, done=lambda m: not m.busy):
            deadline = time.time() + 20
            while not done(self.manager):
                assert time.time() < deadline, "the call did not finish"
                time.sleep(0.01)

        def text(self):
            return "\n".join(f.read_text(encoding="utf-8") for f in sorted(tmp_path.glob("*.txt")))

    Rig.notes, Rig.active, Rig.opened, Rig.tapes = [], [], [], []
    return Rig()


CALLER = [(1, 2, 0.05), (6, 2, 0.15)]
ME = [(3.5, 1.5, 0.1), (9, 1.5, 0.2)]


def test_a_two_sided_call_becomes_a_transcript(rig, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    tape = rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    lines = [ln.split("] ", 1)[1] for ln in rig.text().splitlines()[3:]]
    assert lines == ["Caller: Hi, this is Ann.", "Me: Hello Ann.", "Caller: Can you hear me?", "Me: Yes, clearly."]
    assert [r[2] for r in sorted(rig.captions.rows.values(), key=lambda r: r[1])] == list(TEXTS.values())
    deadline = time.time() + 5
    while not rig.captions.messages and time.time() < deadline:  # it comes a moment after the file
        time.sleep(0.01)
    assert rig.captions.messages == [(True, "Saved")] and rig.active == [True, False] and tape.closed
    rig.manager.open_last()
    assert rig.opened == [str(next(tmp_path.glob("*.txt")))]
    # call text stays out of the log, with debug on too, and out of the notifications
    assert "4 segments" in caplog.text and not any(t in caplog.text + str(rig.notes) for t in TEXTS.values())


def test_the_transcript_is_named_after_the_caller_and_still_opens(rig, tmp_path):
    rig.cfg["call"]["name_files"] = True
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    deadline = time.time() + 5
    while " - Ann - " not in rig.manager.last_transcript.name and time.time() < deadline:
        time.sleep(0.01)
    rig.manager.open_last()
    assert rig.opened == [str(p) for p in tmp_path.iterdir()] and " - Ann - " in rig.opened[0]
    assert calltranscript.latest([tmp_path]) == rig.manager.last_transcript


@pytest.mark.parametrize("named", [False, True])
def test_after_a_call_the_captions_go_and_the_transcript_opens(rig, tmp_path, named):
    rig.cfg["call"].update(open_when_done=True, name_files=named)
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    deadline = time.time() + 5
    while not rig.opened and time.time() < deadline:
        time.sleep(0.01)
    time.sleep(0.05)
    assert rig.opened == [str(p) for p in tmp_path.iterdir()] and (" - Ann - " in rig.opened[0]) == named
    assert not rig.captions.visible and not rig.captions.messages and not rig.notes


def test_nothing_opens_while_somebody_dictates_or_when_the_app_closes(rig):
    rig.cfg["call"].update(open_when_done=True)
    busy = [True]
    rig.manager._needed = lambda: busy[0]
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    time.sleep(0.4)
    assert not rig.opened
    busy[0] = False
    deadline = time.time() + 5
    while not rig.opened and time.time() < deadline:
        time.sleep(0.01)
    assert len(rig.opened) == 1
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False, ends=False)
    rig.manager.shutdown()
    time.sleep(0.3)
    assert len(rig.opened) == 1


def until(done, seconds=8):
    deadline = time.time() + seconds
    while not done():
        assert time.time() < deadline, "it did not happen"
        time.sleep(0.01)


@pytest.mark.parametrize("named", [False, True])
def test_the_notes_open_after_the_transcript_and_have_its_name(rig, tmp_path, named):
    rig.model.ready = True
    rig.cfg["call"].update(open_when_done=True, name_files=named)
    assert rig.manager.notes_state == ""
    rig.model.gate.clear()
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    until(lambda: rig.model.asked)
    assert rig.manager.notes_state == "writing" and len(rig.opened) == 1
    rig.model.gate.set()
    until(lambda: len(rig.opened) == 2)
    transcript, notes = rig.opened
    assert notes == transcript[:-4] + " - notes.txt" and (" - Ann - " in notes) == named
    assert rig.manager.notes_state == "there" and str(rig.manager.last_notes) == notes
    assert calltranscript.latest([tmp_path]) == rig.manager.last_transcript  # not the notes
    again = rig.new_manager()
    again.recover()
    assert again.last_notes == rig.manager.last_notes and rig.model.asked == 1


@pytest.mark.parametrize("change", [{"notes": "click"}, {}])
def test_notes_that_are_off_or_not_set_up_are_only_written_when_asked_for(rig, change):
    rig.model.ready = bool(change)
    rig.cfg["call"].update(open_when_done=False, **change)
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    until(lambda: not rig.manager._unnamed)
    time.sleep(0.2)
    assert not rig.model.asked and rig.manager.notes_state == "missing" and not rig.notes and not rig.opened
    rig.manager.write_notes()
    until(lambda: rig.opened)
    assert rig.manager.notes_state == "there"


def test_a_transcript_that_is_not_open_gets_its_subject_from_the_notes(rig):
    rig.model.ready, rig.model.draft = True, Draft(["Caller reported that the printer was offline."], "", "", [])
    rig.cfg["call"].update(name_files=True, open_when_done=False)
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    until(lambda: rig.opened)
    assert " - Ann - Printer was offline - " in rig.opened[0] and rig.opened[0].endswith(" - notes.txt")
    assert str(rig.manager.last_transcript) == rig.opened[0].replace(" - notes.txt", ".txt") and rig.manager.last_transcript.exists()
    rig.cfg["call"].update(open_when_done=True)
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    until(lambda: len(rig.opened) == 3)
    assert "offline" not in rig.opened[1] and rig.opened[2] == rig.opened[1].replace(".txt", " - notes.txt")  # it is open


def test_the_parts_of_the_notes_can_be_copied(rig, monkeypatch):
    copied = []
    monkeypatch.setattr(call_mod.pyperclip, "copy", copied.append)
    rig.model.ready, rig.model.draft = True, Draft(["Answered a question."], "Ann", "Your question was answered.", [])
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    until(lambda: rig.manager.last_notes)
    assert rig.manager.has_email
    rig.manager.copy_notes()
    rig.manager.copy_notes(email=True)
    assert copied == ["- Answered a question.", "Hi Ann,\n\nYour question was answered.\n\nThank you,"]
    rig.manager.last_notes.unlink()
    rig.manager.copy_notes()
    assert len(copied) == 2 and "no such part" in rig.notes[-1]


def test_notes_do_not_open_during_dictation_and_never_twice(rig):
    rig.model.ready = True
    busy = [False]
    rig.manager._needed = lambda: busy[0]
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.model.gate.clear()
    until(lambda: rig.model.asked)
    busy[0] = True
    rig.model.gate.set()
    until(lambda: rig.manager.last_notes)
    time.sleep(0.3)
    assert not rig.opened
    rig.manager.open_last_notes()  # somebody was faster
    busy[0] = False
    time.sleep(0.4)
    assert rig.opened == [str(rig.manager.last_notes)]


def test_the_next_call_interrupts_the_notes_and_gets_its_own(rig, tmp_path):
    rig.model.ready = True
    rig.model.gate.clear()
    rig.cfg["call"]["auto_stop_min"] = 0  # the fake clock runs fast
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    until(lambda: rig.model.asked)
    first = rig.manager.last_transcript
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False, ends=False)
    time.sleep(0.2)
    rig.model.gate.set()
    time.sleep(0.4)
    assert callnotes.find(first) is None and not rig.opened
    rig.manager.stop()
    until(lambda: len(rig.opened) == 2)
    assert callnotes.find(first) and callnotes.find(rig.manager.last_transcript) == rig.manager.last_notes
    assert rig.manager.last_transcript != first


def test_notes_that_failed_are_told_once_and_can_be_asked_for_again(rig):
    rig.model.ready, rig.model.draft = True, None
    for _ in range(2):
        rig.play(track(12, *ME, seed=1), track(12, *CALLER))
        until(lambda: rig.manager.notes_state == "missing" and not rig.manager._unnamed)
    assert rig.notes == [callnotes.FAILED]
    rig.manager.write_notes()
    until(lambda: len(rig.notes) == 2)
    rig.model.draft = Draft(["Answered a question."], "", "", [])
    rig.manager.write_notes()
    until(lambda: rig.opened)


def test_notes_asked_for_while_the_transcript_gets_its_name(rig, tmp_path):
    rig.model.ready = True
    rig.cfg["call"].update(notes="click", name_files=True, open_when_done=True)
    dictating = [True]  # so the transcript does not open yet
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.manager._needed = lambda: dictating[0]
    until(lambda: rig.manager._unnamed)
    first = next(iter(rig.manager._unnamed))
    rig.manager.write_notes()
    assert rig.manager.notes_state == "writing"
    until(lambda: " - Ann - " in rig.manager.last_transcript.name)
    dictating[0] = False
    until(lambda: len(rig.opened) == 2)
    assert rig.opened[1] == rig.opened[0][:-4] + " - notes.txt"
    rig.manager.last_notes.unlink()
    rig.manager.write_notes(first)  # by the name it had when the setup of the model began
    until(lambda: rig.model.asked == 2 and len(rig.opened) == 3)


def test_closing_the_app_does_not_wait_for_the_notes(rig, tmp_path):
    rig.model.ready = True
    rig.model.gate.clear()
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    until(lambda: rig.model.asked)
    began = time.time()
    rig.manager.shutdown()
    assert time.time() - began < 1 and not rig.notes and not rig.opened and len(list(tmp_path.iterdir())) == 1


def test_notes_and_transcripts_that_were_deleted(rig):
    rig.model.ready = True
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    until(lambda: rig.manager.last_notes and rig.opened)
    rig.manager.last_notes.unlink()
    rig.manager.open_last_notes()
    assert "no notes" in rig.notes[-1] and rig.manager.notes_state == "missing" and len(rig.opened) == 1
    rig.manager.last_transcript.unlink()
    rig.manager.write_notes()
    assert "not there any more" in rig.notes[-1]


def test_a_recovered_call_gets_notes_but_opens_nothing(rig, tmp_path):
    cut_off = calltranscript.Transcript([tmp_path], "Me", "Caller", dt.datetime(2026, 12, 22, 14, 3))
    cut_off.line("me", "mic-1", 1.0, 2.0, "Hello Ann, how are you doing today?")
    cut_off._close_file()
    rig.model.ready = True
    rig.manager.recover()
    until(lambda: rig.manager.last_notes)
    time.sleep(0.2)
    assert not rig.opened


def test_a_silent_call_says_so_with_the_captions_gone(rig):
    rig.cfg["call"].update(open_when_done=True)
    rig.play(track(4), track(4))
    assert not rig.opened and "No speech" in rig.notes[-1]


def test_it_words_and_the_own_dictionary_are_right_in_a_transcript(rig, monkeypatch):
    rig.cfg["cleanup"]["dictionary"] = {"Ann": "Anne"}
    monkeypatch.setitem(TEXTS, 0.15, "Can you merge my poll request on GitHub?")
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    assert "Can you merge my pull request on GitHub?" in rig.text() and "Hello Anne." in rig.text()


def test_echo_in_the_microphone_is_dropped(rig):
    voice = track(12, *CALLER) * np.repeat(np.random.default_rng(3).uniform(0.2, 1, 120), RATE // 10).astype(np.float32)
    mic = np.concatenate([np.zeros(1600, np.float32), voice])[: voice.size] * 0.3 + track(12, (9.5, 1.5, 0.2), seed=1)
    heard = {f"{src}-{n}": text for src in ("out1", "mic") for n, text in ((1, "Hi, this is Ann."), (2, "Can you hear me?"))}
    rig.engine.final = lambda seg_id, audio: heard.get(seg_id) or rig.engine._text(audio)
    rig.play(mic, voice)
    assert rig.text().count("Me:") == 1 and "Me: Yes, clearly." in rig.text()


def test_words_said_over_the_callers_echo_are_kept(rig):
    voice = track(12, *CALLER) * np.repeat(np.random.default_rng(3).uniform(0.2, 1, 120), RATE // 10).astype(np.float32)
    mic = np.concatenate([np.zeros(1600, np.float32), voice])[: voice.size] * 0.3
    texts = {"out1-1": "Send me the invoice.", "out1-2": "By Friday if you can.",
             "mic-1": "Send me the invoice.", "mic-2": "By Friday Yes, that is fine. if you can."}
    rig.engine.final = lambda seg_id, audio: texts[seg_id]
    rig.play(mic, voice)
    assert [ln.split("] ", 1)[1] for ln in rig.text().splitlines()[3:]] == [
        "Caller: Send me the invoice.", "Me: Yes, that is fine.", "Caller: By Friday if you can."]


def test_echo_waits_for_the_callers_words(rig):
    """The speakers send nothing while silent, so the microphone's copy of a phrase ends first."""
    voice = track(12, *CALLER) * np.repeat(np.random.default_rng(3).uniform(0.2, 1, 120), RATE // 10).astype(np.float32)
    order = []
    rig.engine.final = lambda seg_id, audio: order.append(seg_id) or "Some words were said."
    rig.play(np.concatenate([np.zeros(1600, np.float32), voice])[: voice.size] * 0.3, voice)
    assert order == ["out1-1", "mic-1", "out1-2", "mic-2"] and "Me:" not in rig.text()


def test_echo_that_was_not_decoded_is_not_reported_as_lost(rig):
    voice = track(12, *CALLER) * np.repeat(np.random.default_rng(3).uniform(0.2, 1, 120), RATE // 10).astype(np.float32)
    rig.engine.gate.clear()
    rig.play(np.concatenate([np.zeros(1600, np.float32), voice])[: voice.size] * 0.3, voice, wait=False)
    rig.wait(lambda m: not m.active)
    rig.manager.shutdown(timeout=0.2)
    rig.engine.gate.set()
    assert "(Caller)" in rig.text() and "(Me)" not in rig.text()


def test_a_lost_device_ends_its_phrase_and_the_call_goes_on(rig):
    rig.tapes.append(None)
    tape = Tape(rig.clock, track(12, *ME, seed=1), track(12, *CALLER), rig.manager.stop)
    tape.lose = {"out1": 2.0}
    rig.tapes.append(tape)
    rig.manager.start()
    rig.wait()
    assert "Can you hear me?" in rig.text() and "Yes, clearly." in rig.text()


def test_a_short_sleep_is_noted_and_the_call_goes_on(rig):
    tape = rig.play(track(100, *ME, (80, 1.5, 0.1), seed=1), track(100, *CALLER), sleeps=[(12, 60)])
    assert tape.reopened == 1
    assert "(Computer was asleep for 1 min)" in rig.text() and rig.text().count("Hello Ann.") == 2


def test_a_long_sleep_ends_the_call(rig):
    rig.play(track(900, *ME, (800, 1.5, 0.1), seed=1), track(900, *CALLER), sleeps=[(12, 600)])
    assert rig.text().count("Hello Ann.") == 1 and "(12 s)" in rig.text()
    assert "sleep" in rig.notes[0]


def test_a_forgotten_call_stops_by_itself_but_not_during_hold_music(rig):
    rig.cfg["call"]["auto_stop_min"] = 1
    music = track(130, (5, 120, 0.002), seed=2)  # too quiet for speech, loud enough to hear
    rig.play(track(400, (1, 2, 0.1), seed=1), np.concatenate([music, np.zeros(270 * RATE, np.float32)]))
    minutes = float(rig.captions.states and rig.clock.now - 5000) / 60
    assert 3.0 < minutes < 3.4 and "Nothing was heard" in rig.notes[0]


def test_silence_leaves_no_file(rig, tmp_path):
    rig.play(track(3), track(3))
    assert rig.captions.messages == [(False, "No speech was heard, so nothing was saved")] and not list(tmp_path.iterdir())


def test_the_next_call_starts_while_the_last_one_is_finished(rig, tmp_path):
    rig.engine.gate.clear()
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.wait(lambda m: not m.active)
    rig.play(track(4, (1, 2, 0.2), seed=1), track(4), wait=False)
    assert rig.manager.active and rig.manager.busy
    rig.engine.gate.set()
    rig.wait()
    assert len(list(tmp_path.glob("*.txt"))) == 2 and rig.text().count("Yes, clearly.") == 2


def test_the_dot_shows_a_call_that_starts_while_the_last_one_ends(rig):
    def tell(active):
        if not active and len(rig.tapes) == 1:
            rig.tapes.append(Tape(rig.clock, track(4), track(4), lambda: None))
            threading.Thread(target=rig.manager.start).start()
            time.sleep(0.1)
        rig.active.append(active)

    rig.manager._on_active = tell
    rig.cfg["call"]["auto_stop_min"] = 0  # the fake clock runs fast
    rig.play(track(3), track(3), wait=False)
    time.sleep(0.5)
    seen = rig.manager.active, rig.active[:]
    rig.manager.stop()
    rig.wait()
    assert seen == (True, [True, False, True])


def test_a_failing_engine_is_noted_and_nothing_is_lost(rig, monkeypatch):
    monkeypatch.setattr("localflow.callasr.ENGINE_RETRY_S", 0.05)
    rig.engine.fail = 2
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    assert all(t in rig.text() for t in TEXTS.values()) and rig.text().count("Speech recognition stopped") == 1


def test_shutdown_saves_what_is_there_and_says_what_is_missing(rig, tmp_path):
    rig.engine.gate.clear()
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.wait(lambda m: not m.active)
    rig.manager._unfinished[0]._transcript.line("me", "x-1", 0, 1, "Before.")
    rig.manager.shutdown(timeout=0.2)
    assert not rig.manager.busy and "Before." in rig.text() and "was not transcribed" in rig.text()
    rig.engine.gate.set()
    time.sleep(0.2)
    assert not list(tmp_path.glob("*.jsonl"))  # late text does not start a new journal


def test_text_on_screen_is_saved_when_the_app_closes_before_it_is_decoded(rig, tmp_path, monkeypatch):
    monkeypatch.setattr(call_mod, "POLL_S", 0.005)  # slow enough for the live text to follow
    rig.engine.own_thread = True
    rig.engine.gate.clear()
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False, ends=False)
    rig.wait(lambda m: {t for _, _, t in list(m._recording._live.values())} == set(TEXTS.values()))
    rig.manager.shutdown(timeout=0.2)
    lines = [ln.split("] ", 1)[1] for ln in rig.text().splitlines()[3:]]
    assert lines[:4] == ["Caller: Hi, this is Ann.", "Me: Hello Ann.", "Caller: Can you hear me?", "Me: Yes, clearly."]
    assert "(Me) is only in its live version: LocalFlow was closed" in rig.text()
    assert rig.captions.messages == [(True, "Saved")]
    rig.engine.gate.set()
    time.sleep(0.2)
    assert rig.text().count("Hello Ann.") == 1 and len(list(tmp_path.iterdir())) == 1


def test_text_that_comes_after_its_phrase_was_given_up_is_not_written_again(rig, monkeypatch):
    monkeypatch.setattr(call_mod, "POLL_S", 0.005)
    rig.engine.own_thread = True
    rig.engine.gate.clear()
    late, note, finished = threading.Event(), call_mod.Call._note, call_mod.Call.finished

    def let_the_engine_answer(call, *a):  # the phrases were given up, and the file is not written yet
        rig.engine.gate.set()
        assert late.wait(10)
        note(call, *a)

    monkeypatch.setattr(call_mod.Call, "_note", let_the_engine_answer)
    monkeypatch.setattr(call_mod.Call, "finished", lambda *a: (finished(*a), late.set()))
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False, ends=False)
    rig.wait(lambda m: {t for _, _, t in list(m._recording._live.values())} == set(TEXTS.values()))
    rig.manager.shutdown(timeout=0.2)
    assert late.is_set() and [rig.text().count(t) for t in TEXTS.values()] == [1, 1, 1, 1]


def test_speech_that_was_given_up_is_never_called_silence(rig):
    rig.engine.gate.clear()
    rig.engine.partial = lambda seg_id, audio: ""
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.wait(lambda m: not m.active)
    rig.manager.shutdown(timeout=0.2)
    rig.engine.gate.set()
    assert rig.captions.messages == [(True, "Saved")]
    assert "(Caller) was not transcribed: LocalFlow was closed" in rig.text()


def test_a_killed_call_is_recovered_at_the_next_start(rig):
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False, ends=False)
    rig.wait(lambda m: len(m._recording._lines) == 4)
    transcript = rig.manager._recording._transcript
    with rig.manager._recording._text_lock:
        transcript._write = lambda record: None  # as if the process had ended here
        transcript.finish = lambda t: None
        transcript._close_file()
    rig.manager.stop()
    rig.wait()
    again = rig.new_manager()
    again.recover()
    assert all(t in rig.text() for t in TEXTS.values()) and calltranscript.RECOVERED in rig.text()
    assert again.last_transcript and "cut off" in rig.notes[-1]


def test_a_full_disk_at_the_end_is_retried(rig, tmp_path, monkeypatch):
    real, tries = calltranscript.write_checked, []

    def full_twice(*a):
        tries.append(1)
        if len(tries) < 3:
            raise OSError(28, "No space left on device")
        return real(*a)

    monkeypatch.setattr(calltranscript, "write_checked", full_twice)
    monkeypatch.setattr(calltranscript, "folders", lambda cfg: [tmp_path])
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.wait(lambda m: rig.captions.messages)
    assert "Hello Ann." in rig.text() and rig.captions.messages == [(True, "Saved")]


@pytest.fixture
def blocked(rig, tmp_path, monkeypatch):
    """The chosen folder is a file. The default folder is `default`."""
    (tmp_path / "file").write_text("x")
    rig.cfg["call"]["folder"] = str(tmp_path / "file")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    yield tmp_path / "local" / "LocalFlow" / "calls"
    rig.cfg["call"]["folder"] = str(tmp_path)


def test_an_unusable_folder_means_the_default_one_and_the_user_is_told(rig, blocked):
    rig.play(track(12, *ME, seed=1), track(12, *CALLER))
    (saved,) = blocked.iterdir()
    assert "Yes, clearly." in saved.read_text(encoding="utf-8") and str(blocked) in rig.notes[-1]
    assert rig.captions.messages == [(True, "Saved")] and not any("Not saving" in s for s in rig.captions.states)
    rig.manager.open_last()
    rig.manager.open_folder()
    assert rig.opened == [str(saved), str(blocked)]


def test_a_call_cut_off_in_the_default_folder_is_recovered(rig, blocked):
    cut_off = calltranscript.Transcript([blocked], "Me", "Caller", dt.datetime(2026, 12, 22, 14, 3))
    cut_off.line("me", "mic-1", 1.0, 2.0, "Hello Ann.")
    cut_off._close_file()
    rig.manager.recover()
    (saved,) = blocked.iterdir()
    assert "Hello Ann." in saved.read_text(encoding="utf-8") and rig.manager.last_transcript == saved


def test_a_transcript_that_cannot_be_saved_can_be_copied(rig, blocked, monkeypatch):
    copied = []
    monkeypatch.setattr(call_mod.pyperclip, "copy", copied.append)
    blocked.parent.parent.write_text("the default folder cannot be made either")
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.wait(lambda m: m.unsaved)
    assert "unsaved" in rig.captions.order and "Not saving: folder unavailable" in rig.captions.states
    assert not rig.manager.busy  # the speech engine is free again
    assert ["Right-click the dot to copy it" in n for n in rig.notes] == [True]
    rig.manager.copy_unsaved()
    assert all(copied[0].count(t) == 1 for t in TEXTS.values())
    rig.manager.shutdown(timeout=0.2)
    assert rig.captions.messages == [(False, "It could not be saved.")] and not rig.manager.unsaved


def test_the_title_stays_after_stop_while_the_transcript_cannot_be_saved(rig, blocked):
    blocked.parent.parent.write_text("x")
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.wait(lambda m: m.unsaved)
    time.sleep(0.3)
    order = rig.captions.order
    assert "status" in order and "status" not in order[order.index("finishing"):]


def test_a_transcript_is_saved_as_soon_as_it_can_be(rig, blocked):
    blocked.parent.parent.write_text("x")
    rig.play(track(12, *ME, seed=1), track(12, *CALLER), wait=False)
    rig.wait(lambda m: m.unsaved)
    blocked.parent.parent.unlink()
    rig.wait(lambda m: rig.captions.messages)
    assert rig.captions.messages == [(True, "Saved")] and len(list(blocked.iterdir())) == 1


# ---------------------------------------------------------------- devices
class FakeWasapi:
    WasapiError, Endpoint = call_mod.wasapi.WasapiError, call_mod.wasapi.Endpoint

    def __init__(self):
        self.outs = [self.Endpoint("a", "Speakers"), self.Endpoint("b", "Headset Earphone")]
        self.mics = [self.Endpoint("m", "Microphone Array"), self.Endpoint("h", "Headset Microphone (Model X)")]
        self.open, self.refuse, self.broken = [], set(), set()

    def co_init(self): pass
    def outputs(self): return self.outs
    def inputs(self): return self.mics
    def default_input(self): return self.mics[0] if self.mics else None

    def Capture(self, ident, loopback):
        if ident in self.refuse:
            raise self.WasapiError(0x88890008, "open")
        fake = self

        class C:
            def read(self):
                if ident in fake.broken:
                    raise fake.WasapiError(0x88890004, "read")
                return []

            def close(self): fake.open.remove(ident)

        self.open.append(ident)
        return C()


@pytest.fixture
def wasapi(monkeypatch):
    fake = FakeWasapi()
    monkeypatch.setattr(call_mod, "wasapi", fake)
    return fake


def ids(result):
    return sorted((kind, sid, packets) for kind, sid, packets in result)


def test_every_output_and_the_default_microphone_are_opened(wasapi):
    d = call_mod.Devices()
    assert ids(d.read()) == [("caller", "out1", []), ("caller", "out2", []), ("me", "mic", [])]
    assert wasapi.open == ["a", "b", "m"] and d.has_mic
    d.close()
    assert wasapi.open == []


def test_an_unexpected_error_for_one_side_leaves_the_other(wasapi):
    def broken():
        raise wasapi.WasapiError(0x80070490, "default device")

    clock, working = Clock(), wasapi.default_input
    wasapi.default_input = broken
    d = call_mod.Devices(clock=clock)
    d.read()
    assert wasapi.open == ["a", "b"] and not d.has_mic
    wasapi.default_input = working
    clock.now += 3
    d.read()
    wasapi.default_input = wasapi.outputs = broken
    clock.now += 3
    d.read()
    assert wasapi.open == ["a", "b", "m"] and d.has_mic  # what is open stays open


def test_named_devices_are_used_and_missing_ones_fall_back(wasapi):
    d = call_mod.Devices("Headset Microphone (Mod", "speakers")
    d.read()
    assert wasapi.open == ["a", "h"]
    d = call_mod.Devices("gone", "gone")
    wasapi.open.clear()
    d.read()
    assert wasapi.open == ["a", "b", "m"]


def test_devices_are_followed_as_they_come_and_go(wasapi, caplog):
    caplog.set_level(logging.INFO)
    clock = Clock()
    wasapi.refuse = {"b"}
    d = call_mod.Devices(clock=clock)
    d.read()
    clock.now += 3
    d.read()
    assert wasapi.open == ["a", "m"] and caplog.text.count("cannot be opened") == 1 and "Headset" not in caplog.text
    wasapi.refuse, wasapi.outs = set(), wasapi.outs[1:]
    clock.now += 3
    d.read()
    assert sorted(wasapi.open) == ["b", "m"]


def test_a_device_that_fails_is_reported_once_and_opened_again_at_once(wasapi):
    d = call_mod.Devices(clock=Clock())
    d.read()
    wasapi.broken = {"m"}
    assert ("me", "mic", None) in d.read()
    wasapi.broken = set()
    assert ("me", "mic", []) in d.read()


def test_a_call_without_a_microphone_is_possible(wasapi):
    wasapi.mics = []
    d = call_mod.Devices()
    d.read()
    assert not d.has_mic and wasapi.open == ["a", "b"]


def test_a_call_ends_with_its_live_text_when_speech_recognition_is_stuck(rig):
    """A dictation holds the speech engine and never gives it back."""
    rig.engine.own_thread, rig.engine.stuck = True, lambda: True
    rig.engine.gate.clear()
    try:
        rig.play(track(12, *ME), track(12, *CALLER, seed=1))
        assert "speech recognition did not answer" in rig.text()
        assert not rig.manager.busy
    finally:
        rig.engine.gate.set()
