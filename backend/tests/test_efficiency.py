"""AI usage and request savings: what goes to the AI (and which model), and what isn't fetched twice."""

import json as _json
import subprocess as sp

import httpx
import pytest

from app import llm as L
from app.services import sources as S

from .conftest import FakeLLM, connect_gmail, gmail_message, register


# ---------------------------------------------------------------- the AI layer
@pytest.fixture()
def fake_cli(monkeypatch):
    """subprocess.run stand-in for the Claude Code CLI: records commands, answers with usage figures."""
    monkeypatch.setattr("app.llm.shutil.which", lambda _: "/usr/bin/claude")
    monkeypatch.setattr(L, "_rejected_models", set())
    monkeypatch.setattr(L, "_status_cache", {})
    monkeypatch.setattr(L, "USAGE", {})
    calls: list[list[str]] = []
    state = {"refuse": None}

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[1:] == ["--version"]:
            return sp.CompletedProcess(cmd, 0, stdout="2.1.330 (Claude Code)", stderr="")
        model = cmd[cmd.index("--model") + 1] if "--model" in cmd else None
        if model and model == state["refuse"]:
            return sp.CompletedProcess(cmd, 1, stdout="", stderr=f"Error: model '{model}' not found")
        out = {"is_error": False, "structured_output": {"a": 1},
               "usage": {"input_tokens": 1200, "cache_read_input_tokens": 300, "output_tokens": 150},
               "modelUsage": {f"claude-{model or 'default'}-5-5": {}}}
        return sp.CompletedProcess(cmd, 0, stdout=_json.dumps(out), stderr="")

    monkeypatch.setattr("app.llm.subprocess.run", run)
    return calls, state


def _model(cmd):
    return cmd[cmd.index("--model") + 1] if "--model" in cmd else None


def test_light_tier_uses_the_small_model_and_usage_is_counted(fake_cli):
    calls, _ = fake_cli
    llm = L.ClaudeCodeLLM("claude", "sonnet", 30, light_model="haiku")
    assert llm.complete_json("s", "p", {"type": "object"}, task="email", tier="light") == {"a": 1}
    assert llm.complete_json("s", "p", {"type": "object"}, task="match") == {"a": 1}
    assert [_model(c) for c in calls] == ["haiku", "sonnet"]
    day = next(iter(L.USAGE.values()))
    assert day["email"] == {"calls": 1, "in": 1500, "out": 150, "secs": pytest.approx(day["email"]["secs"])}
    assert day["match"]["calls"] == 1


def test_a_light_model_the_cli_turns_down_falls_back_to_the_main_one(fake_cli):
    calls, state = fake_cli
    state["refuse"] = "haiku"
    llm = L.ClaudeCodeLLM("claude", "sonnet", 30, light_model="haiku")
    assert llm.complete_json("s", "p", {"type": "object"}, tier="light") == {"a": 1}
    assert [_model(c) for c in calls] == ["haiku", "sonnet"]
    calls.clear()
    llm.complete_json("s", "p", {"type": "object"}, tier="light")  # not asked for again this run
    assert [_model(c) for c in calls] == ["sonnet"]


def test_status_is_checked_once_in_a_while(fake_cli):
    calls, _ = fake_cli
    llm = L.ClaudeCodeLLM("claude", "sonnet", 30)
    assert llm.status()[0] and llm.status()[0]
    assert sum(1 for c in calls if c[1:] == ["--version"]) == 1


def test_anthropic_api_light_tier(monkeypatch):
    seen = {}

    def post(url, json=None, headers=None, timeout=None):
        seen["model"] = json["model"]
        return httpx.Response(200, json={"content": [{"type": "tool_use", "input": {"ok": True}}],
                                         "usage": {"input_tokens": 10, "output_tokens": 5}})

    monkeypatch.setattr("app.llm.httpx.post", post)
    api = L.AnthropicAPILLM("key", "claude-sonnet-5-6", 30, light_model="claude-haiku-5-5")
    assert api.complete_json("s", "p", {"type": "object"}, tier="light") == {"ok": True}
    assert seen["model"] == "claude-haiku-5-5"
    api.complete_json("s", "p", {"type": "object"})
    assert seen["model"] == "claude-sonnet-5-6"


