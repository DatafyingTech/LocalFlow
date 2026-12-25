"""The entry for files comes with the first start, once, and is the user's business after that."""
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows user interface", allow_module_level=True)
pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("pynput")
pytest.importorskip("sounddevice")

import localflow.__main__ as lf  # noqa: E402
from localflow import config  # noqa: E402

from .test_load_failure import app  # noqa: E402, F401 - a real App without hardware


@pytest.fixture
def menu(monkeypatch):
    state = {"now": "off", "added": 0}

    def enable():
        state.update(now="on", added=state["added"] + 1)

    monkeypatch.setattr(lf.explorer_menu, "status", lambda: state["now"])
    monkeypatch.setattr(lf.explorer_menu, "_commands", lambda: [])
    monkeypatch.setattr(lf.explorer_menu, "enable", enable)
    return state


def again(app):  # noqa: F811
    """The next start reads the file again."""
    app.cfg.clear()
    app.cfg.update(config.load(app.cfg_path))
    app._add_file_menu()


def test_an_update_adds_it_once_and_says_so(app, menu):  # noqa: F811
    app.cfg_path.write_text("# mine\nconfig_version: 2\nui:\n  sounds: false   # quiet\n", encoding="utf-8")
    again(app)
    assert menu["added"] == 1
    (title, text), = app.tray.notes
    assert "recording" in title and "Show more options" in text and "Right-click a file to transcribe" in text
    kept = app.cfg_path.read_text(encoding="utf-8")
    assert "# mine" in kept and "# quiet" in kept and kept.count("add_file_menu") == 1
    menu["now"] = "off"  # taken out by the user
    again(app)
    assert menu["added"] == 1 and len(app.tray.notes) == 1


def test_a_new_install_hears_about_it_in_the_tour(app, menu):  # noqa: F811
    app.cfg_path.write_text(config.EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    again(app)
    assert menu["added"] == 1 and not app.tray.notes
    assert "\n  add_file_menu: false " in app.cfg_path.read_text(encoding="utf-8")


def test_who_has_it_already_notices_nothing(app, menu):  # noqa: F811
    menu["now"] = "on"
    app._add_file_menu()
    assert not menu["added"] and not app.tray.notes and app.cfg["ui"]["add_file_menu"] is False


def test_it_is_not_added_when_that_cannot_be_remembered(app, menu, monkeypatch):  # noqa: F811
    def refuse(*a):
        raise PermissionError("read-only")

    monkeypatch.setattr(lf.oldconfig, "_write", refuse)
    app._add_file_menu()
    assert not menu["added"] and not app.tray.notes
