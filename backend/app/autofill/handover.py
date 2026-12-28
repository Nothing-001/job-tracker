"""The files that the app and the window's process pass each other. Each is written whole or not at all, because the other side reads it every
second or two."""

import json
import os
import time
from pathlib import Path


def write(path: Path, content: dict) -> None:
    part = path.with_suffix(".part")
    part.write_text(json.dumps(content, indent=2), encoding="utf-8")
    for _ in range(20):
        try:
            os.replace(part, path)
            return
        except PermissionError:  # Windows: it's being read this very moment
            time.sleep(0.05)


def read(path: Path) -> dict | None:
    """None when it isn't there."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