# ---------------------------------------------------------------- email: only unclear mail goes to the AI
class RecordingAI(FakeLLM):
    def __init__(self):
        super().__init__()
        self.batches: list[tuple[str | None, list[str]]] = []

    def complete_json(self, system, prompt, schema, **kw):
        if "postings" not in schema["properties"]:
            return super().complete_json(system, prompt, schema)
        import re
        ids = re.findall(r"<email id=([^>]+)>", prompt)
        self.batches.append((kw.get("tier"), ids))
        return {
            "emails": [{"id": i, "category": "interview_invite" if i == "int" else "job_alert", "company": "Nielsen",
                        "role": "", "event_time": "", "deadline": "", "link": "", "summary": ""} for i in ids],
            "postings": [],
        }


LINKEDIN_ALERT = """<table>
  <tr><td><a href="https://www.linkedin.com/comm/jobs/view/4101?trackingId=abc&refId=xyz">Software Engineer</a>
  <br>Zomato · Gurugram</td></tr>
  <tr><td><a href="https://www.linkedin.com/comm/jobs/view/4103?trackingId=def">Machine Learning Engineer</a>
  <br>Paytm · Noida</td></tr>
</table>"""


def test_sync_sends_only_unclear_mail_to_the_ai(client, google, db):
    from app.llm import get_llm
    from app.main import app
    from app.models import EmailMessage, JobPosting

    ai = RecordingAI()
    app.dependency_overrides[get_llm] = lambda: ai
    h = register(client)
    acct = connect_gmail(client, h, google)
    m = google.messages
    m["inv"] = gmail_message("inv", "Rahul via LinkedIn <invitations@linkedin.com>", "I want to connect", "Hi Kush")
    m["sec"] = gmail_message("sec", "LinkedIn <security-noreply@linkedin.com>", "Kush, please verify your new device", "Code")
    m["promo"] = gmail_message("promo", "Google Play <googleplaypromo-noreply@google.com>",
                               "Save up to ₹500 with your offer from Google Play", "Limited time. Unsubscribe here.")
    m["alert"] = gmail_message("alert", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>",
                               "30 new jobs for software engineer in Noida", "Jobs", html=LINKEDIN_ALERT)
    m["digest"] = gmail_message("digest", "LinkedIn <jobs-noreply@linkedin.com>", "Jobs for you", "...")
    m["int"] = gmail_message("int", "Nielsen HR <hr@nielsen.com>", "Next steps", "Can we talk on 2 Dec at 11?")
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["new"] == 6
    # The interview email goes to the main model; the digest the rules couldn't read to the light one.
    assert sorted(ai.batches, key=str) == sorted([(None, ["int"]), ("light", ["digest"])], key=str)
    by = {e.gmail_id: e for e in db.query(EmailMessage)}
    assert {k: (by[k].category, by[k].processed_by) for k in ("inv", "sec", "promo", "alert")} == {
        "inv": ("other", "rules"), "sec": ("other", "rules"), "promo": ("other", "rules"), "alert": ("job_alert", "rules")}
    urls = {p.title: p.url for p in db.query(JobPosting)}
    # LinkedIn links lose the tracking that ties them to you
    assert urls["Software Engineer"] == "https://www.linkedin.com/comm/jobs/view/4101"
    # the Gmail search itself leaves LinkedIn's account mail out
    assert "-from:(invitations@linkedin.com OR security-noreply@linkedin.com" in google.queries[-1]


