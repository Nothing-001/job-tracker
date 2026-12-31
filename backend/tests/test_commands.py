"""The app's own commands do nothing they weren't asked for: `app.deps --help` once installed packages (commands.asked)."""

import importlib
import re
from pathlib import Path

import pytest

from app import commands

APP = Path(commands.__file__).parent
# Each command, what starts it, and the first thing its work asks for.
COMMANDS = {
    "alert_setup": ("main", "run"), "backup": ("main", "backup_if_due"), "check_restore": ("main", "newest_copy"), "deps": ("main", "install"),
    "rotate_secrets": ("main", "app_running"), "webui": ("main", "build"),
}
# These take no options, and look for some before they're started.
WITHOUT = {"check_ai", "check_public_link", "public_link", "reset_password"}
OWN_WAY = {"check_sources"}  # argparse, with options that take values


@pytest.mark.parametrize(("option", "ends"), [("--help", 0), ("--nonsense", 2), ("nonsense", 2)])
@pytest.mark.parametrize("name", COMMANDS)
def test_a_command_does_nothing_it_wasnt_asked_for(name, option, ends, monkeypatch, capsys):
    if name == "check_restore" and option == "nonsense":
        pytest.skip("it takes the name of a file")
    module, (start, work) = importlib.import_module(f"app.{name}"), COMMANDS[name]
    monkeypatch.setattr(module, work, lambda *a, **k: pytest.fail(f"app.{name} {option} went to work"))
    monkeypatch.setattr("sys.argv", [name, option])
    with pytest.raises(SystemExit) as end:
        getattr(module, start)()
    assert end.value.code == ends
    said = capsys.readouterr()
    assert "nonsense" in said.err if ends else "usage:" in said.out


def test_every_command_asks_which_options_it_has():
    found = {f.stem for f in APP.glob("*.py") if re.search(r'^if __name__ == "__main__":', f.read_text(encoding="utf-8"), re.M)}
    assert found == {*COMMANDS, *WITHOUT, *OWN_WAY}
    for name in WITHOUT:
        assert 'if __name__ == "__main__":\n    asked(__doc__)\n' in (APP / f"{name}.py").read_text(encoding="utf-8")


def test_an_option_is_asked_for_by_its_whole_name():
    args = commands.asked("What it does.", "--if-stale", file=True, argv=["--if-stale", "a.db"])
    assert (args.if_stale, args.file) == (True, "a.db")
    assert commands.asked(None, "--if-stale", argv=[]).if_stale is False
    with pytest.raises(SystemExit):
        commands.asked(None, "--if-stale", argv=["--if"])
