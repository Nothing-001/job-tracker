import json
import os
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app import job_pages
from app.autofill import hands, runner
from app.autofill.page import fields as fields_of
from app.autofill.planner import FieldInfo as F
from app.autofill.planner import classify, match_answer, pick_option, plan_fill
from app.autofill.runner import run
from app.blocked_sites import blocked_host
from app.llm import get_llm
from app.main import app
from app.models import JobPosting, utcnow

from .conftest import FakeLLM, register

PROFILE = {"first_name": "Kush", "last_name": "Sharma", "email": "kush@example.com", "phone": "+91 98765 43210",
           "linkedin_url": "https://linkedin.com/in/kush", "country": "India", "work_authorized": True,
           "needs_sponsorship": False, "willing_to_relocate": None, "expected_ctc": ""}
ANSWERS = [{"question": "Why do you want to work here?", "answer": "The role matches my RL and systems work."}]


# ------------------------------------------------------------------ planner (pure)
def test_classify_labels():
    assert classify("First Name *") == "first_name"
    assert classify("", name="urls[GitHub]") == "github_url"
    assert classify("Expected CTC (in LPA)") == "expected_ctc"
    assert classify("Are you legally authorized to work in India?") == "work_authorized"
    assert classify("Current / Last position title *") == "current_title" and classify("Current or most recent employer") == "current_company"
    for sensitive in ("Gender", "Date of birth", "Disability status", "Aadhaar number", "Veteran status"):
        assert classify(sensitive) == "sensitive", sensitive


def test_plan_never_touches_sensitive_fields_or_existing_values():
    fields = [F(0, 0, "input", "text", label="Gender identity"), F(0, 1, "input", "text", label="Phone", value="already there"),
              F(0, 2, "input", "checkbox", label="I agree to the terms", required=True)]
    plan = plan_fill(fields, PROFILE, ANSWERS, None, None)
    assert plan.actions == [] and plan.sensitive == ["Gender identity"] and plan.needs_input == ["I agree to the terms"]


def test_a_password_is_never_filled_in_whatever_it_is_called():
    boxes = [F(0, i, "input", "password", label=label) for i, label in enumerate(("Password", "Email password", "Phone"))]
    plan = plan_fill([*boxes, F(0, 9, "input", "password", label="Repeat it", value="set")], PROFILE, [{"question": "Password", "answer": "no"}], None, None)
    assert plan.actions == [] and plan.needs_input == ["Password", "Email password", "Phone"]


def test_a_box_that_says_so_is_left_empty():
    boxes = [F(0, i, "input", "text", label=label, required=True) for i, label in enumerate((
        "Enter website. This input is for robots only, do not enter if you're human.", "Leave this field blank (phone)", "Please keep the box empty: email",
        "Phone: if you are human, leave this field blank"))]
    plan = plan_fill(boxes, {**PROFILE, "portfolio_url": "https://kush.example.com"}, [], None, None)
    assert plan.actions == [] and plan.needs_input == []
    ordinary = [F(0, i, "input", "text", label=label) for i, label in enumerate(("LinkedIn URL (leave blank if you don't have one)", "Phone (if none, leave blank)"))]
    assert [a.key for a in plan_fill(ordinary, PROFILE, [], None, None).actions] == ["linkedin_url", "phone"]


def test_the_location_in_a_line_of_your_cv_is_not_where_you_live():
    def filled(*labels):
        plan = plan_fill([F(0, i, "input", "text", label=label) for i, label in enumerate(labels)], {**PROFILE, "city": "Noida", "college": "BITS"}, [], None, None)
        return [labels[a.idx] for a in plan.actions]

    assert filled("Email", "Location", "City") == ["Email", "Location", "City"]
    assert filled("Job Title", "Company", "Description", "Location", "Start date", "School", "Major", "Location", "Phone", "Location") == ["School", "Phone", "Location"]
    assert filled("Current company", "Location") == ["Location"]  # that's asked of you


def test_an_option_is_matched_by_whole_words():
    assert pick_option(["Select", "Yes", "No"], "Technology Intern", "current_title") is None
    assert pick_option(["Bachelors Degree", "Masters Degree"], "Bachelor", "degree") == "Bachelors Degree"
    assert pick_option(["Computer Science", "Economics"], "B.E. Computer Science", "major") == "Computer Science"


