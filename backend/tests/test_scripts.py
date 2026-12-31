"""The scripts you double-click, at the top of the project and in scripts/, find what they use from where they are."""

import json
import logging.config
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
SCRIPTS = sorted(p for folder in (ROOT, ROOT / "scripts", ROOT / "backend") for p in folder.iterdir() if p.suffix in (".cmd", ".vbs"))


def _from(folder: Path, path: str) -> Path:
    return (folder / path.replace("\\", "/").lstrip("/")).resolve()


def _paths(script: Path, text: str) -> list[Path]:
    """What a script names by its place: %~dp0... in a .cmd, and here & "..." in a .vbs."""
    if script.suffix == ".cmd":
        return [_from(script.parent, p) for p in re.findall(r"%~dp0([^\"\s]*(?: [^\"]*)?)\"", text)]
    here, up = script, re.search(r"^here = (.*)$", text, re.M)
    assert up
    for _ in range(up[1].count("GetParentFolderName(")):
        here = here.parent
    return [_from(here, p) for p in re.findall(r"here & \"([^\"]+)\"", text)]


def test_a_link_is_turned_off_the_way_tailscale_accepts():
    """Tailscale refuses "funnel --bg 8000 off", and the script used to say the public link was off when it wasn't."""
    off = [line for s in SCRIPTS for line in s.read_text(encoding="utf-8").splitlines() if '"%TS%"' in line and " off" in line]
    assert len(off) == 3 and all("--https=443 off" in line for line in off)


def test_there_are_scripts_to_check():
    assert {"Install Job Tracker.cmd", "Restart Job Tracker.cmd", "Start in background.vbs", "Reset password.cmd"} <= {s.name for s in SCRIPTS}


def test_a_new_computer_gets_the_python_that_the_checks_run_on():
    ci, installer, readme = ((ROOT / f).read_text(encoding="utf-8") for f in (".github/workflows/ci.yml", "Install Job Tracker.cmd", "README.md"))
    tested = set(re.findall(r'python-version: "([\d.]+)"', ci))
    assert len(tested) == 1 and set(re.findall(r'"py -([\d.]+)"', installer)) == tested
    assert set(re.findall(r"downloads/latest/python([\d.]+)", installer + readme)) == tested


def test_the_log_says_when(capsys):
    """Its lines had no time, so nobody could tell a problem of today from one of last week."""
    started = (ROOT / "backend/start-api-background.cmd").read_text(encoding="utf-8")
    config = json.loads((ROOT / "backend" / re.search(r"--log-config (\S+) ", started)[1]).read_text(encoding="utf-8"))
    log = logging.getLogger("uvicorn")
    before = log.handlers[:], log.level, log.propagate
    try:
        logging.config.dictConfig(config)
        logging.getLogger("uvicorn.error").info("Application startup complete.")
        logging.getLogger("uvicorn.error").debug("a detail")
    finally:
        log.handlers[:], log.level, log.propagate = before
    assert re.fullmatch(r"\[\d\d-\d\d-\d{4} \d\d:\d\d:\d\d\] INFO:     Application startup complete\.\n", capsys.readouterr().err)


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda s: s.name)
def test_a_script_has_windows_line_endings(script):
    """With others, a batch file can miss its own labels. Git keeps them as they are (.gitattributes), so GitHub's ZIP has them, too."""
    assert b"\n" not in script.read_bytes().replace(b"\r\n", b"")


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda s: s.name)
def test_every_file_a_script_names_is_there(script):
    for path in _paths(script, script.read_text(encoding="utf-8")):
        assert path.exists(), f"{script.name} points at {path}"


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda s: s.name)
def test_a_script_runs_the_apps_programs_from_backend(script):
    """python -m app.... finds the app only in backend. Private link once ran it from the project folder, so it always
    thought the link was off and could never turn it off."""
    text = script.read_text(encoding="utf-8")
    programs = re.findall(r"-m app\.(\w+)", text)
    if programs:
        moved = re.search(r"^cd /d \"%~dp0([^\"]*)\"", text, re.M)
        assert moved and _from(script.parent, moved[1]) == ROOT / "backend", f"{script.name} doesn't go to backend first"
        assert text.index(moved[0]) < text.index("-m app.")
        assert all((ROOT / "backend/app" / f"{name}.py").is_file() for name in programs)
