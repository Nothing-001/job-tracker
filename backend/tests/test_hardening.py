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
    assert runs[0][-2:] == ["-c", str(deps.CONSTRAINTS)]  # at the pinned versions
    assert not deps.stale() and deps.main(["--if-stale"]) == 0 and len(runs) == 1  # nothing changed: nothing to do


def test_every_package_the_app_needs_is_pinned():
    """Each package in requirements.txt (and requirements-dev.txt) has an exact version in constraints.txt."""
    import re

    from app import deps

    pins = {deps.normalise(m[1]) for line in deps.CONSTRAINTS.read_text().splitlines() if (m := deps.PIN.match(line))}
    wanted = set()
    for f in (deps.REQUIREMENTS, deps.BACKEND / "requirements-dev.txt"):
        for line in f.read_text().splitlines():
            m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", line.strip())
            if m and not line.startswith("-"):
                wanted.add(deps.normalise(m[1]))
    assert wanted and wanted <= pins, sorted(wanted - pins)


def test_freezing_records_installed_versions_and_keeps_the_rest(tmp_path):
    from app import deps

    f = tmp_path / "constraints.txt"
    f.write_text("# header\n# kept\nfastapi==0.1\nuvloop==0.24.0\n")
    changed = deps.freeze(f, installed={"fastapi": "0.2", "pip": "26.0", "numpy": "2.5.5"})
    assert changed == {"fastapi": "0.1 -> 0.2", "numpy": "2.5.5"}
    assert f.read_text() == "# header\n# kept\nfastapi==0.2\nnumpy==2.5.5\nuvloop==0.24.0\n"
