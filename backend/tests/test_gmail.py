import threading
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, quote

import httpx

from app import public_link, scheduler
from app.crypto import decrypt, encrypt
from app.llm import get_llm
from app.main import app
from app.models import Contact, EmailMessage, GmailAccount, JobPosting
from app.ratelimit import limiter
from app.services import email_sync
from app.services import gmail as G
from app.services.gmail import Gmail
from app.services.mail import alert_postings_rules, parse_gmail_message

from .conftest import FakeLLM, connect_gmail, gmail_message, register


def _apps(client, h):
    return {a["company"]: a for a in client.get("/api/applications", headers=h).json()}


def test_connect_flow_stores_encrypted_tokens(client, h, google, db):
    url = client.get("/api/gmail/connect", headers=h).json()["url"]
    q = parse_qs(url.split("?", 1)[1])
    assert q["client_id"] == ["cid.apps.googleusercontent.com"] and q["access_type"] == ["offline"]
    assert "gmail.readonly" in q["scope"][0] and "gmail.send" in q["scope"][0]
    acct = connect_gmail(client, h, google)
    assert acct["email"] == "kush@gmail.com" and acct["status"] == "ok" and acct["is_default_sender"] is True
    row = db.query(GmailAccount).one()
    assert "rt-1" not in row.refresh_token_enc and decrypt(row.refresh_token_enc) == "rt-1"


def test_callback_rejects_bad_state_and_missing_scopes(client, h, google):
    r = client.get("/api/gmail/callback?code=good-code&state=forged", follow_redirects=False)
    assert r.status_code == 302 and "gmail=error" in r.headers["location"]
    google.scope = "https://www.googleapis.com/auth/gmail.readonly"  # user unticked "send"
    url = client.get("/api/gmail/connect", headers=h).json()["url"]
    state = parse_qs(url.split("?", 1)[1])["state"][0]
    r = client.get(f"/api/gmail/callback?code=good-code&state={state}", follow_redirects=False)
    assert "gmail=error" in r.headers["location"]
    assert client.get("/api/gmail/status", headers=h).json()["accounts"] == []


def test_connect_requires_configuration(client, settings):
    settings(google_client_id=None, google_client_secret=None)
    h = register(client)
    r = client.get("/api/gmail/connect", headers=h)
    assert r.status_code == 422 and "GOOGLE_CLIENT_ID" in r.json()["detail"]


HOSTED = "https://laptop.tail1.ts.net"


def _hosted_link(monkeypatch, origin: str | None = HOSTED):
    monkeypatch.setattr(public_link, "link", lambda: (origin, "public" if origin else None))


def _token_redirects(monkeypatch, google) -> list[str]:
    """The redirect_uri of every code exchange the fake Google receives."""
    seen: list[str] = []

    def handler(request):
        if str(request.url).startswith(G.TOKEN_URL):
            seen.extend(parse_qs(request.content.decode()).get("redirect_uri", []))
        return google.handler(request)

    monkeypatch.setattr(G, "transport", httpx.MockTransport(handler))
    return seen


def test_connect_from_the_tailscale_address_comes_back_there(client, google, monkeypatch):
    _hosted_link(monkeypatch)
    exchanged = _token_redirects(monkeypatch, google)
    h = register(client)
    status = client.get("/api/gmail/status", headers=h).json()
    assert status["redirect_uris"] == ["http://localhost:8000/api/gmail/callback", f"{HOSTED}/api/gmail/callback"]

    url = client.get("/api/gmail/connect", params={"return_to": HOSTED}, headers=h).json()["url"]
    q = parse_qs(url.split("?", 1)[1])
    assert q["redirect_uri"] == [f"{HOSTED}/api/gmail/callback"]  # Google sends the phone back to the phone's site
    r = client.get(f"/api/gmail/callback?code=good-code&state={q['state'][0]}", follow_redirects=False)
    assert r.headers["location"].startswith(f"{HOSTED}/settings?tab=gmail&gmail=connected")
    assert exchanged == [f"{HOSTED}/api/gmail/callback"]  # and the code is exchanged with that same address


def test_connect_on_the_laptop_still_uses_the_configured_address(client, google, monkeypatch):
    _hosted_link(monkeypatch)
    exchanged = _token_redirects(monkeypatch, google)
    h = register(client)
    url = client.get("/api/gmail/connect", params={"return_to": "http://localhost:8000"}, headers=h).json()["url"]
    q = parse_qs(url.split("?", 1)[1])
    assert q["redirect_uri"] == ["http://localhost:8000/api/gmail/callback"]
    client.get(f"/api/gmail/callback?code=good-code&state={q['state'][0]}", follow_redirects=False)
    assert exchanged == ["http://localhost:8000/api/gmail/callback"]


