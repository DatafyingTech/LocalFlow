"""The transcript of a call: format, naming, journal, a full disk, and recovery after a crash."""
import datetime as dt
import errno
import json
import os
import sys

import pytest

pytest.importorskip("numpy")

from localflow import calltranscript as ct  # noqa: E402

START = dt.datetime(2026, 12, 22, 14, 3, 12)


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


def begin(tmp_path, clock, **kw):
    return ct.Transcript([tmp_path], "Me", "Caller", START, clock=clock, **kw)


def journals(where):
    return list(where.glob("*.jsonl"))


def test_the_transcript_is_in_order_with_joined_lines_and_notes(tmp_path, clock):
    t = begin(tmp_path, clock)
    t.line("me", "m-1", 8.2, 9.0, "Hello,")
    t.line("caller", "c-1", 3.1, 7.9, "Hi, this is Ann.")
    t.line("me", "m-2", 10.0, 12.0, "how can I help?")
    t.note(410, "Computer was asleep for 1 min")
    t.line("me", "m-3", 500, 501, "Bye.")
    assert len(journals(tmp_path)) == 1
    out = t.finish(1684)
    assert out.name == "2026-12-22 14-03 call.txt"
    assert out.read_text(encoding="utf-8") == (
        "Call transcript\n2026-12-22, 14:03 to 14:31 (28 min)\n\n"
        "[14:03:15] Caller: Hi, this is Ann.\n"
        "[14:03:20] Me: Hello, how can I help?\n"
        "[14:10:02] (Computer was asleep for 1 min)\n"
        "[14:11:32] Me: Bye.\n"
    )
    assert journals(tmp_path) == []
    assert ct.latest([tmp_path]) == out


def test_two_calls_in_one_minute_get_different_names(tmp_path, clock):
    a, b = begin(tmp_path, clock), begin(tmp_path, clock)
    for t in (a, b):
        t.line("me", "m-1", 0, 1, "Hi.")
    names = {a.finish(5).name, b.finish(5).name}
    assert names == {"2026-12-22 14-03 call.txt", "2026-12-22 14-03 call (2).txt"}


def test_a_call_without_speech_leaves_no_file(tmp_path, clock):
    t = begin(tmp_path, clock)
    t.note(1, "No microphone")
    assert t.finish(30) is None
    assert list(tmp_path.iterdir()) == []


def test_live_text_is_written_every_3_seconds_per_side(tmp_path, clock):
    t = begin(tmp_path, clock)
    for i in range(10):
        clock.now += 1
        t.live("me", "m-1", 0, f"text {i}")
        t.live("caller", "c-1", 0, f"text {i}")
    opens = [r for r in map(json.loads, journals(tmp_path)[0].read_text().splitlines()) if r["type"] == "open"]
    assert [r["text"] for r in opens if r["kind"] == "me"] == ["text 0", "text 3", "text 6", "text 9"]
    t._close_file()


def test_a_cut_off_call_is_recovered(tmp_path, clock):
    t = begin(tmp_path, clock)
    t.line("caller", "c-1", 3, 5, "First.")
    t.live("me", "m-1", 6, "echo of the first")
    t.drop("m-1")
    clock.now += 5
    t.live("caller", "c-2", 9, "Second, unfinis")
    t._file.write(b'{"type":"line","kind":"cal')
    t._close_file()
    (out,) = ct.recover(tmp_path)
    text = out.read_text(encoding="utf-8")
    assert out.name == "2026-12-22 14-03 call.txt"
    assert "Caller: First." in text and "Caller: Second, unfinis" in text and "echo" not in text
    assert text.rstrip().endswith(f"({ct.RECOVERED})")
    assert journals(tmp_path) == [] and ct.recover(tmp_path) == []


def test_recovery_that_was_itself_cut_off_is_repeated(tmp_path, clock):
    t = begin(tmp_path, clock)
    t.line("me", "m-1", 0, 1, "Hi.")
    t._close_file()
    os.rename(t._path, tmp_path / ("2026-12-22 14-03 call" + ct.RECOVERING))
    assert len(ct.recover(tmp_path)) == 1