def test_noise_never_swallows_job_mail():
    from app.services.mail import is_noise, parse_gmail_message

    def em(sender, subject, body):
        return parse_gmail_message(gmail_message("x", sender, subject, body))

    assert is_noise(em("LinkedIn <invitations@linkedin.com>", "I want to connect", "hi"))
    assert is_noise(em("Edelweiss <communications@mktcomm.edelweissmf.com>", "Live Event: the AI opportunity",
                       "Join our webinar on mutual funds. Unsubscribe"))
    # a real offer, a test invite, a recruiter, a job board and an offer letter from a company aren't noise
    assert not is_noise(em("Acme HR <offers@acme.com>", "Your offer from Acme", "We are pleased to offer you the role. Unsubscribe"))
    assert not is_noise(em("HackerRank <support@hackerrank.com>", "Coding test", "Limited time to complete. Unsubscribe"))
    assert not is_noise(em("Priya Sharma <priya@samsung.com>", "Opportunity at Samsung", "Premium role, unsubscribe"))
    assert not is_noise(em("Naukri <jobs@naukri.com>", "Jobs for you - limited time", "Unsubscribe"))
    assert not is_noise(em("Shop <deals@shop.com>", "Internship offer: 20% off courses", "Unsubscribe"))  # names a job


# ---------------------------------------------------------------- job reviews
def _posting(db, user_id, title, desc, score=50.0, status="new"):
    from app.models import JobPosting

    p = JobPosting(user_id=user_id, source="greenhouse:acme", dedupe_key=f"k-{title}", title=title, company="Acme",
                   location="Noida, India", description=desc, keyword_score=score, status=status)
    db.add(p)
    db.commit()
    return p


class MatchAI(FakeLLM):
    def __init__(self):
        super().__init__()
        self.sizes: list[int] = []

    def complete_json(self, system, prompt, schema, **kw):
        import re
        ids = re.findall(r"<job id=(\d+)>", prompt)
        self.sizes.append(len(ids))
        return {"jobs": [{"id": i, "score": 70, "summary": "fit", "reasons": [], "gaps": [], "pay_min": None,
                          "pay_max": None, "pay_currency": "", "pay_period": "", "pay_confidence": "", "pay_note": ""}
                         for i in ids]}


def _me(client):
    from .test_discovery import _prefs

    h = register(client)
    me = client.get("/api/auth/me", headers=h).json()["id"]
    client.post("/api/resumes", json={"name": "base", "content": "Python C++ reinforcement learning"}, headers=h)
    _prefs(client, h, locations=["Noida"], level="fresher", greenhouse_boards=[], lever_sites=[], use_adzuna=False)
    return h, me


def test_reviews_skip_jobs_above_your_level_and_go_six_at_a_time(client, db):
    from app.models import User
    from app.services.matching import ai_rerank
    from app.user_settings import preferences_of

    _, me = _me(client)
    fits = [_posting(db, me, f"Software Engineer, Team {chr(65 + i)}", "Python, SQL. 0-1 years of experience.", 60 - i) for i in range(7)]
    senior = _posting(db, me, "Backend Engineer", "5+ years of experience building services.", 90)
    saved = _posting(db, me, "Platform Engineer", "4+ years of experience.", 10, status="saved")
    user = db.get(User, me)
    ai = MatchAI()
    assert ai_rerank(db, user, ai, preferences_of(db, user), 12) == 8
    assert ai.sizes == [6, 2]  # 6 per request
    assert senior.ai_score is None and saved.ai_score is not None  # a job you saved is still reviewed
    assert all(p.ai_score == 70 for p in fits)


def test_a_garbled_review_goes_to_the_next_provider(client, db):
    from app.llm import LLMChain
    from app.models import User
    from app.services.matching import MATCH_BATCH_SMALL, ai_rerank
    from app.user_settings import preferences_of

    class Garbled(MatchAI):
        name, label = "groq", "Groq"

        def status(self):
            return True, "Groq ready"

        def complete_json(self, system, prompt, schema, **kw):
            self.sizes.append(-1)
            return {"jobs": "not a list"}

    class Good(MatchAI):
        name, label = "cloudflare", "Cloudflare"

        def status(self):
            return True, "Cloudflare ready"

    _, me = _me(client)
    fits = [_posting(db, me, f"Software Engineer, Team {chr(65 + i)}", "Python, SQL. 0-1 years.", 60 - i) for i in range(3)]
    user = db.get(User, me)
    bad, good = Garbled(), Good()
    assert ai_rerank(db, user, LLMChain([bad, good]), preferences_of(db, user), 12) == 3
    # Every batch is tried with Groq first and, when its answer is garbled, answered by Cloudflare, in small batches.
    assert bad.sizes == [-1, -1] and good.sizes == [MATCH_BATCH_SMALL, 3 - MATCH_BATCH_SMALL]
    assert all(p.ai_score == 70 for p in fits)


