"""python -m app.autofill <payload.json> [--no-wait]   (started by the API; you don't need to run this)."""

import json
import sys
from pathlib import Path

from .runner import run


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = Path(sys.argv[1])
    payload = json.loads(path.read_text(encoding="utf-8"))
    path.unlink(missing_ok=True)  # it holds your profile; don't leave it lying around
    result = run(payload, wait_for_close="--no-wait" not in sys.argv)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