def test_yes_no_only_when_profile_says_so():
    fields = [F(0, 0, "select", "select", label="Willing to relocate?", options=["Yes", "No"], required=True)]
    assert plan_fill(fields, PROFILE, [], None, None).needs_input == ["Willing to relocate?"]
    plan = plan_fill(fields, {**PROFILE, "willing_to_relocate": False}, [], None, None)
    assert [(a.op, a.value) for a in plan.actions] == [("select", "No")]


def test_answer_bank_matching():
    assert match_answer("Why do you want to work here? *", ANSWERS) == ANSWERS[0]["answer"]
    assert match_answer("Describe a conflict with a teammate", ANSWERS) is None


def test_blocked_hosts():
    assert blocked_host("www.linkedin.com") and blocked_host("naukri.com") and not blocked_host("boards.greenhouse.io")


# ------------------------------------------------------------------ endpoint
@pytest.fixture()
def popen(monkeypatch):
    calls = []

    class FakePopen:
        def __init__(self, args, **kw):
            calls.append((args, kw))

    monkeypatch.setattr("app.autofill.launch.subprocess.Popen", FakePopen)
    return calls


def test_autofill_endpoint_builds_payload(client, popen, monkeypatch):
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    monkeypatch.setattr("app.browser.installed", lambda: True)
    h = register(client)
    client.put("/api/settings/profile", json={"first_name": "Kush", "phone": "+91 1", "work_authorized": True, "about": "For the AI"}, headers=h)
    r = client.post("/api/resumes", json={"name": "base", "content": "x"}, headers=h).json()
    client.post(f"/api/resumes/{r['id']}/pdf", files={"file": ("cv.pdf", b"%PDF-1.4 test", "application/pdf")}, headers=h)
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": "https://boards.greenhouse.io/acme/jobs/1",
                                               "resume_version_id": r["id"]}, headers=h).json()
    client.post(f"/api/applications/{a['id']}/answer", json={"question": "Why Acme?"}, headers=h)
    res = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=h)
    assert res.status_code == 200, res.text
    assert res.json()["started"] and res.json()["warnings"] == []
    args, kw = popen[0]
    assert args[1:3] == ["-m", "app.autofill"] and kw["cwd"].endswith("backend")
    payload = json.loads(Path(args[3]).read_text())
    assert payload["url"].startswith("https://boards.greenhouse.io") and payload["profile"]["phone"] == "+91 1"
    assert (payload["company"], payload["role"]) == ("Acme", "SWE")  # whose site to trust, and which job
    assert "For the AI" not in json.dumps(payload)
    assert Path(payload["resume_pdf"]).name == "Resume.pdf" and Path(payload["resume_pdf"]).read_bytes() == b"%PDF-1.4 test"
    assert {"question": "Why Acme?", "answer": "Because"} in payload["answers"]
    assert payload["channel"] == ("msedge" if sys.platform == "win32" else None)
    assert client.get(f"/api/applications/{a['id']}/autofill", headers=h).json()["state"] == "none"
    Path(payload["result_path"]).write_text(json.dumps({**runner.new_result(payload["url"]), "state": "filled", "filled": 7}))
    going = client.get(f"/api/applications/{a['id']}/autofill", headers=h).json()
    assert (going["state"], going["filled"], going["posting_url"]) == ("filled", 7, None)


@pytest.mark.parametrize(("url", "twin", "opens", "says"), [
    ("https://boards.greenhouse.io/acme/jobs/1", None, "https://boards.greenhouse.io/acme/jobs/1", "from the job's page to the application form"),
    ("https://jobsforfreshers.example/acme/", None, "https://jobsforfreshers.example/acme/", "goes on from there to Acme's own page"),
    ("https://www.shine.com/jobs/1", None, "https://www.shine.com/jobs/1", "press Apply there yourself"),
    # A check has found the company's own page since: it starts there, also when the link was one it never opens.
    ("https://in.linkedin.com/jobs/view/1", "https://careers.acme.com/job/12345", "https://careers.acme.com/job/12345", "application form"),
])
def test_where_it_starts_and_what_it_says(client, db, popen, monkeypatch, url, twin, opens, says):
    monkeypatch.setattr("app.browser.installed", lambda: True)
    h = register(client)
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": url}, headers=h).json()
    if twin:
        db.add(JobPosting(user_id=1, source="alert:linkedin", url=url, twin_url=twin, twin_source="page", title="SWE", company="Acme", dedupe_key="x",
                          status="added", application_id=a["id"], fetched_at=utcnow()))
        db.commit()
    started = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=h).json()
    assert says in started["message"] and json.loads(Path(popen[0][0][3]).read_text())["url"] == opens
    yours = "https://apply.example/the-link-you-put-there"
    client.patch(f"/api/applications/{a['id']}", json={"job_url": yours}, headers=h)
    client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=h)
    assert json.loads(Path(popen[1][0][3]).read_text())["url"] == yours