def test_other_sites_never_get_the_callback_or_the_browser(client, google, monkeypatch):
    _hosted_link(monkeypatch, None)  # link off: the .ts.net address isn't Job Tracker's now
    h = register(client)
    assert client.get("/api/gmail/status", headers=h).json()["redirect_uris"] == ["http://localhost:8000/api/gmail/callback"]
    for elsewhere in (HOSTED, "https://evil.example"):
        url = client.get("/api/gmail/connect", params={"return_to": elsewhere}, headers=h).json()["url"]
        q = parse_qs(url.split("?", 1)[1])
        assert q["redirect_uri"] == ["http://localhost:8000/api/gmail/callback"]
        r = client.get(f"/api/gmail/callback?error=access_denied&state={q['state'][0]}", follow_redirects=False)
        assert not r.headers["location"].startswith(elsewhere)


def _seed_inbox(google):
    m = google.messages
    m["m1"] = gmail_message("m1", "HackerRank <support@hackerrank.com>", "Adobe has invited you to take a test",
                            "Complete the online assessment by 30 Nov.", html='<a href="https://www.hackerrank.com/test/abc">Start</a>')
    m["m2"] = gmail_message("m2", "Stripe Recruiting <no-reply@us.greenhouse-mail.io>", "Thank you for applying to Stripe",
                            "We received your application for Software Engineer, New Grad.")
    m["m3"] = gmail_message("m3", "Cars24 Talent <talent@cars24.com>", "Interview invitation - Data Scientist",
                            "We would like to invite you to an interview next week.")
    m["m4"] = gmail_message("m4", "Microsoft Careers <careers@microsoft.com>", "Your application to Microsoft",
                            "Unfortunately, we have decided to move forward with other candidates.")
    m["m5"] = gmail_message("m5", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "30 new jobs for software engineer in Noida", "...")
    m["m6"] = gmail_message("m6", "Priya Sharma <priya.sharma@samsung.com>", "Opportunity at Samsung R&D",
                            "I came across your profile and we have an opening for an SDE role.")
    m["m7"] = gmail_message("m7", "Medium <noreply@medium.com>", "Top stories for you", "Newsletter")


def test_sync_updates_pipeline_with_rules(client, h, google, db):
    client.post("/api/applications", json={"company": "Adobe", "role": "MTS", "status": "applied"}, headers=h)
    acct = connect_gmail(client, h, google)
    _seed_inbox(google)
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["new"] == 7 and r["errors"] == []
    assert "after:" in google.queries[-1] and "greenhouse" in google.queries[-1]

    apps = _apps(client, h)
    adobe = client.get(f"/api/applications/{apps['Adobe']['id']}", headers=h).json()
    assert adobe["status"] == "oa"
    oa = adobe["rounds"][0]
    assert oa["round_type"] == "oa" and "hackerrank.com/test/abc" in oa["notes"]
    assert apps["Stripe"]["status"] == "applied" and apps["Stripe"]["source"] == "email"
    assert apps["Cars24"]["status"] == "interviewing"
    assert apps["Microsoft"]["status"] == "rejected"
    assert "Samsung" not in apps  # a recruiter email becomes a contact, not an application
    assert db.query(Contact).one().email == "priya.sharma@samsung.com"

    def inbox(**which):
        return sorted(e["category"] for e in client.get("/api/emails", params=which, headers=h).json())

    about_you = ["application_received", "interview_invite", "oa_invite", "recruiter", "rejection"]
    assert inbox() == about_you and inbox(category="job_alert") == ["job_alert"]
    assert inbox(include_other=True) == sorted([*about_you, "job_alert", "other"])

    # A second sync sees the same messages and changes nothing.
    r2 = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h)
    assert r2.status_code in (200, 429)
    limiter.reset()
    r2 = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r2["new"] == 0 and db.query(EmailMessage).count() == 7


def test_status_never_moves_backwards(client, h, google):
    client.post("/api/applications", json={"company": "Stripe", "role": "SWE", "status": "interviewing"}, headers=h)
    acct = connect_gmail(client, h, google)
    google.messages["a"] = gmail_message("a", "Stripe <no-reply@stripe.com>", "Thank you for applying to Stripe", "Received.")
    client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h)
    assert _apps(client, h)["Stripe"]["status"] == "interviewing"


