"""Install the Python packages the app needs, at the pinned versions, when either list changed since the last start.

requirements.txt says which packages the app needs; constraints.txt pins the exact version of each one (and of the
packages they need in turn), so a rebuild on another computer gets the versions known to work, not whatever was
released last week. The start scripts run `python -m app.deps --if-stale` first, so an update that adds a package
needs no manual step: the next start installs it, once. The two files' hash is kept in data/requirements.sha256.

To upgrade a package on purpose: install the new version, run the tests, then `python -m app.deps --freeze` to
write the versions installed here into constraints.txt (packages not installed here, such as the Linux-only
uvloop or the code checkers, keep their lines).
"""

import hashlib
import re
import subprocess
import sys
from pathlib import Path

from .commands import asked

BACKEND = Path(__file__).resolve().parents[1]
REQUIREMENTS = BACKEND / "requirements.txt"
CONSTRAINTS = BACKEND / "constraints.txt"
NOT_PINNED = {"pip", "setuptools", "wheel"}  # the installer's own tools
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)\s*$")


def stamp_file() -> Path:
    from .config import get_settings

    return get_settings().data_path / "requirements.sha256"


def digest() -> str:
    h = hashlib.sha256(REQUIREMENTS.read_bytes())
    if CONSTRAINTS.is_file():
        h.update(b"\0" + CONSTRAINTS.read_bytes())
    return h.hexdigest()


def stale() -> bool:
    f = stamp_file()
    return not f.is_file() or f.read_text().strip() != digest()


def install_command() -> list[str]:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(REQUIREMENTS)]
    if CONSTRAINTS.is_file():
        cmd += ["-c", str(CONSTRAINTS)]
    return cmd


def install() -> bool:
    print("Installing the Python packages this version needs (once)...", flush=True)
    done = subprocess.run(install_command(), cwd=BACKEND, check=False)
    if done.returncode != 0:
        print("Installing packages failed (is the internet reachable?). It's tried again on the next start.", flush=True)
        return False
    f = stamp_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(digest())
    return True


def normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def freeze(path: Path = CONSTRAINTS, installed: dict[str, str] | None = None) -> dict[str, str]:
    """Rewrite the pins with the versions installed in this environment, keeping the comment at the top and the
    lines for packages that aren't installed here. Returns {package: (old version →) new version} that changed."""
    from importlib.metadata import distributions

    if installed is None:
        installed = {normalise(d.metadata["Name"]): d.version for d in distributions() if d.metadata["Name"]}
    header: list[str] = []
    pins: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        m = PIN.match(line)
        if m:
            pins[normalise(m[1])] = m[2]
        elif not pins:
            header.append(line)
    changed = {}
    for name, version in installed.items():
        if name in NOT_PINNED or pins.get(name) == version:
            continue
        changed[name] = f"{pins[name]} -> {version}" if name in pins else version
        pins[name] = version
    path.write_text("\n".join([*header, *(f"{n}=={v}" for n, v in sorted(pins.items()))]) + "\n", encoding="utf-8")
    return changed


def main(argv: list[str] | None = None) -> int:
    args = asked(__doc__, "--if-stale", "--freeze", argv=argv)
    if args.freeze:
        changed = freeze()
        for name, what in sorted(changed.items()):
            print(f"  {name} {what}")
        print(f"constraints.txt: {len(changed) or 'no'} change{'' if len(changed) == 1 else 's'}.")
        return 0
    if args.if_stale and not stale():
        return 0
    return 0 if install() else 1


if __name__ == "__main__":
    raise SystemExit(main())
