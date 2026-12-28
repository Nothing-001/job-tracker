"""The AI drafts answers to what a form still asks, and you approve each one before it goes in (Kush, 29 Dec 2026). What it may draft, what a
draft has to show, and that nothing is typed without your approval."""

import json
import os
from pathlib import Path

import pytest

from app.autofill import launch, runner
from app.autofill.drafts import is_about, is_quoted, may_be_drafted, rules_out_ai, the_no_among, worked_here
from app.llm import get_llm
from app.main import app
from app.models import AIOutput

from .conftest import FakeLLM
from .made_up_web import ACME, SITES, in_a_browser, settle_again

RESUME = "Asha Verma\nBuilt a job board in FastAPI and React, with a PostgreSQL database.\nLanguages: Python, C++, SQL\nIntern at Globex, 2026: automated reports with Python (pandas)."


# ------------------------------------------------------------------ which questions (their wordings are from 41 real forms)
def test_the_ai_may_draft_what_your_resume_can_answer():
    for label in ("Do you have experience in React.js? *", "Achievements/Accomplishments you are proud of *", "Codeforces Rating *", "Past Internship *", "Why do you want to work at Acme? *",
                  "Describe a situation where you used logs, SQL, or monitoring tools to troubleshoot an issue. *", "Which programming languages are you most proficient in?",
                  "Can you give an example of an issue where the infrastructure was healthy, but the application was failing? *", "Have you previously worked at or consulted for Acme? *",
                  "Do you have hands-on experience with Claude Code/Similar AI tools? Please share examples of how you've used it in your work. *"):
        assert may_be_drafted(label, "Acme"), label


def test_the_rest_stays_with_you():
    for label in ("I confirm that I have read the Acme Privacy Notice *", "Do you consent to the privacy policy? *", "GDPR *", "Please Review the NDA and indicate your agreement by typing your full name below *",
                  "Do you have any family members with experience at Acme? *", "Do you know any current or former employee of Acme? *", "Were you referred by an Acme employee? *",
                  "Are you bound by a non-compete with a company you worked for? *", "Do you serve as a board member or company director? *", "Have you been involved in projects as a government official? *",
                  "What is your expected CTC, given your experience? *", "Are you comfortable working from the office? *", "Are you currently based in Bangalore? *", "Are you willing to work night shifts? *",
                  "Will you be available for an internship from January to May 2027? *", "Have you previously applied to work at Acme? *", "If yes, please describe the project *",
                  "How many E's are in 17? *", "What is the one word that comes to your mind when you think of Acme? *", "Gender *", "Do you have a disability that affects your work? *", "Aadhaar number *",
                  "Are you authorized to work in India? *", "Total years of experience *", "Some question nobody has thought of *"):
        assert not may_be_drafted(label, "Acme"), label


def test_a_form_that_rules_out_ai_is_recognised():
    assert rules_out_ai("I confirm that my application materials and interview responses reflect my own work and were not generated, edited, or supplemented by AI tools")
    assert rules_out_ai("Did you use ChatGPT or other AI to write your answers? *")
    for label in ("Do you have hands-on experience with Claude Code/Similar AI tools? Please share examples of how you've used it in your work. *", "Describe an AI project you built *",
                  "How have you used AI in the applications you've built? *",
                  "I confirm the information in this application is true and correct"):
        assert not rules_out_ai(label), label


def test_whether_it_asks_about_working_there():
    assert worked_here("Do you currently work for, or have you previously worked for Acme? *", "Acme Technologies Ltd") and worked_here("Have you ever been employed by us? *", "Acme")
    for label in ("Have you worked on L2/L3 support? *", "Are you currently, or have you ever been, employed by Deloitte? *", "Acme is an office-first culture: employees are required to work in the office",
                  "Have you previously applied to work at Acme?", "Do you have relatives employed by Acme?"):
        assert not worked_here(label, "Acme"), label
    assert the_no_among(["Yes, I currently work for Acme", "No, I have never worked for Acme"]) == "No, I have never worked for Acme"
    assert the_no_among(["I have never been employed by Acme", "I am an employee"]) == "I have never been employed by Acme" and the_no_among(["Current", "Former"]) is None