class EmailAI(FakeLLM):
    def complete_json(self, system, prompt, schema, **kw):
        self.calls.append(prompt)
        if "postings" in schema["properties"]:
            return {
                "emails": [
                    {"id": "a1", "category": "interview_invite", "company": "Nielsen", "role": "Software Engineer Intern",
                     "event_time": "2026-12-02T11:00:00", "deadline": "", "link": "https://meet.example/x", "summary": "Interview"},
                    {"id": "a2", "category": "job_alert", "company": "", "role": "", "event_time": "", "deadline": "", "link": "", "summary": "Alert"},
                ],
                "postings": [
                    {"email_id": "a2", "title": "Software Engineer", "company": "Zomato", "location": "Gurugram", "url": "https://zomato.com/jobs/1"},
                    {"email_id": "a2", "title": "Senior Staff Engineer", "company": "Zomato", "location": "Gurugram", "url": "https://zomato.com/jobs/2"},
                ],
            }
        return super().complete_json(system, prompt, schema)


def test_sync_with_ai_extracts_times_and_alert_postings(client, google, db):
    app.dependency_overrides[get_llm] = lambda: EmailAI()
    h = register(client)
    acct = connect_gmail(client, h, google)
    google.messages["a1"] = gmail_message("a1", "Nielsen HR <hr@nielsen.com>", "Next steps", "Can we talk on 2 Dec at 11?")
    google.messages["a2"] = gmail_message("a2", "LinkedIn <jobs-noreply@linkedin.com>", "Jobs for you", "...")
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["postings"] == 1  # the senior role is filtered out by the fresher preference
    nielsen = _apps(client, h)["Nielsen"]
    detail = client.get(f"/api/applications/{nielsen['id']}", headers=h).json()
    assert detail["status"] == "interviewing" and detail["rounds"][0]["scheduled_at"].startswith("2026-12-02T11:00")
    p = db.query(JobPosting).one()
    assert (p.company, p.source) == ("Zomato", "alert:linkedin")
    assert all(e["processed_by"] == "ai" for e in client.get("/api/emails?include_other=true", headers=h).json())


def test_a_placement_cells_mail_is_read_by_rule(client, google, db):
    """Its system writes the company and the role in the subject, so there's nothing for the AI to get wrong."""
    ai = EmailAI()
    app.dependency_overrides[get_llm] = lambda: ai
    h = register(client)
    acct = connect_gmail(client, h, google)
    sender = "Superset <notifications@joinsuperset.com>"
    job = "https://app.joinsuperset.com/students/jobprofiles?currentJobId=4d9efc5b"
    tracked = f"https://nq5tpn49.r.us-west-2.awstrack.me/L0/{quote(job, safe=':=')}/1/0101-000000/25Wt=474"
    google.messages["c1"] = gmail_message(
        "c1", sender, "Example Placement Unit :: Open for application - Rao's Motors's Job Profile : Founder's Office Engineer",
        "New Job Opening! Dear Student, applications are now being accepted. CTC: 9 LPA. Skills: Python.",
        html=f'<a href="https://joinsuperset.com">Superset</a><a href="{tracked}">View and apply</a>')
    google.messages["c2"] = gmail_message(
        "c2", sender, "Example Placement Unit :: Application submitted: Acme Motors's Firmware Engineer", "Application Submitted Successfully!")
    google.messages["c3"] = gmail_message(  # one without a web page in it
        "c3", sender, "Example Placement Unit :: Open for application - Plain's Job Profile : Data Engineer", f"Apply here: {tracked.replace('4d9efc5b', '7c1b')}")
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert "joinsuperset.com" in google.queries[-1] and r["postings"] == 2 and not any("Rao" in asked for asked in ai.calls)
    p, plain = db.query(JobPosting).order_by(JobPosting.title.desc())
    assert (p.title, p.company, p.url, p.source) == ("Founder's Office Engineer", "Rao's Motors", job, "alert:superset")
    assert (plain.company, plain.url) == ("Plain", job.replace("4d9efc5b", "7c1b"))
    assert "Skills: Python" in p.description and p.pay["min"] == 900_000  # the email is its description, pay included
    assert {j["source_label"] for j in client.get("/api/jobs", headers=h).json()["items"]} == {"Campus placement alert"}
    applied = _apps(client, h)["Acme Motors"]
    assert (applied["role"], applied["status"]) == ("Firmware Engineer", "applied")


