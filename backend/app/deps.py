"""Install the Python packages requirements.txt lists, when it changed since the last start.

The start scripts run `python -m app.deps --if-stale` first, so an update that adds a package (Alembic, numpy)
needs no manual step: the next start installs it, once. The file's hash is kept in data/requirements.sha256.
"""

import hashlib
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REQUIREMENTS = BACKEND / "requirements.txt"


def stamp_file() -> Path:
    from .config import get_settings

    return get_settings().data_path / "requirements.sha256"


def digest() -> str:
    return hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()


def stale() -> bool:
    f = stamp_file()
    return not f.is_file() or f.read_text().strip() != digest()


def install() -> bool:
    print("Installing the Python packages this version needs (once)...", flush=True)
    done = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r",
                           str(REQUIREMENTS)], cwd=BACKEND, check=False)
    if done.returncode != 0:
        print("Installing packages failed (is the internet reachable?). It's tried again on the next start.", flush=True)
        return False
    f = stamp_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(digest())
    return True


def main(argv: list[str]) -> int:
    if "--if-stale" in argv and not stale():
        return 0
    return 0 if install() else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
