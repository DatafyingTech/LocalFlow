import sys

import pytest

from localflow import gpu


@pytest.fixture(autouse=True)
def nvidia(monkeypatch):
    """Every test sees a computer with an NVIDIA card, wherever it runs. The defaults differ without
    one, so a test about that calls `nvidia(False)`, or `nvidia(True, used=False)` for an install
    made with -CPU."""
    def present(yes, used=True):
        monkeypatch.setattr(gpu, "nvidia_present", lambda: yes)
        monkeypatch.setattr(gpu, "speech_on_nvidia", lambda: yes and used)

    present(True)
    return present


@pytest.fixture(autouse=True)
def _own_appdata(monkeypatch, tmp_path_factory):
    """Files that go to the default folders stay out of the real ones."""
    folder = tmp_path_factory.mktemp("appdata")
    monkeypatch.setenv("LOCALAPPDATA", str(folder))
    app = sys.modules.get("localflow.__main__")
    if app is not None:  # it reads the variable once, when it is imported
        monkeypatch.setattr(app, "FAILED_AUDIO_DIR", folder / "LocalFlow" / "failed_audio")


@pytest.fixture(autouse=True)
def _own_explorer_menu(monkeypatch):
    """No test changes the right-click menu of this computer."""
    menu = pytest.importorskip("localflow.explorer_menu")
    if sys.platform != "win32":
        return
    monkeypatch.setattr(menu, "enable", lambda real=menu.enable: real() if "LocalFlowTest" in menu.CLASSES else None)
    monkeypatch.setattr(menu, "status", lambda real=menu.status: real() if "LocalFlowTest" in menu.CLASSES else "on")


@pytest.fixture(autouse=True)
def _own_shortcuts(monkeypatch):
    """No test changes the shortcuts of this computer."""
    shortcuts = pytest.importorskip("localflow.shortcuts")
    monkeypatch.setattr(shortcuts, "_folders", lambda: [])


@pytest.fixture(autouse=True)
def _no_ollama(monkeypatch):
    """No test asks the Ollama of this computer for a model that writes notes."""
    notesmodel = sys.modules.get("localflow.notesmodel")
    if notesmodel is not None:
        monkeypatch.setattr(notesmodel, "_ollama_models", lambda host: [])


@pytest.fixture(autouse=True)
def _no_voice_detector(monkeypatch):
    """Tests dictate made-up sounds; what is a voice is the business of test_voice.py."""
    voice = sys.modules.get("localflow.voice")
    if voice is not None:
        monkeypatch.setattr(voice, "_detector", False)


@pytest.fixture(autouse=True)
def _own_clipboard(monkeypatch):
    """No test reads what is on the real clipboard."""
    inject = sys.modules.get("localflow.inject")
    if inject is not None:
        monkeypatch.setattr(inject, "_clip_get", lambda: None)
        monkeypatch.setattr(inject.clipboard, "keep", lambda: None)


@pytest.fixture(autouse=True)
def _no_models(monkeypatch, tmp_path_factory):
    """No test finds the speech models of this computer: which ones there are decides what is loaded."""
    config = pytest.importorskip("localflow.config")
    monkeypatch.setitem(config.DEFAULTS["asr"], "models_dir", str(tmp_path_factory.mktemp("models")))