def test_what_backs_an_answer_has_to_be_there_and_about_it():
    assert is_quoted("Built a job  board in FastAPI and React", RESUME) and is_quoted("Built a job board … automated reports with Python", RESUME)
    assert not is_quoted("Built a job board in Django", RESUME) and not is_quoted("Built a job board … led a team", RESUME) and not is_quoted("", RESUME) and not is_quoted("Python", RESUME)
    assert is_about("Do you have experience with Python? *", "Languages: Python, C++, SQL") and not is_about("Do you have experience in Java development? *", "Languages: Python, C++, SQL")
    assert not is_about("Have you used scripting languages such as Python or Shell for test automation? *", "automated reports with Python (pandas)")


# ------------------------------------------------------------------ drafting
class Drafting(FakeLLM):
    """An AI that answers a form's questions with what a test gives it."""

    def __init__(self, says):
        super().__init__()
        self.says = says

    def complete_json(self, system, prompt, schema, **kw):
        self.calls.append(prompt)
        return {"answers": [{"number": n, "answer": a, "quote": q} for n, (a, q) in self.says.items()]}


def question(n, text, *options, long=False, most=0):
    return {"id": n, "question": text, "options": list(options), "long": long, "most": most}


@pytest.fixture()
def filling(client, h, popen):
    """An application whose form is open and still asks these: filling(questions, says) gives its id and the AI."""
    def start(questions, says=None, state="filled"):
        resume = client.post("/api/resumes", json={"name": "base", "content": RESUME}, headers=h).json()["id"]
        client.post(f"/api/resumes/{resume}/pdf", files={"file": ("cv.pdf", b"%PDF-1.4 test", "application/pdf")}, headers=h)
        a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": "https://boards.greenhouse.io/acme/jobs/1", "resume_version_id": resume, "jd_text": "Python"},
                        headers=h).json()["id"]
        client.post(f"/api/applications/{a}/autofill", json={}, headers=h)
        path = Path(json.loads(Path(popen[-1][0][3]).read_text())["result_path"])
        path.write_text(json.dumps({**runner.new_result("https://x"), "state": state, "open": questions}), encoding="utf-8")
        ai = Drafting(says or {})
        app.dependency_overrides[get_llm] = lambda: ai
        return a, ai, path
    return start


def test_a_draft_is_shown_only_when_your_resume_or_your_facts_back_it(client, h, filling, db):
    board = "Built a job board in FastAPI and React"
    a, ai, _ = filling([question(1, "Do you have experience with Python?", "Yes", "No"), question(2, "Do you have experience in Java?", "Yes", "No"),
                        question(3, "Describe a project you built", long=True), question(4, "Describe a hard bug you fixed", long=True), question(5, "Which frameworks have you used?", "Django", "FastAPI"),
                        question(6, "Achievements"), question(7, "Describe your best project in short", most=20)],
                       {1: ("Yes", "Languages: Python, C++, SQL"), 2: ("Yes", "Languages: Python, C++, SQL"), 3: ("I built a job board in FastAPI and React for Initech.", board), 4: ("I fixed a race.", "fixed a race in Kafka"),
                        5: ("Flask", board), 6: ("I cut costs by [X%].", board), 7: ("A job board in FastAPI and React", board), 9: ("Yes", board)})
    drafts = client.post(f"/api/applications/{a}/autofill/drafts", headers=h).json()
    assert [(d["id"], d["answer"]) for d in drafts] == [(1, "Yes"), (3, "I built a job board in FastAPI and React for Initech.")]
    assert drafts[1]["quote"] == board and drafts[1]["unbacked"] == ["Initech"]  # you're told what neither of them has
    assert len(ai.calls) == 1 and "Options: Yes | No" in ai.calls[0] and "At most 20 characters." in ai.calls[0]
    assert db.query(AIOutput).count() == 0  # a draft is nothing that a form may be filled in with


