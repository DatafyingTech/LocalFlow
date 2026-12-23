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
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path_factory.mktemp("appdata")))