def test_jobs_above_your_level_are_shown_capped_and_not_waiting_for_the_ai(client, db):
    h, me = _me(client)
    _posting(db, me, "Backend Engineer", "5+ years of experience building services.", 80)
    p = client.get("/api/jobs", headers=h).json()["items"][0]
    assert p["over_level"] is True and p["score"] <= 35 and p["ai_score"] is None


def test_match_prompt_is_lean():
    from app.prompts import MATCH_EXCERPT, match_prompt

    resume = "Kush   Gupta\n\n\n\nPython    C++\t\tROS"
    desc = "About us. " * 200 + "\nRequirements:\n- 1+ years of experience in Python\n" + "Benefits. " * 300
    out = match_prompt(resume, "Roles: SWE", [{"id": "1", "title": "SWE", "company": "Acme", "description": desc}])
    assert "Kush Gupta\n\nPython C++ ROS" in out
    assert "1+ years of experience in Python" in out
    job = out[out.index("<job id=1>"):]
    assert len(job) < MATCH_EXCERPT + 200  # the job is cut to its opening and requirements


# ---------------------------------------------------------------- careers sites: India filters are remembered
def test_workday_and_oracle_india_filters_are_remembered(monkeypatch):
    from .test_discovery import TERMS, _mock

    hits: list[str] = []

    def handler(request):
        if request.url.host.endswith("myworkdayjobs.com"):
            body = _json.loads(request.content)
            hits.append("wd-facets" if not body["appliedFacets"] else "wd-india")
            return httpx.Response(200, json={
                "total": 1, "jobPostings": [{"title": "SWE", "externalPath": "/job/x", "locationsText": "Noida"}],
                "facets": [{"facetParameter": "locationCountry", "values": [{"descriptor": "India", "id": "in1"}]}]})
        finder = request.url.query.decode()
        hits.append("or-facets" if "facetsList" in finder else "or-india")
        return httpx.Response(200, json={"items": [{"TotalJobsCount": 1, "locationsFacet": [{"Name": "India", "Id": 7}],
                                                    "requisitionList": [{"Id": "1", "Title": "SWE", "PrimaryLocation": "Noida, India"}]}]})

    _mock(monkeypatch, handler)
    for _ in range(2):
        S.fetch_workday("acme.wd5/External", "Acme", TERMS)
        S.fetch_oracle("edbz.fa.us2.oraclecloud.com/CX", "TI", TERMS)
    assert hits == ["wd-facets", "wd-india", "or-facets", "or-india", "wd-india", "or-india"]


def test_ai_status_reports_todays_usage(client, monkeypatch):
    from datetime import date

    from app.llm import get_llm
    from app.main import app

    monkeypatch.setattr(L, "USAGE", {date.today().isoformat(): {
        "match": {"calls": 2, "in": 9000, "out": 1500, "secs": 20.0},
        "email": {"calls": 1, "in": 3000, "out": 400, "secs": 5.0}}})
    import app.routers.ai as ai_router
    monkeypatch.setattr(ai_router, "USAGE", L.USAGE)
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    h = register(client)
    st = client.get("/api/ai/status", headers=h).json()
    assert st["usage"] == "Today: 3 AI requests, about 14k tokens (match 2, email 1)."


def test_india_filters_outlast_a_restart():
    S.reset_politeness()
    S.polite._save_facet("workday:acme.wd5/External", {"locationCountry": ["in1"]})
    saved = S.facet_snapshot()
    S.reset_politeness()  # the app restarted
    S.load_facets(saved)
    assert S.polite._saved_facet("workday:acme.wd5/External") == {"locationCountry": ["in1"]}
    S.load_facets({"oracle:x/CX": [0, "stale"], "bad": "x"})  # expired or malformed entries are ignored
    assert S.polite._saved_facet("oracle:x/CX") is None
