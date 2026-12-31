"""The website, served by the API process itself, so the whole app runs as one program at http://localhost:8000.

`python -m app.webui` builds the website (frontend/dist) when it's missing or older than its source, which is what
the start scripts run first. It installs the website's packages before that when their list changed since they were
last installed, as deps.py does for the Python ones. For working on the website itself, `npm run dev` in frontend/
still serves it on port 5173 with live reload, talking to this API.
"""

import base64
import hashlib
import mimetypes
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .commands import asked

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
_SOURCES = ("src", "public", "index.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json",
            "tsconfig.app.json", "tsconfig.node.json")
_NOT_PAGES = ("api", "docs", "redoc", "openapi.json")  # never answered with the website
_ALWAYS_FRESH = {"sw.js", "manifest.webmanifest", "offline.html"}

# The pages' Content-Security-Policy. Scripts, styles, API calls, the service worker and the manifest may come only
# from this server; images also from data: (the tab icon) and blob: (files you download); nothing may put the app
# in a frame. A script injected into a page (say, through a job description) can't run, so it can't read your
# sign-in token. Inline <script>/<style> blocks are allowed only by the hash of their exact text (offline.html).
PAGE_POLICY = ("default-src 'self'; script-src 'self'{scripts}; style-src 'self'{styles}; img-src 'self' data: blob:; "
               "font-src 'self'; connect-src 'self'; worker-src 'self'; manifest-src 'self'; object-src 'none'; "
               "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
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
        if not (path and f.is_file() and root in f.parents):
            f = index  # every page address gets the app; a new build shows on the next load
        headers = {}
        if f == index or f.name in _ALWAYS_FRESH:
            # The service worker, app manifest and offline page keep their names across builds: always revalidated.
            headers["Cache-Control"] = "no-cache"
        if f.suffix == ".html":
            headers["Content-Security-Policy"] = page_policy(f, f.stat().st_mtime)
        return FileResponse(f, headers=headers or None)


def inline_hashes(html: str) -> tuple[list[str], list[str]]:
    """CSP hash sources for a page's inline <script> and <style> blocks, as the browser computes them."""
    def digest(text: str) -> str:
        return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"

    scripts = re.findall(r"<script\b(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S | re.I)
    styles = re.findall(r"<style\b[^>]*>(.*?)</style>", html, re.S | re.I)
    return [digest(s) for s in scripts if s.strip()], [digest(s) for s in styles if s.strip()]


@lru_cache(maxsize=16)
def page_policy(page: Path, mtime: float) -> str:  # mtime: a rebuilt page gets its new hashes
    scripts, styles = inline_hashes(page.read_text(encoding="utf-8"))
    return PAGE_POLICY.format(scripts="".join(" " + s for s in scripts), styles="".join(" " + s for s in styles))


def _newest(frontend: Path) -> float:
    newest = 0.0
    for name in _SOURCES:
        p = frontend / name
        if p.is_file():
            newest = max(newest, p.stat().st_mtime)
        elif p.is_dir():
            newest = max([newest, *(f.stat().st_mtime for f in p.rglob("*") if f.is_file())])
    return newest


def _package_lists(frontend: Path) -> str:
    """The website's package lists as they are now, as one hash."""
    h = hashlib.sha256()
    for name in ("package.json", "package-lock.json"):
        f = frontend / name
        h.update(name.encode() + b"\0" + (f.read_bytes() if f.is_file() else b""))
    return h.hexdigest()


def _installed(frontend: Path) -> Path:
    """Where the hash of the lists last installed is kept: beside the packages, so it goes when they do."""
    return frontend / "node_modules" / ".installed.sha256"


def packages_changed(frontend: Path = FRONTEND) -> bool:
    f = _installed(frontend)
    return not f.is_file() or f.read_text().strip() != _package_lists(frontend)


def stale(frontend: Path = FRONTEND) -> bool:
    """The website needs building: never built, older than its source, or its packages aren't the ones it asks for.
    (With no packages at all it was built somewhere else, so there's nothing here to compare.)"""
    index = frontend / "dist" / "index.html"
    if not index.is_file() or _newest(frontend) > index.stat().st_mtime:
        return True
    return (frontend / "node_modules").is_dir() and packages_changed(frontend)


def install(npm: str, frontend: Path) -> bool:
    if subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=frontend, check=False).returncode != 0:
        return False
    _installed(frontend).parent.mkdir(exist_ok=True)
    _installed(frontend).write_text(_package_lists(frontend))  # after: npm may have tidied the lock file
    return True


def build(frontend: Path = FRONTEND) -> bool:
    npm = shutil.which("npm")
    if not npm:
        print("Node.js isn't installed, so the website can't be built. Install it from https://nodejs.org and start again.")
        return False
    if packages_changed(frontend) and not install(npm, frontend):
        print("Installing the website's packages failed (is the internet reachable?). It's tried again on the next start.")
        if not (frontend / "node_modules").is_dir():
            return False  # nothing to build with; with the packages from last time, the build may still work
    if subprocess.run([npm, "run", "build"], cwd=frontend, check=False).returncode != 0:
        there = (frontend / "dist" / "index.html").is_file()
        print("Building the website failed (see above)." + (" The last working version is still served." if there else ""))
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    if asked(__doc__, "--if-stale", argv=argv).if_stale and not stale():
        return 0
    print("Building the website (once after each update, about a minute)...")
    if build(FRONTEND):
        print("Website ready.")
    return 0 if (FRONTEND / "dist" / "index.html").is_file() else 1  # the last one that worked will do


if __name__ == "__main__":
    sys.exit(main())