GOOGLE_FORM = "https://docs.google.com/forms/d/e/1FAIpQLSc3K8zCRIt7hN5y8cIlTd/viewform"
BLOG = "https://jobsforfreshers.example/acme/"


# yours: whose page the link opens is known. unproven: the job in Discover, and the application, warn of the form.
@pytest.mark.parametrize(("source", "url", "twin", "job_url", "company", "yours", "unproven"), [
    ("serpapi", BLOG, GOOGLE_FORM, GOOGLE_FORM, "Acme", False, True),  # added from Discover, once a check had read the blog
    ("serpapi", BLOG, GOOGLE_FORM, BLOG, "Acme", False, True),  # added before that
    ("manual", BLOG, GOOGLE_FORM, GOOGLE_FORM, "Acme", False, True),  # you imported the blog's page: the form on it you've never seen
    ("manual", BLOG, GOOGLE_FORM, BLOG, "Acme", False, True),
    ("alert:email", GOOGLE_FORM + "?utm_source=mail", None, GOOGLE_FORM, "Acme", False, True),
    ("serpapi", BLOG, GOOGLE_FORM, GOOGLE_FORM, "Google", False, True),  # docs.google.com is no proof for Google either
    ("serpapi", BLOG, "https://sites.google.com/view/hiring-2027/apply", "https://sites.google.com/view/hiring-2027/apply", "Google", False, True),
    ("manual", GOOGLE_FORM, None, GOOGLE_FORM, "Acme", True, False),  # you imported it
    ("greenhouse:acme", GOOGLE_FORM, None, GOOGLE_FORM, "Acme", True, False),  # the company's own list has it
    ("alert:email", "https://app.joinsuperset.com/students/jobprofiles/1", None, "https://app.joinsuperset.com/students/jobprofiles/1", "Acme", False, False),
    ("serpapi", BLOG, "https://careers.acme.com/job/12345", "https://careers.acme.com/job/12345", "Acme", False, False),
    (None, None, None, GOOGLE_FORM, "Acme", True, False),  # an application you wrote yourself
    (None, None, None, "https://freshershunt.in/acme-2027/", "Acme", False, False),  # a form on a blog's own page isn't the company's
])
def test_which_forms_need_your_word_that_theyre_the_companys(client, db, popen, monkeypatch, source, url, twin, job_url, company, yours, unproven):
    monkeypatch.setattr("app.browser.installed", lambda: True)
    h = register(client)
    a = client.post("/api/applications", json={"company": company, "role": "SWE", "job_url": job_url}, headers=h).json()
    if source:
        db.add(JobPosting(user_id=1, source=source, url=url, twin_url=twin, twin_source=twin and "page", title="SWE", company=company, dedupe_key="x",
                          status="added", application_id=a["id"], fetched_at=utcnow()))
        db.commit()
        assert client.get("/api/jobs?status=added", headers=h).json()["items"][0]["unproven_form"] is unproven
    assert client.get(f"/api/applications/{a['id']}", headers=h).json()["unproven_form"] is unproven
    assert client.patch(f"/api/applications/{a['id']}", json={"notes": "x"}, headers=h).json()["unproven_form"] is unproven
    said = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=h).json()["message"]
    assert ("Anybody can make such a form" in said) is unproven and json.loads(Path(popen[0][0][3]).read_text())["yours"] is yours
    # A link that you put there since is one you gave.
    assert client.patch(f"/api/applications/{a['id']}", json={"job_url": "https://forms.gle/another"}, headers=h).json()["unproven_form"] is False


