"""The website as an installable phone app: its files are served right, and they fit together."""

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import webui

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_app_files_are_served_fresh_with_the_right_types(tmp_path):
    dist = tmp_path / "dist"
    (dist / "icons").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (dist / "sw.js").write_text("self.addEventListener('push', () => {})")
    (dist / "manifest.webmanifest").write_text('{"name": "Job Tracker"}')
    (dist / "offline.html").write_text("<html>offline</html>")
    (dist / "icons" / "icon-192.png").write_bytes(b"\x89PNG")
    app = FastAPI()
    webui.mount(app, dist)
    c = TestClient(app)
    sw = c.get("/sw.js")
    assert sw.headers["content-type"].startswith(("text/javascript", "application/javascript"))
    manifest = c.get("/manifest.webmanifest")
    assert manifest.headers["content-type"].startswith("application/manifest+json") and manifest.json()["name"] == "Job Tracker"
    for path in ("/sw.js", "/manifest.webmanifest", "/offline.html"):
        assert c.get(path).headers["cache-control"] == "no-cache", path  # a new version is picked up on the next visit
    icon = c.get("/icons/icon-192.png")
    assert icon.headers["content-type"] == "image/png" and "cache-control" not in icon.headers


def test_the_manifest_service_worker_and_page_fit_together():
    public = FRONTEND / "public"
    manifest = json.loads((public / "manifest.webmanifest").read_text())
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/" and manifest["name"]
    sizes = {(i["sizes"], i.get("purpose", "any")) for i in manifest["icons"]}
    assert {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= sizes  # what browsers need to install
    for icon in manifest["icons"]:
        assert (public / icon["src"].lstrip("/")).is_file(), icon["src"]
    sw = (public / "sw.js").read_text()
    assert "'/offline.html'" in sw and (public / "offline.html").is_file()
    assert "startsWith('/api/')" in sw  # data is never cached or answered by the worker
    for name in ("icon-192.png", "badge-96.png"):
        assert f"/icons/{name}" in sw and (public / "icons" / name).is_file()
    index = (FRONTEND / "index.html").read_text()
    assert 'rel="manifest" href="/manifest.webmanifest"' in index and "/icons/apple-touch-icon.png" in index
    assert (public / "icons" / "apple-touch-icon.png").is_file()
