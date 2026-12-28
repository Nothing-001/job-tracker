"""A throwaway Job Tracker for the website's end-to-end tests (frontend/e2e): its own database and data folder in a
temporary directory, no scheduler and no AI, one account and enough job postings for a few pages of Discover. Serves
the built website, so build it first: frontend/dist, or the folder FRONTEND_DIST names.

    python e2e_server.py --port 8765
"""

import os
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

PORT = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8765
EMAIL, PASSWORD = "e2e@example.com", "E2e-test-password-1"

tmp = tempfile.mkdtemp(prefix="jobtracker-e2e-")
os.environ.update(
    DATABASE_URL=f"sqlite:///{tmp}/e2e.db", DATA_DIR=f"{tmp}/data", SCHEDULER_ENABLED="false", BACKUP_MIRROR_DIR="",
    LLM_PROVIDER="anthropic_api", ANTHROPIC_API_KEY="", AI_BACKUPS="", ALLOW_REGISTRATION="false",
    JWT_SECRET="e2e-only-" + "s" * 48, LOGIN_ATTEMPTS_PER_MINUTE="200",  # every test signs in
)
sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn  # noqa: E402

from app.db import SessionLocal, engine  # noqa: E402
from app.migrate import run_migrations  # noqa: E402
from app.models import Application, JobPosting, ResumeVersion, Status, User, utcnow  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services.same import put_together  # noqa: E402
from app.user_settings import preferences_of  # noqa: E402

run_migrations(engine)
with SessionLocal() as db:
    user = User(email=EMAIL, name="E2E", password_hash=hash_password(PASSWORD))
    db.add(user)
    db.flush()
    db.add(ResumeVersion(user_id=user.id, name="Main", content="Python PyTorch machine learning backend APIs"))
    db.add(Application(user_id=user.id, company="Acme Robotics", role="ML Engineer", status=Status.applied,
                       applied_on=(utcnow() - timedelta(days=40)).date(), created_at=utcnow() - timedelta(days=40)))
    for i in range(12):
        good = i % 2 == 0
        db.add(JobPosting(
            user_id=user.id, source="lever:acme" if good else "adzuna", dedupe_key=f"e2e-{i}",
            title=f"Machine Learning Engineer {i}" if good else f"Sales Associate {i}", company=f"Company {i}",
            location="Noida, India", fetched_at=utcnow() - timedelta(days=i % 4),
            description=("Build ML systems in Python and PyTorch. " * 40) if good else "Cold calling and quotas. " * 5,
            keyword_score=70 - i if good else 30 - i,
        ))
    # Three pages of matches, best first by company number. The worst match of them all is the newest, and one has a last day.
    last_day = f" Apply before {utcnow() + timedelta(days=9):%d %B %Y}."
    for i in range(110):
        db.add(JobPosting(
            user_id=user.id, source="greenhouse:paged", dedupe_key=f"e2e-page-{i}", title="Backend Engineer", company=f"Paged {i}",
            location="Noida, India", fetched_at=utcnow(), posted_at=utcnow() - timedelta(days=20 - (i == 109) * 20, minutes=i),
            description="Build backend services in Python." + last_day * (i == 5), keyword_score=59 - i * 0.05,
        ))
    # Two that ask for more years than a fresher has, and an internship: each has its switch in Settings.
    for company, title, asks in (("Veteran 0", "Backend Engineer", "5+ years"), ("Veteran 1", "Backend Engineer", "5+ years"),
                                 ("Summer Labs", "Software Engineering Intern", "No")):
        db.add(JobPosting(
            user_id=user.id, source="lever:acme", dedupe_key=f"e2e-{company}", title=title, company=company,
            location="Noida, India", fetched_at=utcnow(), posted_at=utcnow() - timedelta(days=3), keyword_score=60,
            description=f"Build backend services. {asks} experience.",
        ))
    # One job that a job board and the company's own site list, each in its own words.
    for source, title, url in (("lever:twice", "Platform Engineer", "https://jobs.lever.co/twice/7b352691-118c-47ff-a4d2-14fe1b33617d"),
                               ("serpapi", "Hiring: Platform Engineer (Noida)", "https://jobboard.example/platform-engineer")):
        db.add(JobPosting(user_id=user.id, source=source, dedupe_key=f"e2e-{source}", title=title, company="Twice Labs", url=url,
                          location="Noida, India", fetched_at=utcnow(), posted_at=utcnow() - timedelta(days=3), keyword_score=58))
    put_together(db, user, preferences_of(db, user))
    db.commit()

uvicorn.run("app.main:app", host="127.0.0.1", port=PORT, log_level="warning")
