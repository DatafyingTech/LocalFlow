"""The questions of the setup of LocalFlow Lite about names, run in PowerShell with answers instead of a keyboard."""
import json
import os
import re
import subprocess
import sys
import venv
import zipfile
from pathlib import Path

import pytest

from localflow import config

if sys.platform != "win32":
    pytest.skip("the setup is for Windows", allow_module_level=True)

ROOT = Path(__file__).resolve().parent.parent
SETUP = ROOT / "packaging" / "lite" / "setup.ps1"
POWERSHELL = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
if not SETUP.is_file():
    pytest.skip("not in the ZIP of LocalFlow Lite", allow_module_level=True)


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    """A folder that looks like an installed LocalFlow."""
    at = tmp_path_factory.mktemp("LocalFlow of O'Neil")
    venv.create(at / ".venv")
    (at / "localflow").mkdir()
    for name in ("__init__.py", "config.py"):
        (at / "localflow" / name).write_bytes((ROOT / "localflow" / name).read_bytes())
    return at


@pytest.fixture
def ask(program, tmp_path):
    def run(answers=(), *, team_file=None, yes=False, before=None):
        """Runs the part of the setup that asks and the part that saves. Returns the names and the questions."""
        config.save({**config.DEFAULTS, "call": {**config.DEFAULTS["call"], **(before or {})}}, program / "config.yaml")
        source = SETUP.read_text(encoding="utf-8")
        functions = "\n".join(re.findall(r"^function (?:Get-Names|Set-Names|Read-Name|Get-TeamFile)\b.*?^}", source, re.M | re.S))
        asks = source[source.index("$technician, $team = @(Get-Names"):source.index("New-Item -ItemType Directory -Path $to")]
        saves = re.search(r"^if \(\$technician -or \$team\).*$", source, re.M)[0]
        (tmp_path / "answers.json").write_text(json.dumps(list(answers)), encoding="ascii")
        if team_file is not None:
            (tmp_path / "team.txt").write_bytes(team_file)
        script = tmp_path / "run.ps1"
        script.write_text(f"""
$ErrorActionPreference = 'Stop'
$script:left = [Collections.ArrayList]@((Get-Content -Raw "$PSScriptRoot\\answers.json" | ConvertFrom-Json))
function Read-Host($q) {{ [Console]::Out.WriteLine("ASKED " + $q); $a = $script:left[0]; $script:left.RemoveAt(0); $a }}
{functions}
$to = $env:TEST_PROGRAM
$Yes = ${str(yes).lower()}
{asks}
{saves}
""", encoding="utf-8-sig")
        done = subprocess.run([str(POWERSHELL), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], capture_output=True, text=True,
                              timeout=60, stdin=subprocess.DEVNULL, errors="replace",
                              env={**os.environ, "TEST_PROGRAM": str(program), "PYTHONPATH": os.pathsep.join(p for p in sys.path if "site-packages" in p)})
        assert done.returncode == 0, done.stdout + done.stderr
        call = config.load(program / "config.yaml")["call"]
        return (call["technician"], call["team"]), [line[6:] for line in done.stdout.splitlines() if line.startswith("ASKED ")]

    return run


NAMES = ("Zoë D'Exämple \"Zed\"", 'Łódź & Söhne\'s "Example" $Team `1')


def test_names_arrive_as_they_were_typed(ask):
    names, asked = ask([f"  {NAMES[0]} ", NAMES[1]])
    assert names == NAMES and len(asked) == 2 and all("Enter skips it" in q for q in asked)


def test_enter_skips(ask):
    assert ask(["", ""])[0] == ("", "")


def test_enter_keeps_what_an_update_finds(ask):
    names, asked = ask(["", "Other Team"], before={"technician": NAMES[0], "team": NAMES[1]})
    assert names == (NAMES[0], "Other Team") and all("Enter keeps" in q for q in asked)


@pytest.mark.parametrize("data", ["Söhne Support\r\nsecond line".encode(), "Söhne Support".encode("utf-8-sig"), "Söhne Support\n".encode("cp1252")])
def test_the_team_of_the_file_is_used_without_asking(ask, data):
    names, asked = ask(["Alex Example"], team_file=data, before={"team": "Old Team"})
    assert names == ("Alex Example", "Söhne Support") and len(asked) == 1


def test_yes_asks_nothing(ask):
    assert ask(yes=True, before={"technician": "Alex Example", "team": "Old Team"}) == (("Alex Example", "Old Team"), [])
    assert ask(yes=True, team_file=b"Example Team") == (("", "Example Team"), [])


def test_an_empty_team_file_is_like_none(ask):
    assert ask(["", "Example Team"], team_file=b"\n")[0] == ("", "Example Team")


def test_the_zip_for_a_team(tmp_path):
    if not (ROOT / ".git").exists():
        pytest.skip("not a checkout")
    build = [sys.executable, str(ROOT / "tools" / "build_lite_zip.py"), str(tmp_path)]
    for extra in ([], ["--team", "Söhne Support"]):
        subprocess.run([*build, *extra], check=True, capture_output=True, timeout=60)
    plain, team = sorted(tmp_path.glob("*.zip"), key=lambda p: len(p.name))
    assert (plain.name, team.name) == ("LocalFlow-Lite.zip", "LocalFlow-Lite-team.zip")  # the README links to the first one
    with zipfile.ZipFile(plain) as a, zipfile.ZipFile(team) as b:
        more = set(b.namelist()) - set(a.namelist())
        assert [n.split("/")[1] for n in more] == ["team.txt"] and b.read(more.pop()).decode() == "Söhne Support"
        assert not [n for n in a.namelist() if n.endswith("team.txt")]


@pytest.mark.parametrize("package, full", [("onnxruntime_gpu-1.24.4.dist-info", True), ("onnxruntime-1.24.4.dist-info", False)])
def test_the_full_version_is_not_replaced(tmp_path, package, full):
    (tmp_path / ".venv" / "Lib" / "site-packages" / package).mkdir(parents=True)
    function = re.search(r"^function Test-FullVersion.*$", SETUP.read_text(encoding="utf-8"), re.M)[0]
    done = subprocess.run([str(POWERSHELL), "-NoProfile", "-Command", f"{function}; Test-FullVersion $env:TEST_PROGRAM"], capture_output=True,
                          text=True, timeout=60, env={**os.environ, "TEST_PROGRAM": str(tmp_path)})
    assert done.stdout.strip() == str(full), done.stderr