def test_recovery_of_an_empty_or_damaged_journal_leaves_nothing(tmp_path, clock):
    begin(tmp_path, clock)._close_file()
    (tmp_path / ("x" + ct.JOURNAL)).write_bytes(b"\x00\x00garbage")
    assert ct.recover(tmp_path) == [] and list(tmp_path.iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to rename an open file")
def test_a_journal_in_use_is_left_alone(tmp_path, clock):
    t = begin(tmp_path, clock)
    t.line("me", "m-1", 0, 1, "Hi.")
    assert ct.recover(tmp_path) == []
    assert t.finish(5) is not None


def test_a_full_disk_is_reported_and_saved_later(tmp_path, clock, monkeypatch):
    t = begin(tmp_path, clock)
    t.line("me", "m-1", 0, 1, "One.")
    real = os.fsync

    def full(fd):
        raise OSError(errno.ENOSPC, "no space")

    monkeypatch.setattr(ct.os, "fsync", full)
    t.line("me", "m-2", 10, 11, "Two.")
    t.line("caller", "c-1", 12, 13, "Three.")
    assert t.problem == "disk full"
    monkeypatch.setattr(ct.os, "fsync", real)
    t.retry()
    assert t.problem == "disk full"  # not before 5 s have passed
    clock.now += 6
    t.retry()
    assert t.problem == ""
    t._close_file()
    text = ct.recover(tmp_path)[0].read_text(encoding="utf-8")
    assert all(text.count(w) == 1 for w in ("One.", "Two.", "Three."))


def test_a_folder_deleted_during_the_call_is_written_again(tmp_path, clock, monkeypatch):
    where = tmp_path / "calls"
    t = begin(where, clock)
    t.line("me", "m-1", 0, 1, "One.")
    t._close_file()  # Windows does not let go of a folder with an open file in it
    t._path.unlink()
    where.rmdir()
    t.line("me", "m-2", 10, 11, "Two.")
    t._close_file()
    text = ct.recover(where)[0].read_text(encoding="utf-8")
    assert "One." in text and "Two." in text


def test_a_missing_folder_is_created_when_it_can_be(tmp_path, clock):
    blocked = tmp_path / "calls"
    blocked.write_text("a file where the folder should be")
    t = ct.Transcript([blocked], "Me", "Caller", START, clock=clock)
    t.line("me", "m-1", 0, 1, "Hi.")
    assert t.problem == "folder unavailable"
    with pytest.raises(OSError):
        t.finish(5)
    blocked.unlink()
    assert t.finish(5).parent == blocked


def test_the_next_folder_is_used_when_the_first_cannot_be(tmp_path, clock):
    blocked, default = tmp_path / "calls", tmp_path / "default"
    blocked.write_text("a file where the folder should be")
    t = ct.Transcript([blocked, default], "Me", "Caller", START, clock=clock)
    t.line("me", "m-1", 0, 1, "Hi.")
    assert t.problem == "" and t.moved and len(journals(default)) == 1
    out = t.finish(5)
    assert out.parent == default and "Me: Hi." in out.read_text(encoding="utf-8") and journals(default) == []


def test_a_folder_that_fails_during_the_call_moves_everything_to_the_next(tmp_path, clock, monkeypatch):
    first, default = tmp_path / "calls", tmp_path / "default"
    t = ct.Transcript([first, default], "Me", "Caller", START, clock=clock)
    t.line("me", "m-1", 0, 1, "One.")
    real = ct.Transcript._open_file
    monkeypatch.setattr(ct.Transcript, "_open_file", lambda self: real(self) if self._where == default else 1 / 0)
    real_sync, bad = os.fsync, [t._file.fileno()]

    def sync(fd):
        if fd in bad:
            bad.clear()
            raise OSError(errno.EIO, "the network drive is gone")
        real_sync(fd)

    monkeypatch.setattr(ct.os, "fsync", sync)
    t.line("me", "m-2", 10, 11, "Two.")
    assert t.problem == ""
    text = t.finish(12).read_text(encoding="utf-8")
    assert "One." in text and "Two." in text and [p.parent for p in tmp_path.rglob("*.*")] == [default]


def test_a_transcript_that_was_written_is_not_recovered_again(tmp_path, clock, monkeypatch):
    t = begin(tmp_path, clock)
    t.line("me", "m-1", 0.123, 1.456, "Hi.")
    t.note(1, "a note")
    monkeypatch.setattr(ct, "_delete", lambda path: None)  # as if the process had ended here
    out = t.finish(5.4321)
    monkeypatch.undo()
    assert len(journals(tmp_path)) == 1
    assert ct.recover(tmp_path) == [] and list(tmp_path.iterdir()) == [out]


def test_the_folders_come_from_the_config(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    default = tmp_path / "LocalFlow" / "calls"
    assert ct.folders({}) == [default]
    assert ct.folders({"call": {"folder": str(tmp_path / "x")}}) == [tmp_path / "x", default]
