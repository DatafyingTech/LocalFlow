"""Gives LocalFlow's icon to the shortcuts that were made before it had one.

The installers set the icon themselves. An update runs the installer of the old version, so the app looks
too, when it starts. A shortcut with an icon that someone chose keeps it. Stdlib only.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
SCRIPT = PROJECT_DIR / "tools" / "shortcuts.ps1"
ICON = PROJECT_DIR / "localflow" / "localflow.ico"
HAS_ICON = 0x40  # in the flags of a .lnk file

log = logging.getLogger("localflow.shortcuts")


def without_icon(data: bytes, folder: Path = PROJECT_DIR) -> bool:
    """Whether this .lnk file has no icon of its own and mentions our folder, without starting PowerShell to ask."""
    if len(data) < 76 or int.from_bytes(data[20:24], "little") & HAS_ICON:
        return False
    return str(folder).lower().encode("utf-16-le") in data.lower()


def _folders() -> list[Path]:
    from ctypes import create_unicode_buffer, windll

    found = [Path(os.environ.get("APPDATA", "")) / r"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar"]
    for number in (0x10, 0x02):  # the desktop and the programs in the Start menu
        path = create_unicode_buffer(260)
        if windll.shell32.SHGetFolderPathW(None, number, None, 0, path) == 0:
            found.append(Path(path.value))
    return found


def repair() -> None:
    """Never raises. Takes a millisecond when there is nothing to do."""
    if sys.platform != "win32" or not ICON.is_file():
        return
    try:
        if not any(without_icon(p.read_bytes()) for d in _folders() for p in d.glob("*.lnk")):
            return
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-Repair"],
                       check=True, capture_output=True, timeout=60, creationflags=0x08000000)
        log.info("the shortcuts have the icon of LocalFlow now")
    except Exception as e:  # noqa: BLE001 - only looks
        log.warning("could not give the shortcuts their icon: %s", e)
