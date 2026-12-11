"""The website, served by the API process itself, so the whole app runs as one program at http://localhost:8000.

`python -m app.webui` builds the website (frontend/dist) when it's missing or older than its source, which is what
the start scripts run first. For working on the website itself, `npm run dev` in frontend/ still serves it on
port 5173 with live reload, talking to this API.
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
        if subprocess.run(step, cwd=frontend, check=False).returncode != 0:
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