def test_whether_you_have_worked_there_is_read_off_your_resume(client, h, filling):
    asked = question(1, "Have you previously worked for Acme?", "Yes, I have", "No, never")
    a, ai, _ = filling([asked])
    assert client.post(f"/api/applications/{a}/autofill/drafts", headers=h).json() == [{"id": 1, "answer": "No, never", "quote": "", "unbacked": []}] and ai.calls == []
    client.put("/api/settings/profile", json={"about": "In 2025 I was a campus ambassador for Acme."}, headers=h)
    assert client.post(f"/api/applications/{a}/autofill/drafts", headers=h).json() == []  # what that counts as is yours to say


def test_an_answer_goes_on_its_way_only_once_you_approve_it(client, h, filling, popen, db):
    a, _, path = filling([question(1, "Why Acme?", long=True, most=60), question(2, "Do you have experience with Python?", "Yes", "No")])

    def approve(n, answer):
        return client.post(f"/api/applications/{a}/autofill/answers", json={"id": n, "answer": answer}, headers=h)

    waiting = lambda: sorted(p.name for p in path.parent.glob("*-approved-*"))  # noqa: E731
    for n, answer, why in ((1, "I cut costs by [X%].", "gap in [brackets]"), (1, "x" * 61, "at most 60 characters"), (2, "Perhaps", "own options"), (3, "Yes", "doesn't ask this any more")):
        r = approve(n, answer)
        assert r.status_code == 422 and why in r.json()["detail"], r.text
    assert waiting() == [] and db.query(AIOutput).count() == 0
    assert approve(1, "  I like your work on compilers. ").status_code == 200
    assert waiting() == [f"{a}-approved-1.json"] and json.loads((path.parent / waiting()[0]).read_text()) == {"answer": "I like your work on compilers."}
    client.post(f"/api/applications/{a}/autofill", json={}, headers=h)  # the next time, it's there from the start, and nothing old is waiting
    assert {"question": "Why Acme?", "answer": "I like your work on compilers."} in json.loads(Path(popen[-1][0][3]).read_text())["answers"] and waiting() == []


def test_with_the_window_closed_an_answer_is_kept_for_the_next_time(client, h, filling, db):
    a, _, path = filling([question(1, "Why Acme?")], state="ended")
    assert client.post(f"/api/applications/{a}/autofill/answers", json={"id": 1, "answer": "Compilers."}, headers=h).status_code == 200
    assert list(path.parent.glob("*-approved-*")) == [] and db.query(AIOutput).one().output["answer"] == "Compilers."


def test_the_page_knows_whether_the_window_is_still_open(client, h, filling):
    a, _, path = filling([])
    is_open = lambda: client.get(f"/api/applications/{a}", headers=h).json()["filling"]  # noqa: E731
    assert is_open() and client.get(f"/api/applications/{a}/autofill", headers=h).json()["state"] == "filled"
    os.utime(path, (path.stat().st_atime, path.stat().st_mtime - launch.SILENT - 5))  # the laptop was shut down with it open
    assert not is_open() and client.get(f"/api/applications/{a}/autofill", headers=h).json()["state"] == "ended"


