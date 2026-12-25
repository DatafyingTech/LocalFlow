"""The "Transcribe with LocalFlow" entry in Explorer's right-click menu.

Per-user registry keys only (HKCU), one per file extension, so no administrator rights are
needed and nothing changes for other accounts. Stdlib only, so --doctor can import it.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
SCRIPT = PROJECT_DIR / "tools" / "transcribe_file.py"
ICON = PROJECT_DIR / "localflow" / "localflow.ico"
LABEL = "Transcribe with LocalFlow"
CLASSES = r"Software\Classes\SystemFileAssociations"
VERB = "LocalFlowOfflineTranscribe"

EXTENSIONS = (
    ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".aiff", ".aif",
    ".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".wmv", ".mpeg", ".mpg", ".mts", ".m2ts", ".3gp",
)


def _verb_key(ext: str) -> str:
    return rf"{CLASSES}\{ext}\shell\{VERB}"


def command() -> str:
    """The command Explorer runs.

    Explorer starts it in the folder of the clicked file, so the script is named by full path and
    Python runs isolated (-I): a .py file sitting next to a downloaded video is never imported.
    """
    python = Path(sys.prefix) / "Scripts" / "python.exe"
    if not python.is_file():
        python = Path(sys.executable).with_name("python.exe")
    return f'"{python}" -I "{SCRIPT}" "%1"'


def _notify_shell() -> None:
    import ctypes

    SHCNE_ASSOCCHANGED = 0x08000000
    ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, 0, None, None)


def enable() -> None:
    """Add the entry for every supported extension. Raises OSError on failure."""
    if sys.platform != "win32":
        raise OSError("the right-click menu is Windows-only")
    import winreg

    cmd = command()
    for ext in EXTENSIONS:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _verb_key(ext)) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, LABEL)
            # one file at a time: selecting twenty would start twenty speech models
            winreg.SetValueEx(k, "MultiSelectModel", 0, winreg.REG_SZ, "Single")
            winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, str(ICON))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _verb_key(ext) + r"\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
    _notify_shell()


def disable() -> None:
    """Remove the entry everywhere. Raises OSError on failure; already absent is fine."""
    if sys.platform != "win32":
        raise OSError("the right-click menu is Windows-only")
    import winreg

    for ext in EXTENSIONS:
        for key in (_verb_key(ext) + r"\command", _verb_key(ext)):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except FileNotFoundError:
                pass
    _notify_shell()


def add() -> bool:
    """`enable`, unless the entry is there or belongs to another copy of LocalFlow that still exists."""
    if sys.platform != "win32" or is_enabled():
        return False
    for cmd in _commands():
        files = re.findall(r'"([^"%]+)"', cmd)
        if cmd.lower() != command().lower() and files and all(Path(f).is_file() for f in files):
            return False
    enable()
    return True


def add_icon() -> None:
    """For an entry of ours from before LocalFlow had an icon."""
    if sys.platform != "win32" or not is_enabled():
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _verb_key(EXTENSIONS[-1])) as k:
        try:
            if winreg.QueryValueEx(k, "Icon")[0].lower() == str(ICON).lower():
                return
        except FileNotFoundError:
            pass
    enable()


def _commands() -> list[str]:
    """What Explorer would run now, for each file type that has the entry."""
    import winreg

    found = []
    for ext in EXTENSIONS:
        try:
            found.append(winreg.QueryValue(winreg.HKEY_CURRENT_USER, _verb_key(ext) + r"\command"))
        except OSError:
            pass
    return found


def status() -> str:
    """"on", "off", or "stale" (present, but incomplete or for another copy). Never raises."""
    found = _commands() if sys.platform == "win32" else []
    if not found:
        return "off"
    want = command().lower()  # Windows paths ignore case, and Python reports the case that was typed
    return "on" if len(found) == len(EXTENSIONS) and all(c.lower() == want for c in found) else "stale"


def is_enabled() -> bool:
    return status() == "on"


def main(action: str) -> int:
    """`python -m localflow --explorer-menu on|off|status`"""
    try:
        if action == "on":
            enable()
        elif action == "off":
            disable()
    except OSError as e:
        print(f"Could not change the right-click menu: {e}", file=sys.stderr)
        return 1
    print(f"Right-click menu: {status()}")
    return 0
