"""Shared test setup.

Tests never touch your real database: DATABASE_URL is pointed at a throwaway database before the app is
imported, and each test gets its own database file in a temporary folder. To run the same suite against Postgres:

    TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/jobtracker_test pytest

Every table in that database is dropped between tests, so use a dedicated test database.
"""

import atexit
import os
import re
import shutil
import tempfile

TEST_DB = os.environ.get("TEST_DATABASE_URL")
os.environ["DATABASE_URL"] = TEST_DB or "sqlite://"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["ALLOW_REGISTRATION"] = "true"  # many tests use a second account; test_hosting checks the closed default
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="jobtracker-test-data-")
atexit.register(shutil.rmtree, os.environ["DATA_DIR"], ignore_errors=True)
os.environ["BACKUP_MIRROR_DIR"] = ""  # tests never copy anything into your OneDrive
os.environ["AUTOFILL_HEADLESS"] = "true"
# Never call a real model from tests: AI is "unavailable" unless a test substitutes a fake LLM.
os.environ["LLM_PROVIDER"] = "anthropic_api"
os.environ["ANTHROPIC_API_KEY"] = ""
# A key in your .env never reaches a test (and never spends a search): every job source that needs a key starts
# without one, and a test that wants one sets it with the `settings` fixture.
SOURCE_KEYS = ("JSEARCH_API_KEY", "SERPAPI_API_KEY", "JOOBLE_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY", "APIFY_TOKEN")
for _name in SOURCE_KEYS:
    os.environ[_name] = ""
os.environ["AI_BACKUPS"] = ""  # ...nor a real free backup (Groq, OpenRouter, Cloudflare), whatever .env says
PASSWORD = "Tr4cker-test-pass"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import main, security  # noqa: E402
from app.autofill import runner  # noqa: E402
from app.db import Base, SessionLocal, make_engine  # noqa: E402
from app.db import engine as app_engine  # noqa: E402
from app.llm import LLM, get_llm  # noqa: E402
from app.main import app  # noqa: E402
from app.migrate import _apply, _config, run_migrations  # noqa: E402
from app.ratelimit import limiter  # noqa: E402

from .made_up_web import BLOG, BROWSER, COMPANY, ROLE, Web, window  # noqa: E402

# Hashing a password takes a quarter of a second on purpose, and nearly every test makes an account. Tests hash with the
# fewest rounds instead (test_security checks the real setting).
REAL_HASHER, REAL_DUMMY = security.password_hash, security._DUMMY_HASH
security.password_hash = security.PasswordHash((security.BcryptHasher(rounds=4),))
security._DUMMY_HASH = security.password_hash.hash("nobody's password")


@pytest.fixture(autouse=True)
def _polite_fetching_without_waits(monkeypatch, tmp_path):
    """Discovery spaces out requests to each site; tests talk to mocks, so no waiting, no cached robots.txt, and no site
    left alone because of another test."""
    from app.services import sources as S

    monkeypatch.setattr(S.polite, "WAITS_FILE", tmp_path / "site-waits.json")
    monkeypatch.setattr(S.polite, "HOST_INTERVALS", {})
    for wait in ("MIN_INTERVAL", "WORKDAY_INTERVAL", "WORKDAY_PAUSE", "MAX_CRAWL_DELAY", "RETRY_429_DEFAULT"):
        monkeypatch.setattr(S.polite, wait, 0.0)
    S.reset_politeness()
    yield
    S.reset_politeness()


@pytest.fixture(autouse=True)
def _nobody_rests(monkeypatch):
    """An AI provider that hit its limit in one test takes requests again in the next."""
    from app import llm

    monkeypatch.setattr(llm, "_resting", {})


@pytest.fixture(autouse=True)
def _no_tailscale(monkeypatch):
    """Tests never ask this computer's Tailscale for its public link: with the link on, links in the calendar feed
    and emails would carry the laptop's real address instead of the test server's. Tests that need a link fake it."""
    from app import public_link as PL

    monkeypatch.setattr(PL, "tailscale_exe", lambda: None)
    monkeypatch.setattr(PL, "_cache", (float("-inf"), (None, None)))


@pytest.fixture(scope="session")
def ready_database(tmp_path_factory):
    """A database with every table, made the way the app makes it. Each test gets a copy (on Postgres, fresh tables)."""
    file = tmp_path_factory.mktemp("ready") / "ready.db"
    engine = make_engine(f"sqlite:///{file}")
    run_migrations(engine)
    engine.dispose()
    return file


