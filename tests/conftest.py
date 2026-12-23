import pytest

from localflow import gpu


@pytest.fixture(autouse=True)
def nvidia(monkeypatch):
    """Every test sees a computer with an NVIDIA card, wherever it runs. The defaults differ without
    one, so a test about that calls `nvidia(False)`."""
    def present(yes):
        monkeypatch.setattr(gpu, "nvidia_present", lambda: yes)

    present(True)
    return present
