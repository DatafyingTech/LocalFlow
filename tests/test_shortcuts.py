"""The shortcuts to LocalFlow, made in a scratch folder by the real script."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

shortcuts = pytest.importorskip("localflow.shortcuts")
if sys.platform != "win32":
    pytest.skip("shortcuts are for Windows", allow_module_level=True)

POWERSHELL = str(Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
MAKE = """$s = New-Object -ComObject WScript.Shell
$l = $s.CreateShortcut($env:LINK); $l.TargetPath = $env:TARGET; $l.WorkingDirectory = $env:AT
if ($env:ICON) { $l.IconLocation = $env:ICON }; $l.Save()"""
READ = "$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK); $l.TargetPath; $l.WorkingDirectory; $l.IconLocation"


def powershell(command, **env):
    done = subprocess.run([POWERSHELL, "-NoProfile", "-Command", command], capture_output=True, text=True, timeout=60,
                          env={**os.environ, **{k: str(v) for k, v in env.items()}})
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


@pytest.fixture
def places(tmp_path):
    """Two copies of LocalFlow and a folder that plays the desktop."""
    found = []
    for name in ("LocalFlow of O'Neil", "Other"):
        at = tmp_path / name
        (at / ".venv" / "Scripts").mkdir(parents=True)
        (at / ".venv" / "Scripts" / "pythonw.exe").write_bytes(b"")
        found.append(at)
    (tmp_path / "desktop").mkdir()
    return *found, tmp_path / "desktop"


def script(at, desktop, *more):
    done = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(shortcuts.SCRIPT), "-Folder", str(at), "-In", str(desktop), *more],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def read(link):
    return powershell(READ, LINK=link)


def test_a_new_one_opens_localflow_with_our_icon(places):
    ours, other, desktop = places
    script(ours, desktop, "-Places", "Programs")
    link = desktop / "LocalFlow.lnk"
    want = [str(ours / ".venv" / "Scripts" / "pythonw.exe"), str(ours), rf"{ours}\localflow\localflow.ico,0"]
    assert read(link) == want
    assert not shortcuts.without_icon(link.read_bytes(), ours)
    script(other, desktop, "-Places", "Programs")  # it opens another copy
    assert read(link) == want


@pytest.mark.parametrize("icon, gets_ours", [("", True), (r"%SystemRoot%\System32\imageres.dll,169", False)])
def test_an_old_one_gets_our_icon_unless_it_has_one(places, icon, gets_ours):
    ours, other, desktop = places
    link = desktop / "Talk.lnk"
    powershell(MAKE, LINK=link, TARGET=ours / ".venv" / "Scripts" / "pythonw.exe", AT=ours, ICON=icon)
    assert shortcuts.without_icon(link.read_bytes(), ours) == gets_ours
    assert not shortcuts.without_icon(link.read_bytes(), other)
    before = read(link)
    script(other, desktop, "-Repair")
    assert read(link) == before
    script(ours, desktop, "-Repair")
    assert read(link)[2] == (rf"{ours}\localflow\localflow.ico,0" if gets_ours else before[2])
    assert not shortcuts.without_icon(link.read_bytes(), ours)


def test_only_a_shortcut_without_icon_starts_the_script(places, monkeypatch):
    ours, _, desktop = places
    ran = []
    monkeypatch.setattr(shortcuts, "_folders", lambda: [desktop, desktop / "missing"])
    monkeypatch.setattr(shortcuts.subprocess, "run", lambda cmd, **_: ran.append(cmd))
    shortcuts.repair()
    (desktop / "broken.lnk").write_bytes(b"x")
    shortcuts.repair()
    assert not ran
    (desktop / "old.lnk").write_bytes(bytes(76) + str(shortcuts.PROJECT_DIR).encode("utf-16-le"))
    shortcuts.repair()
    assert ran and ran[0][-1] == "-Repair"


def test_every_shortcut_points_at_a_file_that_is_there():
    assert shortcuts.ICON.is_file()
