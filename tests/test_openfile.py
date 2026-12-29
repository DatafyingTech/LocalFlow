"""The log and the settings open on a PC without a program for such files."""
from __future__ import annotations

import pytest

from localflow import openfile


@pytest.fixture
def pc(monkeypatch, tmp_path):
    file, asked, started = tmp_path / "localflow.log", [], []
    file.write_text("words")
    monkeypatch.setattr(openfile.os, "startfile", asked.append, raising=False)
    monkeypatch.setattr(openfile.subprocess, "Popen", started.append)
    return file, asked, started


def test_windows_opens_it(pc):
    file, asked, started = pc
    openfile.open_text(file)
    assert asked == [str(file)] and not started


def test_notepad_opens_what_windows_has_no_program_for(pc, monkeypatch):
    file, _, started = pc

    def none(path):
        e = OSError(22, "No application is associated with the specified file for this operation")
        e.winerror = 1155
        raise e

    monkeypatch.setattr(openfile.os, "startfile", none, raising=False)
    openfile.open_text(str(file))
    assert started[0][0].endswith("notepad.exe") and started[0][1] == str(file)


def test_a_file_that_is_not_there_is_told(pc, tmp_path):
    with pytest.raises(OSError):
        openfile.open_text(tmp_path / "gone.log")
    assert not pc[1] and not pc[2]