def test_you_say_that_a_form_is_theirs_and_only_when_asked(client, db, popen, monkeypatch, settings):
    monkeypatch.setattr("app.browser.installed", lambda: True)
    owner, friend = register(client), register(client, "f@example.com")
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": GOOGLE_FORM}, headers=owner).json()
    at = f"/api/applications/{a['id']}/autofill"
    assert client.post(f"{at}/go-on", headers=owner).status_code == 422  # nothing is open
    client.post(at, json={}, headers=owner)
    payload = json.loads(Path(popen[0][0][3]).read_text())
    asking = {**runner.new_result(GOOGLE_FORM), "state": "waiting", "note": "Is this form really Acme's?", "asks": True}
    Path(payload["result_path"]).write_text(json.dumps(asking))
    assert client.get(at, headers=owner).json()["asks"] is True
    assert client.post(f"{at}/go-on", headers=friend).status_code == 403 and not Path(payload["yes_path"]).exists()
    going = client.post(f"{at}/go-on", headers=owner).json()
    assert (going["asks"], going["state"], going["note"]) == (False, "looking", "") and Path(payload["yes_path"]).exists()
    assert client.get(at, headers=owner).json()["asks"] is False  # until the window has looked again
    client.post(at, json={}, headers=owner)
    assert not Path(payload["yes_path"]).exists()  # the next run asks again
    client.post(at, json={}, headers=owner)
    Path(payload["result_path"]).write_text(json.dumps({**asking, "state": "ended"}))  # you closed the window right after your answer
    Path(payload["yes_path"]).touch()
    assert client.post(f"{at}/go-on", headers=owner).status_code == 422 and client.get(at, headers=owner).json()["state"] == "ended"
    settings(autofill_enabled=False)
    assert client.post(f"{at}/go-on", headers=owner).status_code == 403


def test_autofill_guards(client, popen, monkeypatch, settings):
    monkeypatch.setattr("app.browser.installed", lambda: True)
    owner = register(client)
    friend = register(client, "friend@example.com")
    a = client.post("/api/applications", json={"company": "X", "role": "Y"}, headers=owner).json()
    assert client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=owner).status_code == 422  # no link
    client.patch(f"/api/applications/{a['id']}", json={"job_url": "https://www.linkedin.com/jobs/view/123"}, headers=owner)
    r = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=owner)
    assert r.status_code == 422 and "LinkedIn" in r.json()["detail"]
    b = client.post("/api/applications", json={"company": "X", "role": "Y", "job_url": "https://jobs.lever.co/x/1"}, headers=friend).json()
    assert client.post(f"/api/applications/{b['id']}/autofill", json={}, headers=friend).status_code == 403  # not the owner
    settings(autofill_enabled=False)
    assert client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=owner).status_code == 403
    assert popen == []


# ------------------------------------------------------------------ real browser (opt-in: JT_TEST_BROWSER=/path/to/chrome)
BROWSER = os.environ.get("JT_TEST_BROWSER")


@pytest.fixture()
def form_server():
    root = Path(__file__).parent / "fixtures" / "forms"
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(root)))
    server.RequestHandlerClass.log_message = lambda *a, **k: None
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_browser_fills_form_and_never_submits(form_server, tmp_path):
    from playwright.sync_api import sync_playwright


    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(f"{form_server}/apply.html")
        plan = plan_fill(fields_of(page), PROFILE, ANSWERS, str(pdf), None)
        _, failed = hands.carry_out(page, plan)
        got = page.evaluate("""() => ({
            first: first_name.value, last: last_name.value, email: email.value, phone: phone.value, li: li.value,
            auth: auth.value, spon: document.querySelector('input[name=spon]:checked')?.parentElement.textContent.trim(),
            gender: gender.value, why: why.value, ctc: ctc.value, consent: consent.checked, files: resume.files.length,
            submitted: window.__submitted === true })""")
        browser.close()
    assert failed == []
    assert got == {"first": "Kush", "last": "Sharma", "email": "kush@example.com", "phone": "+91 98765 43210",
                   "li": "https://linkedin.com/in/kush", "auth": "Yes", "spon": "No", "gender": "", "why": ANSWERS[0]["answer"],
                   "ctc": "", "consent": False, "files": 1, "submitted": False}
    assert set(plan.needs_input) == {"Expected CTC *", "I agree to the privacy policy"}
    assert plan.sensitive == ["Gender"]


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_multi_step_form_behind_apply_sign_in_and_custom_dropdowns(form_server, tmp_path, monkeypatch):
    """A Workday-shaped site: the Apply button appears late, then "Apply Manually", a sign-in step, and a form in
    steps whose dropdowns are buttons and type-to-search boxes. The test signs in and moves to the next step itself,
    as you would; the helper fills each step as it appears and never signs in, moves on or submits."""
    from playwright.sync_api import sync_playwright


    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    monkeypatch.setattr(job_pages, "PLATFORMS", ("127.0.0.1",))  # the test server is the hiring platform here
    payload = {"url": f"{form_server}/workday.html", "company": "Fiserv", "role": "Technology Analyst Trainee",
               "profile": {**PROFILE, "how_heard": "LinkedIn"}, "answers": ANSWERS, "resume_pdf": str(pdf), "cover_letter": None}
    result = runner.new_result(payload["url"])
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, headless=True, args=["--no-sandbox"])
        ctx = browser.new_context()
        page, helper = ctx.new_page(), runner.Helper(payload, result, lambda: None)
        helper.start(page)
        helper.settle(ctx)  # waits for Apply, then Apply Manually
        assert page.input_value("#user") == "" and result["filled"] == 0  # sign-in pages are yours
        assert result["state"] == "waiting" and "Sign in" in result["note"]

        page.click("#signin")  # you sign in
        helper.settle(ctx)
        step1 = page.evaluate("() => ({first: first.value, last: last.value, country: country.textContent, "
                              "phone: document.getElementById('phone')?.value})")
        assert step1 == {"first": "Kush", "last": "Sharma", "country": "India", "phone": "+91 98765 43210"}  # phone appeared after the country
        page.fill("#phone", "")  # you clear a field: it stays cleared
        helper.settle(ctx)
        assert page.input_value("#phone") == ""

        page.click("#next")  # you click Save and Continue
        helper.settle(ctx)
        step2 = page.evaluate("() => ({spon: spon.textContent, heard: document.getElementById('heard-value').value, "
                              "files: cv.files.length, steps: window.__steps, submitted: window.__submitted})")
        browser.close()
    assert step2 == {"spon": "No", "heard": "LinkedIn", "files": 1, "steps": 1, "submitted": False}
    assert result["filled"] == 7 and result["ok"]


