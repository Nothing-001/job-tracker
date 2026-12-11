"""The pages' Content-Security-Policy, and first-visit requests racing to create the settings row."""

import base64
import hashlib

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import webui
from app.models import User, UserSettings, utcnow
from app.user_settings import get_user_settings


def _site(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<!doctype html><div id="root"></div><script type="module" src="/assets/app.js"></script>')
    (dist / "offline.html").write_text("<style>body{color:red}</style><p>Offline</p><script>check()</script>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    app = FastAPI()
    webui.mount(app, dist)
    return TestClient(app)


def _sha(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


def test_every_page_gets_a_strict_policy(tmp_path):
    site = _site(tmp_path)
    for path in ("/", "/discover", "/settings?tab=connections"):
        policy = site.get(path).headers["content-security-policy"]
        assert "script-src 'self';" in policy and "frame-ancestors 'none'" in policy and "object-src 'none'" in policy
        assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    assert "content-security-policy" not in site.get("/assets/app.js").headers  # only documents need one


def test_the_offline_page_allows_exactly_its_own_inline_code(tmp_path):
    policy = _site(tmp_path).get("/offline.html").headers["content-security-policy"]
    assert f"script-src 'self' {_sha('check()')};" in policy
    assert f"style-src 'self' {_sha('body{color:red}')};" in policy


def test_the_real_offline_page_hashes_both_of_its_blocks():
    scripts, styles = webui.inline_hashes((webui.FRONTEND / "public" / "offline.html").read_text(encoding="utf-8"))
    assert len(scripts) == 1 and len(styles) == 1


def test_racing_first_requests_share_one_settings_row(db, session_factory, monkeypatch):
    user = User(email="a@b.co", name="A", password_hash="x", created_at=utcnow())
    db.add(user)
    db.commit()
    other = session_factory()  # another request created the row first
    other.add(UserSettings(user_id=user.id, profile={}, answers=[], preferences={"min_score": 60}))
    other.commit()
    real_get, misses = db.get, []

    def stale_get(cls, ident, **kw):  # this request looked before that row existed
        if cls is UserSettings and not misses:
            misses.append(1)
            return None
        return real_get(cls, ident, **kw)

    monkeypatch.setattr(db, "get", stale_get)
    us = get_user_settings(db, user)
    db.commit()
    assert misses and us.preferences == {"min_score": 60}


def test_packages_are_installed_once_per_requirements_change(monkeypatch):
    from app import deps

    runs = []

    class Done:
        returncode = 0

    monkeypatch.setattr(deps.subprocess, "run", lambda cmd, **kw: runs.append(cmd) or Done())
    assert deps.stale()
    assert deps.main(["--if-stale"]) == 0 and len(runs) == 1 and runs[0][1:4] == ["-m", "pip", "install"]
    assert not deps.stale() and deps.main(["--if-stale"]) == 0 and len(runs) == 1  # nothing changed: nothing to do
