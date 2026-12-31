"""What runs on GitHub (.github/workflows): the tests on every pull request, and on main only for what they haven't seen."""

import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from shutil import which

import pytest

MAIN = Path(__file__).parents[2] / ".github" / "workflows" / "main.yml"


def _bash() -> str:
    """On Windows the one that comes with Git: the one Windows has starts Linux."""
    git = Path(which("git") or "git")
    return next((str(b) for up in git.parents if (b := up / "bin" / "bash.exe").exists()), "bash") if sys.platform == "win32" else "bash"


@pytest.mark.parametrize(("case", "passed", "already"), [
    ("merged", "echo 1", True), ("merged", "echo 0", False), ("merged", "exit 1", False),  # its tests passed, didn't, or GitHub doesn't say
    ("main had moved on", "echo 1", False), ("pushed", "echo 1", False),
])
def test_only_a_merge_whose_very_files_passed_isnt_tested_again(tmp_path, case, passed, already):
    repo, bin_, out = tmp_path / "repo", tmp_path / "bin", tmp_path / "output"
    repo.mkdir()
    bin_.mkdir()
    out.touch()
    gh = bin_ / "gh"
    gh.write_text(f'#!/bin/sh\necho "$@" >> "$ASKED"\n{passed}\n', encoding="utf-8", newline="\n")
    gh.chmod(0o755)

    def git(*args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args], cwd=repo, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(name: str) -> str:
        (repo / name).write_text(name, encoding="utf-8")
        git("add", name)
        git("commit", "-m", name)
        return git("rev-parse", "HEAD")

    git("init", "-b", "main")
    commit("start")
    git("checkout", "-b", "change")
    head = commit("change")
    git("checkout", "main")
    if case == "main had moved on":
        commit("other")
    if case == "pushed":
        commit("pushed")
    else:
        git("merge", "--no-ff", "-m", "Merge pull request #1", "change")

    step = re.search(r"^( +)run: \|\n((?:\1  .*\n)+)", MAIN.read_text(encoding="utf-8"), re.M)
    env = os.environ | {"PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "ASKED": str(tmp_path / "asked"), "GITHUB_OUTPUT": str(out),
                        "GITHUB_REPOSITORY": "o/r"}
    subprocess.run([_bash(), "-e", "-c", textwrap.dedent(step[2])], cwd=repo, env=env, check=True, capture_output=True, timeout=60)
    assert out.read_text(encoding="utf-8") == ("already=true\n" if already else "")
    if case == "merged":
        assert f"head_sha={head}" in (tmp_path / "asked").read_text(encoding="utf-8")