def test_expired_grant_marks_account_for_reconnect(client, h, google, db):
    acct = connect_gmail(client, h, google)
    row = db.get(GmailAccount, acct["id"])
    row.refresh_token_enc, row.access_expires_at = encrypt("revoked-token"), None
    db.commit()
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["errors"] and client.get("/api/gmail/status", headers=h).json()["accounts"][0]["status"] == "reauth"


def test_inbox_relink_and_disconnect(client, h, google, db):
    acct = connect_gmail(client, h, google)
    google.messages["x"] = gmail_message("x", "Acme <jobs@acme.io>", "Thank you for applying to Acme", "Got it.")
    client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h)
    other = client.post("/api/applications", json={"company": "Acme Robotics", "role": "SDE"}, headers=h).json()
    em = client.get("/api/emails", headers=h).json()[0]
    r = client.patch(f"/api/emails/{em['id']}", json={"application_id": other["id"]}, headers=h).json()
    assert r["application_id"] == other["id"] and r["action"] == "Linked by you"
    h2 = register(client, "other@example.com")
    assert client.patch(f"/api/emails/{em['id']}", json={"ignored": True}, headers=h2).status_code == 404
    assert client.delete(f"/api/gmail/accounts/{acct['id']}", headers=h).status_code == 204
    assert google.revoked == ["rt-1"] and db.query(EmailMessage).count() == 0


def test_job_alert_digest_without_ai_feeds_discover(client, h, google, db):
    """No AI: job links in a LinkedIn alert still become postings (title from the link, company · city after it)."""
    acct = connect_gmail(client, h, google)
    html = """<table>
      <tr><td><a href="https://www.linkedin.com/comm/jobs/view/4101?trk=eml">Software Engineer</a>
        <p>Adobe · Noida, Uttar Pradesh, India</p></td></tr>
      <tr><td><a href="https://www.linkedin.com/comm/jobs/view/4102?trk=eml">Senior Staff Engineer</a>
        <p>Google · Gurugram, Haryana, India</p></td></tr>
      <tr><td><a href="https://www.linkedin.com/comm/jobs/view/4103">Machine Learning Engineer</a>
        <p>Sarvam AI</p><p>Bengaluru, Karnataka, India</p></td></tr>
      <tr><td><a href="https://www.linkedin.com/comm/jobs/view/4101?trk=dup">View job</a></td></tr>
      <tr><td><a href="https://www.linkedin.com/comm/jobs/search/">See all jobs</a></td></tr>
    </table>"""
    google.messages["al"] = gmail_message("al", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>",
                                          "3 new jobs for software engineer", "New jobs", html=html)
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["postings"] == 2  # the senior role is filtered out; the duplicate and the "see all" link are ignored
    got = {p.title: p for p in db.query(JobPosting).all()}
    assert (got["Software Engineer"].company, got["Software Engineer"].location) == ("Adobe", "Noida, Uttar Pradesh, India")
    assert (got["Machine Learning Engineer"].company, got["Machine Learning Engineer"].location) == ("Sarvam AI", "Bengaluru, Karnataka, India")
    assert got["Software Engineer"].source == "alert:linkedin"
    job = next(j for j in client.get("/api/jobs", headers=h).json()["items"] if j["title"] == "Software Engineer")
    assert job["source_label"] == "LinkedIn alert"


def test_a_job_whose_whole_card_is_one_link_has_its_company():
    """LinkedIn's "jobs-noreply" emails are built like this. Until 28 Dec 2026 the 9 jobs from them had the company in their title."""
    def card(number: int, *rows: str) -> str:
        inside = "".join(f"<tr><td>{row}</td></tr>" for row in rows)
        return (f'<a href="https://www.linkedin.com/comm/jobs/view/{number}/?trk=eml"><table><tbody><tr><td><table><tbody><tr><td><img alt=""></td>'
                f"<td><table><tbody>{inside}</tbody></table></td></tr></tbody></table></td></tr></tbody></table></a>")

    html = (card(4101, "<div> Verification &amp;\n Test Engineer </div>", "<p> Acme Robotics &middot; Noida </p>")
            + card(4102, "<div>Embedded Engineer (Gurugram)</div>", "<p>Beta Pvt. Ltd. &middot; Gurugram (On-site)</p>", "<table><tr><td>Easy Apply</td></tr></table>")
            # a site that puts something else on the second line: which of them is the title, nobody knows
            + '<a href="https://www.naukri.com/job-listings-1"><div>Data Analyst</div><div>0-2 Yrs</div></a><p>Gamma</p>')
    email = parse_gmail_message(gmail_message("al", "LinkedIn <jobs-noreply@linkedin.com>", "Jobs for you", "New jobs", html=html))
    assert [(j["title"], j["company"], j["location"]) for j in alert_postings_rules(email)] == [
        ("Verification & Test Engineer", "Acme Robotics", "Noida"), ("Embedded Engineer (Gurugram)", "Beta Pvt. Ltd.", "Gurugram (On-site)"),
        ("Data Analyst 0-2 Yrs", "Gamma", "")]


