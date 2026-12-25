"""The Explorer right-click entry, written to a scratch registry key instead of the real one."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from localflow import explorer_menu as em  # noqa: E402

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="registry")


@pytest.fixture
def scratch(monkeypatch):
    import uuid
    import winreg

    root = rf"Software\LocalFlowTest-{uuid.uuid4().hex}"
    monkeypatch.setattr(em, "CLASSES", root)
    monkeypatch.setattr(em, "_notify_shell", lambda: None)
    yield root

    def wipe(key):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            subs = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        for sub in subs:
            wipe(rf"{key}\{sub}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)

    try:
        wipe(root)
    except FileNotFoundError:
        pass


def test_command_is_isolated_and_quoted():
    cmd = em.command()
    assert ' -I "' in cmd
    assert cmd.endswith('transcribe_file.py" "%1"')
    assert em.SCRIPT.is_file()


@windows_only
def test_on_then_off(scratch):
    assert em.status() == "off"
    em.enable()
    assert em.status() == "on"
    em.enable()
    assert em.status() == "on"
    em.disable()
    assert em.status() == "off"
    em.disable()


@windows_only
def test_moved_install_is_stale_and_repairable(scratch, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(em, "command", lambda: "old")
        em.enable()
    assert em.status() == "stale"
    assert not em.is_enabled()
    em.enable()
    assert em.status() == "on"


@windows_only
def test_folder_typed_in_another_case_is_the_same_folder(scratch, monkeypatch):
    em.enable()
    other = em.command().swapcase()
    monkeypatch.setattr(em, "command", lambda: other)
    assert em.status() == "on"


@windows_only
def test_it_is_added_where_there_is_none(scratch):
    assert em.add() and em.status() == "on"
    assert not em.add() and em.status() == "on"


@windows_only
def test_another_copy_that_still_exists_keeps_the_entry(scratch, monkeypatch, tmp_path):
    (tmp_path / "python.exe").touch()
    script = tmp_path / "transcribe_file.py"
    script.touch()
    with monkeypatch.context() as m:
        m.setattr(em, "command", lambda: f'"{tmp_path / "python.exe"}" -I "{script}" "%1"')
        em.enable()
    assert not em.add() and em.status() == "stale"
    script.unlink()  # that copy was deleted, and its entry leads nowhere
    assert em.add() and em.status() == "on"


@pytest.mark.skipif(sys.platform == "win32", reason="non-Windows behaviour")
def test_elsewhere_it_is_simply_off():
    assert em.status() == "off"
    assert em.main("on") == 1


@windows_only
def test_an_old_entry_gets_the_icon(scratch):
    import winreg

    em.add_icon()
    assert em.status() == "off"  # nobody asked for the entry
    em.enable()
    key = em._verb_key(em.EXTENSIONS[-1])
    for ext in em.EXTENSIONS:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, em._verb_key(ext), 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, "Icon")
    em.add_icon()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
        assert winreg.QueryValueEx(k, "Icon")[0] == str(em.ICON)
    assert em.ICON.is_file()
