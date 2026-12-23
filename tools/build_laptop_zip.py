"""Build the ZIP for computers without an NVIDIA card: python tools/build_laptop_zip.py [output folder] [--team NAME]

`--team` presets the name under the e-mails after a call, for a ZIP that is only for one team. Do not publish that one.
It holds the committed program files, a setup to double-click, and only the tests that the installer runs.
"""
from __future__ import annotations

import argparse
import io
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEFT_OUT = ("android/", "docs/", "packaging/", "tests/", ".github/", "tools/record_demo.py", "tools/build_laptop_zip.py",
            ".gitattributes", ".gitignore", "update.bat")
TESTS = ("tests/__init__.py", "tests/smoke_asr.py")
LOADS = '''def test_the_program_can_be_loaded():
    from localflow import ahead, call, captions, cleanup, dotart, ui  # noqa: F401
'''
CRLF = (".bat", ".ps1", "FIRST.txt")


def build(out: Path, team: str = "") -> Path:
    tar = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, check=True, capture_output=True).stdout
    files = {}
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        for m in t.getmembers():
            if m.isfile():
                files[m.name] = t.extractfile(m).read()
    version = files["localflow/__init__.py"].decode().split('__version__ = "')[1].split('"')[0]
    top = f"LocalFlow-{version}-laptop"
    path = out / f"{top}{'-team' if team else ''}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        def add(name: str, data: bytes) -> None:
            if name.endswith(CRLF):
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            z.writestr(f"{top}/{name}", data)

        for name, data in files.items():
            if name in TESTS or not name.startswith(LEFT_OUT):
                add(f"program/{name}", data)
        add("program/tests/test_loads.py", LOADS.encode())
        here = "packaging/laptop/"
        add("program/Uninstall LocalFlow.bat", files[here + "Uninstall LocalFlow.bat"])
        add("program/tools/uninstall.ps1", files[here + "uninstall.ps1"])
        for name in ("Install LocalFlow.bat", "READ ME FIRST.txt", "setup.ps1"):
            add(name, files[here + name])
        if team:
            z.writestr(f"{top}/team.txt", team.encode())
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", nargs="?", type=Path, default=ROOT)
    ap.add_argument("--team", default="", help="the name under the e-mails, for a ZIP that is only for one team")
    args = ap.parse_args()
    print(build(args.out, " ".join(args.team.split())))
