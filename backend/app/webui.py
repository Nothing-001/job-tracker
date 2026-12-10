"""The website, served by the API process itself, so the whole app runs as one program at http://localhost:8000.

`python -m app.webui` builds the website (frontend/dist) when it's missing or older than its source, which is what
the start scripts run first. For working on the website itself, `npm run dev` in frontend/ still serves it on
port 5173 with live reload, talking to this API.
"""

import mimetypes
import shutil
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
_SOURCES = ("src", "public", "index.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json",
            "tsconfig.app.json", "tsconfig.node.json")
_NOT_PAGES = ("api", "docs", "redoc", "openapi.json")  # never answered with the website
_ALWAYS_FRESH = {"sw.js", "manifest.webmanifest", "offline.html"}
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")  # Windows can map .js to text/plain, which browsers refuse to run


def mount(app: FastAPI, dist: Path) -> None:
    """Serve the built website: its files as they are, and index.html for every page address (/discover, ...)."""
    root = dist.resolve()
    index = root / "index.html"
    if (root / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=root / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        if path.split("/", 1)[0] in _NOT_PAGES:
            raise HTTPException(404, "Not found")
        f = (root / path).resolve()
        if path and f.is_file() and root in f.parents:
            # The service worker, app manifest and offline page keep their names across builds: always revalidated.
            return FileResponse(f, headers={"Cache-Control": "no-cache"} if path in _ALWAYS_FRESH else None)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})  # a new build shows on the next load


def _newest(frontend: Path) -> float:
    newest = 0.0
    for name in _SOURCES:
        p = frontend / name
        if p.is_file():
            newest = max(newest, p.stat().st_mtime)
        elif p.is_dir():
            newest = max([newest, *(f.stat().st_mtime for f in p.rglob("*") if f.is_file())])
    return newest


def stale(frontend: Path = FRONTEND) -> bool:
    index = frontend / "dist" / "index.html"
    return not index.is_file() or _newest(frontend) > index.stat().st_mtime


def build(frontend: Path = FRONTEND) -> bool:
    npm = shutil.which("npm")
    if not npm:
        print("Node.js isn't installed, so the website can't be built. Install it from https://nodejs.org and start again.")
        return False
    steps = ([[npm, "install", "--no-audit", "--no-fund"]] if not (frontend / "node_modules").is_dir() else []) + [
        [npm, "run", "build"]
    ]
    for step in steps:
        if subprocess.run(step, cwd=frontend).returncode != 0:
            print(f"'{' '.join(step[1:])}' failed (see above). The last working version of the website is still served.")
            return False
    return True


def main(argv: list[str]) -> int:
    if "--if-stale" in argv and not stale():
        return 0
    print("Building the website (once after each update, about a minute)...")
    ok = build()
    print("Website ready." if ok else "")
    return 0  # the API starts either way


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
