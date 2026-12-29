"""Open one of LocalFlow's text files for the user."""
from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger("localflow.openfile")


def open_text(path: Path | str) -> None:
    """With the program that Windows has for such files, or with Notepad: many PCs have none for .log or .yaml.
    Raises OSError when neither works."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(2, "The file is not there", str(path))
    try:
        os.startfile(str(path))
    except OSError as e:
        log.info("Windows has no program for %s files (%s), so Notepad opens it", path.suffix, getattr(e, "winerror", e.errno))
        subprocess.Popen([str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "notepad.exe"), str(path)])