def test_indeed_alert_jobs_keep_their_own_links(client, h, google, db):
    """Indeed click links carry the job id in the query string, so two jobs must not collapse into one."""
    acct = connect_gmail(client, h, google)
    html = """<table>
      <tr><td><a href="https://in.indeed.com/rc/clk?jk=a1b2c3&amp;from=ja">Data Scientist</a><p>Fractal · Gurugram, Haryana</p></td></tr>
      <tr><td><a href="https://in.indeed.com/rc/clk?jk=d4e5f6&amp;from=ja">Machine Learning Engineer</a><p>Zomato · Gurugram, Haryana</p></td></tr>
    </table>"""
    google.messages["in"] = gmail_message("in", "Indeed <alert@indeed.com>", "2 new jobs for machine learning", "New jobs", html=html)
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["postings"] == 2
    got = {p.title: p for p in db.query(JobPosting).all()}
    assert got["Data Scientist"].url == "https://in.indeed.com/rc/clk?jk=a1b2c3&from=ja" and got["Data Scientist"].source == "alert:indeed"
    assert got["Machine Learning Engineer"].company == "Zomato"


class _Clock:
    """Stands in for the time module inside gmail.py: sleeping moves the clock instead of waiting."""

    def __init__(self):
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.slept.append(s)
        self.now += s


def test_reads_stay_under_gmails_per_minute_quota(client, google, monkeypatch):
    """Gmail allows 6,000 units a minute per user and a full email costs 60: a first sync of 100 emails has to
    spread itself out instead of failing with "Quota exceeded"."""
    clock = _Clock()
    monkeypatch.setattr(G, "time", clock)
    monkeypatch.setattr(G, "QUOTA_BUDGET", 300)  # five full emails a minute, to keep the test small
    h = register(client)
    acct = connect_gmail(client, h, google)
    for n in range(12):
        google.messages[f"a{n}"] = gmail_message(f"a{n}", "LinkedIn <jobs-noreply@linkedin.com>", f"Job alert {n}",
                                                 "New jobs for you", when_ms=1_795_000_000_000 + n * 1000)
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["new"] == 12 and r["errors"] == []
    assert sorted(google.reads) == sorted(google.messages)  # each email read once, none refused
    assert 100 < sum(clock.slept) < 200  # 12 emails at 5 a minute (plus the list call): about two minutes of waiting


