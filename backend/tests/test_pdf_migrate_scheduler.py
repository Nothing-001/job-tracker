import stat
import sys
from datetime import timedelta

import pytest
from sqlalchemy import inspect, text

from .conftest import register

PDF = b"%PDF-1.4\n% tiny test pdf\n"


# ------------------------------------------------------------------ PDFs
def test_pdf_upload_download_and_validation(client, settings):
    h = register(client)
    r = client.post("/api/resumes", json={"name": "ML resume", "content": "plain text"}, headers=h).json()
    bad = client.post(f"/api/resumes/{r['id']}/pdf", files={"file": ("cv.pdf", b"not a pdf", "application/pdf")}, headers=h)
    assert bad.status_code == 422
    ok = client.post(f"/api/resumes/{r['id']}/pdf", files={"file": ("cv.pdf", PDF, "application/pdf")}, headers=h)
    assert ok.status_code == 200 and ok.json()["pdf_path"]
    dl = client.get(f"/api/resumes/{r['id']}/pdf", headers=h)
    assert dl.content == PDF and dl.headers["content-type"] == "application/pdf"
    other = register(client, "other@example.com")
    assert client.get(f"/api/resumes/{r['id']}/pdf", headers=other).status_code == 404
    settings(max_upload_bytes=10)
    assert client.post(f"/api/resumes/{r['id']}/pdf", files={"file": ("cv.pdf", PDF, "application/pdf")}, headers=h).status_code == 413


def test_stored_path_cannot_escape_data_dir(client, db):
    from app.models import ResumeVersion

    h = register(client)
    r = client.post("/api/resumes", json={"name": "x"}, headers=h).json()
    row = db.get(ResumeVersion, r["id"])
    row.pdf_path = "../../../../etc/passwd"
    db.commit()
    assert client.get(f"/api/resumes/{r['id']}/pdf", headers=h).status_code == 404


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shell-script stand-in for a LaTeX compiler")
def test_compile_latex_owner_only(client, settings, tmp_path):
    fake = tmp_path / "faketex"
    fake.write_text('#!/bin/sh\nfor a in "$@"; do f="$a"; done\nprintf "%%PDF-1.4 from %s" "$f" > "${f%.tex}.pdf"\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    settings(latex_compiler=str(fake))
    owner = register(client)
    friend = register(client, "friend@example.com")
    tex = client.post("/api/resumes", json={"name": "tex", "content": "\\documentclass{article}\\begin{document}Hi\\end{document}"}, headers=owner).json()
    txt = client.post("/api/resumes", json={"name": "txt", "content": "plain"}, headers=owner).json()
    assert client.post(f"/api/resumes/{txt['id']}/compile", headers=owner).status_code == 422
    r = client.post(f"/api/resumes/{tex['id']}/compile", headers=owner)
    assert r.status_code == 200, r.text
    assert client.get(f"/api/resumes/{tex['id']}/pdf", headers=owner).content.startswith(b"%PDF-1.4 from resume.tex")
    ftex = client.post("/api/resumes", json={"name": "t", "content": "\\documentclass{article}"}, headers=friend).json()
    assert client.post(f"/api/resumes/{ftex['id']}/compile", headers=friend).status_code == 403
    settings(latex_compiler="definitely-not-installed")
    assert "No LaTeX compiler" in client.post(f"/api/resumes/{tex['id']}/compile", headers=owner).json()["detail"]


# ------------------------------------------------------------------ schema upgrade
def test_upgrade_adds_missing_columns_and_keeps_data(tmp_path):
    from app.db import Base, make_engine
    from app.migrate import upgrade_schema

    url = f"sqlite:///{tmp_path / 'old.db'}"
    eng = make_engine(url)
    Base.metadata.create_all(eng)
    with eng.begin() as c:  # make it look like a database from the previous version
        c.execute(text("ALTER TABLE users DROP COLUMN token_version"))
        c.execute(text("ALTER TABLE resume_versions DROP COLUMN pdf_path"))
        c.execute(text("INSERT INTO users (email, name, password_hash, created_at) VALUES ('a@b.co', 'A', 'x', '2026-11-01')"))
    assert "token_version" not in {c["name"] for c in inspect(eng).get_columns("users")}
    added = upgrade_schema(eng)
    assert set(added) == {"users.token_version", "resume_versions.pdf_path"}
    with eng.connect() as c:
        assert c.execute(text("SELECT email, token_version FROM users")).one() == ("a@b.co", 0)
    assert upgrade_schema(eng) == []  # idempotent


# ------------------------------------------------------------------ scheduler
def test_scheduler_runs_only_due_jobs(client, session_factory, monkeypatch, db, settings):
    from app import scheduler
    from app.models import GmailAccount, User, UserSettings, utcnow
    from app.services.discovery import DiscoveryResult

    h = register(client)
    uid = db.query(User).one().id
    db.add_all([
        GmailAccount(user_id=uid, email="due@gmail.com", refresh_token_enc="x", status="ok"),
        GmailAccount(user_id=uid, email="fresh@gmail.com", refresh_token_enc="x", status="ok", last_synced_at=utcnow()),
        GmailAccount(user_id=uid, email="expired@gmail.com", refresh_token_enc="x", status="reauth"),
    ])
    db.commit()
    client.put("/api/settings/preferences", json={"greenhouse_boards": ["acme"]}, headers=h)
    synced, discovered = [], []
    monkeypatch.setattr(scheduler, "SessionLocal", session_factory)
    monkeypatch.setattr(scheduler, "sync_account", lambda db, acct, llm: synced.append(acct.email))
    monkeypatch.setattr(scheduler, "run_discovery",
                        lambda db, user, llm: discovered.append(user.id) or DiscoveryResult(0, 0, 0, []))
    assert scheduler.run_due_jobs() == {"synced": 1, "discovered": 1, "backed_up": 0, "summaries": 0, "alert_setup": 0, "restore_checked": 0}
    assert synced == ["due@gmail.com"] and discovered == [uid]
    us = db.get(UserSettings, uid)
    db.refresh(us)
    us.discovery_ran_at = utcnow() - timedelta(hours=1)
    db.commit()
    synced.clear()
    discovered.clear()
    scheduler.run_due_jobs()
    assert discovered == []  # ran an hour ago; the default interval is 12 hours