def test_planner_chooses_from_custom_dropdowns_and_skips_unpicked_placeholders():
    fields = [F(0, 0, "listbox", "listbox", label="Country *"), F(0, 1, "input", "combobox", label="How did you hear about us?"),
              F(0, 2, "listbox", "listbox", label="Gender")]
    plan = plan_fill(fields, {**PROFILE, "how_heard": "Referral"}, [], None, None)
    assert [(a.op, a.value) for a in plan.actions] == [("choose", "India"), ("choose", "Referral")]
    assert plan.sensitive == ["Gender"]


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_runner_end_to_end_writes_result(form_server, tmp_path, monkeypatch):
    monkeypatch.setattr(job_pages, "PLATFORMS", ("127.0.0.1",))
    payload = {"url": f"{form_server}/job.html", "company": "Acme", "role": "Software Engineer", "profile": PROFILE, "answers": ANSWERS,
               "resume_pdf": None, "cover_letter": None,
               "result_path": str(tmp_path / "result.json"), "profile_dir": str(tmp_path / "profile"), "headless": True,
               "executable_path": BROWSER, "browser_args": ["--no-sandbox"]}
    result = run(payload, wait_for_close=False)
    assert result["ok"] and result["filled"] >= 6 and "Resume/CV *" in result["needs_input"]
    assert result["url"].endswith("/apply.html")  # it followed the "Apply now" link, not the search form
    assert json.loads((tmp_path / "result.json").read_text()) == result and result["state"] == "ended"
    blocked = run({**payload, "url": "https://www.linkedin.com/jobs/view/1"}, wait_for_close=False)
    assert not blocked["ok"] and "doesn't allow" in blocked["error"]


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_search_box_inside_a_form_is_opened_without_submitting_it(form_server):
    """A real Enter in a text box submits its form. The helper's Enter reaches the page's search box as a script
    event, which lists the matches but never submits."""
    from playwright.sync_api import sync_playwright


    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(f"{form_server}/search.html")
        hands.choose(page.main_frame, page.locator("#heard"), "LinkedIn", "how_heard")
        got = page.evaluate("() => ({heard: document.getElementById('heard-value').value, submitted: window.__submitted})")
        with pytest.raises(hands.WouldSubmit):  # its dropdown is a submit button: not clicked, left for you
            hands.choose(page.main_frame, page.locator("#country"), "India", "country")
        still = page.evaluate("() => window.__submitted")
        browser.close()
    assert got == {"heard": "LinkedIn", "submitted": False} and still is False


def test_typed_text_never_carries_a_line_break():
    typed = []

    class Keyboard:
        def type(self, text, delay=0):
            typed.append(text)

    class Page:
        keyboard = Keyboard()

    hands.type_text(Page(), "Line one\r\nLine two\n")
    assert typed == ["Line one Line two "]