@pytest.fixture()
def session_factory(tmp_path, ready_database, monkeypatch):
    """The test's own database, which the app uses too: a request and a background job (a check, a review) each get their
    own connection to it, as they do in the app."""
    if TEST_DB:
        engine = make_engine(TEST_DB)
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        _apply(engine, _config(), lambda cfg: command.stamp(cfg, "head", purge=True))  # as made by the newest migration
    else:
        engine = make_engine(f"sqlite:///{shutil.copyfile(ready_database, tmp_path / 'test.db')}")
    monkeypatch.setattr(main, "engine", engine)
    SessionLocal.configure(bind=engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    SessionLocal.configure(bind=app_engine)
    if TEST_DB:
        Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db(session_factory):
    s = session_factory()
    yield s
    s.close()


@pytest.fixture()
def client(session_factory):
    limiter.reset()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def register(client, email="kush@example.com", password=PASSWORD):
    r = client.post("/api/auth/register", json={"email": email, "name": "Kush", "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def h(client):
    """A signed-in account: the headers its requests carry."""
    return register(client)


class FakeLLM(LLM):
    """The AI with one pretend provider, itself: well-formed output for whichever schema it's asked for."""

    name, label = "anthropic_api", "Fake AI"  # one that serves every account, in full-size batches

    def __init__(self):
        super().__init__([self])
        self.calls: list[str] = []

    def status(self):
        return True, "fake"

    def slot(self, task):
        return self.name

    def complete_json(self, system, prompt, schema, **kw):
        self.calls.append(prompt)
        props = schema["properties"]
        if "tailored_resume" in props:
            return {
                "tailored_resume": "TAILORED " + prompt[:20],
                "match_score_before": 55,
                "match_score_after": 78,
                "matched_keywords": ["python"],
                "missing_keywords": ["kubernetes"],
                "changes": [{"section": "Projects", "change": "moved RL first", "reason": "JD wants RL"}],
                "gaps": ["kubernetes"],
                "placeholders": [],
            }
        if "overall_score" in props:
            return {"overall_score": 72, "summary": "ok", "strengths": [], "issues": [], "bullet_rewrites": [],
                    "missing_sections": ["Skills"], "ats_notes": []}
        if "pitch" in props:
            return {"pitch": "hi", "focus_topics": [], "likely_questions": [], "project_deep_dive": [],
                    "behavioral": [], "questions_to_ask": []}
        if "subject" in props:
            return {"subject": "Application", "body": "Dear team"}
        return {"answer": "Because", "notes": ""}


class JobsAI(FakeLLM):
    """What the AI does with jobs. `asked` holds each request: "titles", "review" or "pay", and the ids of its jobs. What
    it answers about one job is a method to override."""

    def __init__(self):
        super().__init__()
        self.asked: list[tuple[str, list[int]]] = []

    def titles(self, job: int) -> dict:
        return {"score": 50}

    def review(self, job: int) -> dict:
        return {"score": 70, "summary": "fits", "reasons": [], "gaps": []}

    def pay(self, job: int) -> dict:
        return {"level": "fresher", "lpa_low": 8, "lpa_high": 12}

    def about(self, kind: str) -> list[list[int]]:
        """The jobs in each request of one kind."""
        return [ids for k, ids in self.asked if k == kind]

    def complete_json(self, system, prompt, schema, **kw):
        fields = schema["properties"].get("jobs", {}).get("items", {}).get("properties")
        if not fields:
            return super().complete_json(system, prompt, schema, **kw)
        self.calls.append(prompt)
        kind = "pay" if "lpa_low" in fields else "review" if "reasons" in fields else "titles"
        ids = [int(i) for i in re.findall(r"^(\d+) \| " if kind == "titles" else r"^<job id=(\d+)>", prompt, re.M)]
        self.asked.append((kind, ids))
        return {"jobs": [{"id": str(i), **getattr(self, kind)(i)} for i in ids]}


@pytest.fixture()
def fake_llm():
    f = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: f
    yield f
    app.dependency_overrides.pop(get_llm, None)


@pytest.fixture()
def settings(monkeypatch):
    """Patch settings for one test: settings(google_client_id="x", ...)."""
    from app.config import get_settings

    def patch(**kw):
        for k, v in kw.items():
            monkeypatch.setattr(get_settings(), k, v)
        return get_settings()

    return patch


# ------------------------------------------------------------------ fake Google
import base64 as _b64  # noqa: E402
import json as _json  # noqa: E402
from urllib.parse import parse_qs  # noqa: E402

import httpx  # noqa: E402


def b64url(text: str) -> str:
    return _b64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def gmail_message(mid, sender, subject, body, when_ms=1_795_000_000_000, thread=None, html=None):
    parts = [{"mimeType": "text/plain", "body": {"data": b64url(body)}}]
    if html:
        parts.append({"mimeType": "text/html", "body": {"data": b64url(html)}})
    return {
        "id": mid, "threadId": thread or f"t-{mid}", "internalDate": str(when_ms), "snippet": body[:80],
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": subject},
                        {"name": "Message-ID", "value": f"<{mid}@mail.example>"}],
            "parts": parts,
        },
    }


class FakeGoogle:
    """Just enough of Google's OAuth + Gmail APIs. Inspect .sent / .revoked / .queries in tests."""

    def __init__(self):
        self.messages: dict[str, dict] = {}
        self.sent: list[dict] = []
        self.revoked: list[str] = []
        self.queries: list[str] = []
        self.email = "kush@gmail.com"
        self.scope = "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send"
        self.valid_tokens = {"at-1", "at-2"}
        self.quota_errors: dict[str, int] = {}  # message id -> how many more reads of it Gmail refuses (quota)
        self.reads: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/token"):
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if form.get("grant_type") == "authorization_code":
                if form.get("code") != "good-code":
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return httpx.Response(200, json={"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3600, "scope": self.scope})
            if form.get("refresh_token") == "rt-1":
                return httpx.Response(200, json={"access_token": "at-2", "expires_in": 3600})
            return httpx.Response(400, json={"error": "invalid_grant"})
        if url.startswith("https://oauth2.googleapis.com/revoke"):
            self.revoked.append(request.url.params.get("token"))
            return httpx.Response(200)
        if url.startswith("https://gmail.googleapis.com/"):
            if request.headers.get("authorization", "").removeprefix("Bearer ") not in self.valid_tokens:
                return httpx.Response(401, json={"error": "unauthorized"})
            path = request.url.path
            if path.endswith("/profile"):
                return httpx.Response(200, json={"emailAddress": self.email})
            if path.endswith("/messages/send"):
                self.sent.append(_json.loads(request.content))
                return httpx.Response(200, json={"id": f"sent-{len(self.sent)}", "threadId": "thread-x"})
            if path.endswith("/messages"):  # like Gmail: newest first, in pages of maxResults
                self.queries.append(request.url.params.get("q", ""))
                ids = sorted(self.messages, key=lambda k: -int(self.messages[k]["internalDate"]))
                start = int(request.url.params.get("pageToken") or 0)
                size = int(request.url.params.get("maxResults") or 100)
                page = {"messages": [{"id": i} for i in ids[start:start + size]]}
                if start + size < len(ids):
                    page["nextPageToken"] = str(start + size)
                return httpx.Response(200, json=page)
            mid = path.rsplit("/", 1)[-1]
            if self.quota_errors.get(mid, 0) > 0:
                self.quota_errors[mid] -= 1
                return httpx.Response(403, json={"error": {"code": 403, "message": (
                    "Quota exceeded for quota metric 'Total Query Cost' and limit 'Units per minute per user' of "
                    "service 'gmail.googleapis.com'"), "errors": [{"reason": "rateLimitExceeded"}]}})
            if mid in self.messages:
                self.reads.append(mid)
                return httpx.Response(200, json=self.messages[mid])
        return httpx.Response(404, json={"error": "not found"})


@pytest.fixture()
def google(monkeypatch, settings):
    from app.services import gmail as G

    fake = FakeGoogle()
    monkeypatch.setattr(G, "transport", httpx.MockTransport(fake.handler))
    G._spent.clear()
    settings(google_client_id="cid.apps.googleusercontent.com", google_client_secret="secret")
    return fake


def connect_gmail(client, headers, google_fake) -> dict:
    """Run the real connect → callback flow against the fake Google; returns the account JSON."""
    url = client.get("/api/gmail/connect", headers=headers).json()["url"]
    state = parse_qs(url.split("?", 1)[1])["state"][0]
    r = client.get(f"/api/gmail/callback?code=good-code&state={state}", follow_redirects=False)
    assert r.status_code == 302 and "gmail=connected" in r.headers["location"], r.headers.get("location")
    accts = client.get("/api/gmail/status", headers=headers).json()["accounts"]
    return accts[-1]


# ------------------------------------------------------------------ form filling
@pytest.fixture()
def popen(monkeypatch):
    """No browser's process starts: how it would have been called is kept instead. Nor does the thread that answers what a form asks."""
    calls = []

    class FakePopen:
        def __init__(self, args, **kw):
            calls.append((args, kw))

    monkeypatch.setattr("app.autofill.launch.subprocess.Popen", FakePopen)
    monkeypatch.setattr("app.browser.installed", lambda: True)
    monkeypatch.setattr("app.services.form_answers._while_open", lambda *a: None)
    return calls


# ------------------------------------------------------------------ the same in a real browser
@pytest.fixture()
def helped(monkeypatch, tmp_path):
    """Start the helper on a made-up web: helped(pages, url) gives the web, the window's pages, the helper and its result."""
    monkeypatch.setattr(runner, "PATIENCE", 3.0)
    monkeypatch.setattr(runner, "LEADING_EVERY", 0.15)
    open_webs = []

    def start(pages, url=BLOG, **more):
        web = Web(pages)
        opened = window(web, BROWSER)
        ctx = opened.__enter__()
        open_webs.append((web, opened))
        cv = tmp_path / "cv.pdf"
        cv.write_bytes(b"%PDF-1.4 fake")
        payload = {"url": url, "company": COMPANY, "role": ROLE, "resume_pdf": str(cv), "cover_letter": None, "answers": [],
                   "profile": {"first_name": "Asha", "last_name": "Verma", "email": "asha@example.com", "phone": "+91 90000 00000"},
                   "yes_path": str(tmp_path / "yes"), "answer_files": str(tmp_path / "answer-"), **more}
        result = runner.new_result(url)
        helper = runner.Helper(payload, result, lambda: None)
        helper.start(ctx.new_page())
        helper.settle(ctx, limit=20)
        return web, ctx, helper, result

    yield start
    for web, opened in open_webs:
        opened.__exit__(None, None, None)
        web.close()