# ------------------------------------------------------------------ in the window
ASKS = """<title>Apply | Acme</title><h1>Software Engineer (Freshers)</h1><dialog open id="all"><form method="post" action="/send"><label>First name <input id="first"></label>
  <label>Email <input id="email" type="email"></label><label for="cv">Resume *</label><input id="cv" type="file">
  <label for="why">Why do you want to work at Acme? *</label><textarea id="why" maxlength="300"></textarea>
  <label for="python">Do you have experience with Python? *</label><select id="python"><option>Select one<option>Yes<option>No</select>
  <fieldset><legend>Have you ever worked for Acme? *</legend><label><input type="radio" name="here" id="was"> Yes</label><label><input type="radio" name="here" id="never"> No</label></fieldset>
  <div class="field"><label for="docker">Do you have hands-on experience with Docker? *</label><input id="docker" role="combobox" aria-autocomplete="list"><b class="x-singleValue"></b><div role="listbox"></div></div>
  <label for="pay">Expected salary in lakhs *</label><input id="pay"><label><input id="true" type="checkbox" required> I confirm that all of this is true *</label>ALSO<button>Submit application</button></form></dialog><script>
  const [box, chosen, shown] = [docker, docker.nextElementSibling, docker.nextElementSibling.nextElementSibling];
  box.onclick = () => shown.replaceChildren(...['Yes', 'No'].map(o => { const line = document.createElement('div'); line.setAttribute('role', 'option'); line.textContent = o;
    line.onclick = () => { chosen.textContent = o; box.value = ''; shown.replaceChildren(); }; return line; }));
  shown.onmousedown = e => e.preventDefault(); box.onblur = () => shown.replaceChildren();
  document.addEventListener('keydown', e => { if (e.key === 'Escape') all.close(); });
</script>"""
FILLED = "() => [why.value, python.value, was.checked, never.checked, docker.nextElementSibling.textContent, pay.value, all.open]"


def asking(helped, also=""):
    return helped({**SITES, "careers.acme.test/apply/2016168": ASKS.replace("ALSO", also)}, ACME)


@in_a_browser
def test_nothing_is_typed_before_you_approve_it_and_then_only_that(helped, tmp_path):
    web, ctx, helper, result = asking(helped)
    page = ctx.pages[-1]
    assert [(q["question"], q["options"], q["long"], q["most"]) for q in result["open"]] == [
        ("Why do you want to work at Acme?", [], True, 300), ("Do you have experience with Python?", ["Yes", "No"], False, 0), ("Have you ever worked for Acme?", ["Yes", "No"], False, 0),
        ("Do you have hands-on experience with Docker?", ["Yes", "No"], False, 0)]
    assert page.evaluate(FILLED) == ["", "Select one", False, False, "", "", True]  # its lists were read, and nothing else happened
    assert {"Expected salary in lakhs *", "I confirm that all of this is true *"} <= set(result["needs_input"]) and "Compilers" not in page.content()
    numbers = {q["question"].split()[-1]: q["id"] for q in result["open"]}

    def approve(which, answer):
        (tmp_path / f"approved-{numbers[which]}.json").write_text(json.dumps({"answer": answer}))
        settle_again(helper, ctx)

    approve("Docker?", "Yes")
    assert page.evaluate(FILLED) == ["", "Select one", False, False, "Yes", "", True] and result["put_in"] == {str(numbers["Docker?"]): "in"}
    approve("Acme?", "No")  # the last question that ends like this is the one on working there
    assert page.evaluate(FILLED) == ["", "Select one", False, True, "Yes", "", True]
    assert [q["question"] for q in result["open"]] == ["Why do you want to work at Acme?", "Do you have experience with Python?"] and "Do you have hands-on experience with Docker? *" not in result["needs_input"]
    page.fill("#why", "My own words")  # you answer it yourself, and then approve a draft that the other page still shows
    page.select_option("#python", "No")
    settle_again(helper, ctx)
    assert result["open"] == [] and result["needs_input"] == ["Expected salary in lakhs *", "I confirm that all of this is true *"]
    (tmp_path / "approved-1.json").write_text(json.dumps({"answer": "Compilers"}))  # to the first question, "Why do you want to…"
    settle_again(helper, ctx)
    assert page.input_value("#why") == "My own words" and page.input_value("#python") == "No" and "any more" in " ".join(result["put_in"].values())
    assert web.sent == [] and list(tmp_path.glob("approved-*")) == []


@in_a_browser
def test_a_form_that_rules_out_ai_gets_no_drafts(helped):
    _, ctx, _, result = asking(helped, '<label><input type="checkbox" required> I confirm that my application was not written with the help of AI *</label>')
    assert (result["no_ai"], result["open"]) == (True, []) and "Why do you want to work at Acme? *" in result["needs_input"]