def test_a_quota_error_waits_and_tries_again(client, google, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(G, "time", clock)
    h = register(client)
    acct = connect_gmail(client, h, google)
    _seed_inbox(google)
    google.quota_errors["m3"] = 1  # Gmail refuses one read: the sync waits, tries again and carries on
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["new"] == 7 and r["errors"] == []
    assert any(29 <= s <= 31 for s in clock.slept)  # waited about the 30 seconds Gmail's rolling minute needs
    st = client.get("/api/gmail/status", headers=h).json()["accounts"][0]
    assert st["status"] == "ok"


def test_a_sync_stopped_by_the_quota_keeps_what_it_read(client, google, db, monkeypatch):
    monkeypatch.setattr(G, "time", _Clock())
    h = register(client)
    acct = connect_gmail(client, h, google)
    _seed_inbox(google)
    order = sorted(google.messages, key=lambda k: int(google.messages[k]["internalDate"]))
    stuck = order[len(order) // 2]
    google.quota_errors[stuck] = 99  # still refused after every wait
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert 0 < r["new"] < 7 and "limit on reads per minute" in r["errors"][0]
    kept = db.query(EmailMessage).count()
    a = db.get(GmailAccount, acct["id"])
    assert a.status == "ok" and a.sync_cursor is None  # not a fault, and the rest isn't skipped next time

    google.quota_errors.clear()
    limiter.reset()
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["new"] == 7 - kept and r["errors"] == [] and db.query(EmailMessage).count() == 7


def test_an_employer_asking_for_more_information_is_an_application_email(client, h, google):
    """Oracle-hosted careers sites send "Action required on your application" when the employer needs more
    details. That's an application in progress, not noise: it should reach the pipeline, not land in "other"."""
    acct = connect_gmail(client, h, google)
    google.messages["j1"] = gmail_message(
        "j1", "JPMorgan Chase & Co. Human Resources <eino.fa.sender@workflow.mail.us2.cloud.oracle.com>",
        "Action required on your application (Job number: 210790235)",
        "JPMorgan Chase and Co. Kush, To keep your application moving forward for the following position, we need "
        "you to provide a bit more information: 2027 Data & AI - Academic Internship Program | Mumbai")
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["new"] == 1
    inbox = client.get("/api/emails", headers=h).json()
    assert [e["category"] for e in inbox] == ["application_received"]
    apps = client.get("/api/applications", headers=h).json()
    assert len(apps) == 1 and apps[0]["company"].startswith("JPMorgan Chase") and apps[0]["status"] == "applied"
    assert apps[0]["role"] != "following"  # "for the following position:" isn't a job title


def test_a_sync_stores_each_email_once_even_when_listed_twice(client, h, google, db, monkeypatch):
    acct = connect_gmail(client, h, google)
    _seed_inbox(google)
    real = Gmail.list_ids
    monkeypatch.setattr(Gmail, "list_ids", lambda self, q, limit=200: (lambda ids: ids + ids[:3])(real(self, q, limit)))
    r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["errors"] == [] and r["new"] == 7 and db.query(EmailMessage).count() == 7


def test_one_sync_per_inbox_at_a_time(client, h, google):
    acct = connect_gmail(client, h, google)
    _seed_inbox(google)
    lock = email_sync._sync_locks.setdefault(acct["id"], threading.Lock())
    with lock:  # the scheduled sync is reading this inbox right now
        r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
    assert r["new"] == 0 and "already being synced" in r["errors"][0]
    assert client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()["new"] == 7  # and then it isn't


def test_a_failed_scheduled_sync_doesnt_stop_the_rest(client, h, google, db, monkeypatch, session_factory):
    connect_gmail(client, h, google)
    ran = []

    def broken(db, acct, llm):
        user_id, email = acct.user_id, acct.email
        db.commit()  # like a sync that saved progress: the account's fields reload when next used
        db.add(GmailAccount(user_id=user_id, email=email, refresh_token_enc="x"))
        db.flush()  # a write that fails: the session can't load anything until it's rolled back

    monkeypatch.setattr(scheduler, "sync_account", broken)
    monkeypatch.setattr(scheduler, "_gmail_alerts", lambda db: ran.append("alerts"))
    done = scheduler.run_due_jobs()  # used to fail as a whole while logging the error
    assert done["synced"] == 0 and ran == ["alerts"]


def test_a_backlog_is_read_oldest_first_over_several_syncs(client, google, db, monkeypatch):
    """More new emails than one sync reads: none is skipped. Each sync reads the oldest still unread and says how
    many wait, and the cursor never passes an unread one."""
    monkeypatch.setattr(G, "time", _Clock())  # Gmail's per-minute pacing, without waiting for real

    h = register(client)
    acct = connect_gmail(client, h, google)
    start = int(datetime(2026, 11, 20, tzinfo=UTC).timestamp() * 1000)
    for i in range(150):  # one an hour, m0 the oldest
        google.messages[f"m{i}"] = gmail_message(f"m{i}", "Jobs <jobs@acme-corp.com>", f"Your application to Acme #{i}",
                                                 "We received your application.", when_ms=start + i * 3_600_000)
    waiting = []
    for _ in range(3):  # Sync now reads 60 at a time
        limiter.reset()
        r = client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h).json()
        assert r["errors"] == []
        waiting.append(r["waiting"])
    assert waiting == [90, 30, 0]
    stored = {e.gmail_id for e in db.query(EmailMessage)}
    assert stored == {f"m{i}" for i in range(150)}
    assert google.reads[:60] == [f"m{i}" for i in range(60)]  # the oldest first
    a = db.get(GmailAccount, acct["id"])
    assert a.sync_cursor == datetime(2026, 11, 20) + timedelta(hours=149)  # the newest, once all were read
