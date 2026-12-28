"""The AI answers what a form still asks (Kush, 29 Dec 2026). Which questions it may see, what has to back an answer, that only the long ones go in by
themselves, and that the rest waits for your approval."""

import json
import os
import re
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from app.autofill import handover, hands, launch, left_to_you, runner
from app.autofill.drafts import (
    backs,
    for_an_answer,
    is_about,
    is_long,
    is_on_the_job,
    is_quoted,
    may_be_drafted,
    rule_on_ai,
    the_no_among,
    what_you_claim,
    what_you_did,
    what_you_rule_out,
    worked_here,
)
from app.autofill.page import fields
from app.autofill.planner import plan_fill
from app.autofill.questions import match_answer
from app.llm import LLMError, get_llm
from app.main import app
from app.models import AIOutput, Application, ResumeVersion
from app.services import form_answers

from .conftest import FakeLLM
from .made_up_web import ACME, SITES, in_a_browser, settle_again

RESUME = "Asha Verma\nBuilt a job board in FastAPI and React, with a PostgreSQL database.\nLanguages: Python, C++, SQL\nIntern at Globex, 2026: automated reports with Python (pandas)."


# ------------------------------------------------------------------ which questions (their wordings are from 41 real forms)
def test_the_ai_may_draft_what_your_resume_can_answer():
    for label in ("Do you have experience in React.js? *", "Achievements/Accomplishments you are proud of *", "Codeforces Rating *", "Past Internship *", "Why do you want to work at Acme? *",
                  "Describe a situation where you used logs, SQL, or monitoring tools to troubleshoot an issue. *", "Which programming languages are you most proficient in?",
                  "Can you give an example of an issue where the infrastructure was healthy, but the application was failing? *", "Have you previously worked at or consulted for Acme? *",
                  "Do you have hands-on experience with Claude Code/Similar AI tools? Please share examples of how you've used it in your work. *", "Introduce yourself in a few lines *",
                  "Why should we hire you? *", "What are your strengths? *", "How would you contribute to our team? *", "What is the hardest problem you have solved? *", "Personal statement *"):
        assert may_be_drafted(label, "Acme"), label


def test_the_rest_stays_with_you():
    for label in ("I confirm that I have read the Acme Privacy Notice *", "Do you consent to the privacy policy? *", "GDPR *", "Please Review the NDA and indicate your agreement by typing your full name below *",
                  "Do you have any family members with experience at Acme? *", "Do you know any current or former employee of Acme? *", "Were you referred by an Acme employee? *",
                  "Are you bound by a non-compete with a company you worked for? *", "Do you serve as a board member or company director? *", "Have you been involved in projects as a government official? *",
                  "What is your expected CTC, given your experience? *", "Are you comfortable working from the office? *", "Are you currently based in Bangalore? *", "Are you willing to work night shifts? *",
                  "Will you be available for an internship from January to May 2027? *", "Have you previously applied to work at Acme? *", "If yes, please describe the project *",
                  "How many E's are in 17? *", "What is the one word that comes to your mind when you think of Acme? *", "Gender *", "Do you have a disability that affects your work? *", "Aadhaar number *",
                  "Are you authorized to work in India? *", "Total years of experience *", "Some question nobody has thought of *", "Do you have a valid driver's license? *", "What are your strengths and weaknesses? *", "Where do you see yourself in 5 years? *", "What are your career goals? *",
                  "Why did you leave your last job? *", "Explain any gap in your education *",
                  "How would you rate yourself in Java and Python? *", "Which of the following have you worked with? Select all that apply. *",
                  "Are you currently employed by a client, partner, or competitor of Acme? *",
                  "Do you have any contractual restrictions (e.g. a non-compete clause) that would keep you from being employed by Acme? *"):
        assert not may_be_drafted(label, "Acme"), label


# ------------------------------------------------------------------ employers with a rule on AI
def test_a_rule_on_ai_in_applications_is_recognised():
    """The first six are real: the only four of 128 forms, and two job descriptions."""
    assert rule_on_ai("AI Policy for Interviewers *\nOur interview process is about you. Please do not use any AI tools during any part of the interview process. Please indicate “Yes”.") \
        == "Please do not use any AI tools during any part of the interview process."  # the sentence that says it, for you to read
    for text in ("I confirm that my application materials and interview responses reflect my own work and were not generated, edited, or supplemented by AI tools (e.g., ChatGPT, etc.). *",
                 "I understand and agree that Acme does not permit the use of AI tools or assistance during the interview process. *", "AI Policy for Application *",
                 "Guidance on Candidates' AI Usage: Learn about our policy for using AI in our application process.",
                 "You may use AI tools to assist in preparing your responses, as long as this use is clearly disclosed and you can speak authentically to your work.",
                 "Did you use ChatGPT or other AI to write your answers? *", "Responses that appear to be AI-generated will be rejected.", "Why do you want to work here? (No AI please)",
                 "Answer in your own words, without the help of ChatGPT.", "Do not use AI in your application or during interviews."):
        assert rule_on_ai(f"We build compilers.\n{text}\nNoida, India"), text


def test_what_the_employer_does_with_ai_is_no_rule_for_you():
    for text in ("Do you consent to your application being evaluated with AI-assisted tool *\nWe use AI-assisted tools to help our recruiters review applications. No decision is made by AI.",
                 "I understand that Acme may use AI tools to assist in the application and interview process.", "Acme may use AI with this application. If you prefer to opt-out, please do not apply here.",
                 "If you prefer to have your application reviewed without AI assistance, you may request a human evaluation.", "I consent to the use of AI-powered note-taking tools during the interview process",
                 "The use of AI or recording tools during live interviews is not permitted.", "Use of AI tools without prior instruction from the interviewer will result in disqualification from the hiring process.",
                 "Use AI-assisted tooling to draft first-pass answers, then review them, never publishing AI output unverified.", "Do you have hands-on experience with AI tools? Please share examples *",
                 "Describe an AI project you built *", "How have you used AI in the applications you've built? *", "I confirm the information in this application is true and correct"):
        assert rule_on_ai(text) == "", text


def test_whether_it_asks_about_working_there():
    assert worked_here("Do you currently work for, or have you previously worked for Acme? *", "Acme Technologies Ltd") and worked_here("Have you ever been employed by us? *", "Acme")
    for label in ("Have you worked on L2/L3 support? *", "Are you currently, or have you ever been, employed by Deloitte? *", "Acme is an office-first culture: employees are required to work in the office",
                  "Have you previously applied to work at Acme?", "Do you have relatives employed by Acme?", "Are you currently employed by a client, partner, or competitor of Acme? *",
                  "Do you have any contractual restrictions (e.g. a non-compete clause) that would keep you from being employed by Acme? *"):
        assert not worked_here(label, "Acme"), label
    assert the_no_among(["Yes, I currently work for Acme", "No, I have never worked for Acme"]) == "No, I have never worked for Acme"
    assert the_no_among(["I have never been employed by Acme", "I am an employee"]) == "I have never been employed by Acme" and the_no_among(["Current", "Former"]) is None


def test_what_backs_an_answer_has_to_be_there_and_about_it():
    assert is_quoted("Built a job  board in FastAPI and React", RESUME) and is_quoted("Built a job board … automated reports with Python", RESUME)
    assert not is_quoted("Built a job board in Django", RESUME) and not is_quoted("Built a job board … led a team", RESUME) and not is_quoted("", RESUME) and not is_quoted("Python", RESUME)
    assert is_about("Do you have experience with Python? *", "Languages: Python, C++, SQL") and not is_about("Do you have experience in Java development? *", "Languages: Python, C++, SQL")
    assert not is_about("Have you used scripting languages such as Python or Shell for test automation? *", "automated reports with Python (pandas)")
    docker, frameworks = "Do you have hands-on experience with Docker? *", "Which frameworks have you used? *"
    assert backs("I have never used Docker", docker, "No", ["Yes", "No"]) and not backs("Languages: Python, C++, SQL", docker, "No", ["Yes", "No"])  # Python says nothing of Docker
    assert not backs("Languages: Python, C++, SQL", docker, "No, but I know containers.", []) and not backs("Languages: Python, C++, SQL", docker, "Yes, for years.", [])
    assert backs("Languages: Python, C++, SQL", "If you code, what have you worked in? *", "Yes. Python and C++.", []) and not backs("Languages: Python, C++, SQL", "Which SIEM platforms do you know? *", "None.", [])
    assert backs("Built a job board in FastAPI", frameworks, "FastAPI", ["Django", "FastAPI"]) and not backs("Built a job board in FastAPI", frameworks, "Django", ["Django", "FastAPI"])


FACTS = """SKILLS
- Languages: C++ and Java are my strongest. I like embedded work.
- Never list these as my skills: Docker, Kubernetes.
- I haven't used:
  Terraform
WORK
- Tuned motors at Globex. Don't claim a patent.

STORIES FOR INTERVIEWS (never put these in a resume, letter or answer)
- The training collapsed and I traced it."""


def test_what_your_facts_rule_out_backs_nothing():
    """Found on 29 Dec 2026: "Never list these as my skills: Docker" had backed "I've used Docker"."""
    facts, stories = for_an_answer(FACTS)
    assert "collapsed" not in facts and "Never list" in facts and "collapsed" in stories and for_an_answer("I like C++.\n- Don't put my age in an answer.") == ("I like C++.", "- Don't put my age in an answer.")
    for line in ("Never list these as my skills: Docker.", "- Docker, Kubernetes: not yet", "I haven't used Docker.", "Don't claim Docker.", "I've never touched Docker.", "My Docker isn't good.",
                 "I have no accuracy figure for Docker.", "No experience with Docker", "I'm good at Python, but not Docker."):
        assert "Docker" not in what_you_claim(line), line
    for line in ("The published 3.0 never activated in my runs; 1.5 did.", "GTrXL did worse, so the adaptive version didn't beat the LSTM.", "Good to lead with for Docker roles."):
        assert what_you_claim(line) == line  # facts, whatever words they're told in
    assert what_you_rule_out(facts) == {"docker", "kubernetes", "terraform"} and what_you_rule_out("I haven't used docker or helm. I know C++, not Rust.\n- Never claim Rust.") >= {"docker", "helm", "rust"}
    assert what_you_rule_out("Don't claim that it did. I held no club positions, so don't suggest any. Languages: C++, Java. Never credit Java for it. Plain and honest, no hype.") == set()
    assert what_you_rule_out("- Docker, Kubernetes: not yet") == {"docker", "kubernetes"}
    claims = what_you_claim(facts)
    assert all(x in claims for x in ("C++ and Java are my strongest.", "I like embedded work.", "Tuned motors at Globex.")) and not any(x in claims for x in ("Docker", "Terraform", "patent"))


def test_which_questions_you_answer_in_your_own_words():
    """By what they ask: many real forms give a story one line."""
    for q in ("Why Acme?", "Achievements you are proud of", "Describe a situation where you used logs", "Which AI frameworks have you worked with?", "Can you give an example of a bug you fixed?", "Skill Sets"):
        assert is_long(q, []), q
    for q in ("Do you have experience with Python? Describe it.", "How many years of experience do you have with AWS?", "Codeforces Rating", "Have you ever worked with us before?"):
        assert not is_long(q, []), q
    assert not is_long("Which of these do you know best?", ["Java", "Python"])


def test_what_a_sentence_says_of_you_and_what_of_the_job():
    assert what_you_did("Acme's MotorX fits what I've done: I tuned motors at Globex, and I'd like to work on Mercury.") == "I've done: I tuned motors at Globex, "
    assert what_you_did("I want to work on MotorX.") == "" and what_you_did("Hands-on experience with Spark, which this role needs.").startswith("Hands-on experience with Spark")
    assert is_on_the_job("Acme's MotorX is new.", "Acme Technologies") and is_on_the_job("The Research Associate role covers Spark.", "Acme") and not is_on_the_job("Built a job board with Spark.", "Acme")


def test_an_answer_you_approved_is_for_that_question_only():
    """Text boxes take a saved answer to a question that's half the same."""
    asked, other = "Describe a project you are proud of", "Describe a project that failed *"
    saved = {"question": asked, "answer": "My job board."}
    assert match_answer(other, [saved]) == saved  # yours from Settings, as before
    assert match_answer(other, [{**saved, "only_there": True}]) is None
    assert match_answer("Describe a project you are  proud of *", [{**saved, "only_there": True}])["answer"] == "My job board."


# ------------------------------------------------------------------ answering
class Answering(FakeLLM):
    """An AI that answers a form's questions with what a test gives it, and finds them fit on a second look, but for its `doubts`."""

    def __init__(self, says):
        super().__init__()
        self.says, self.doubts, self.looks = says, {}, []

    def complete_json(self, system, prompt, schema, **kw):
        if "looks" in schema["properties"]:
            self.looks.append(prompt)
            if isinstance(self.doubts, Exception):
                raise self.doubts
            return {"looks": [{"number": int(n), "fit": int(n) not in self.doubts, "why": self.doubts.get(int(n), "")} for n in re.findall(r"<answer number=(\d+)>", prompt)]}
        self.calls.append(prompt)
        if isinstance(self.says, Exception):
            raise self.says
        return {"answers": [{"number": n, "answer": a, "quote": q} for n, (a, q) in self.says.items()]}


def question(n, text, *options, long=False, most=0, coming=False):
    return {"id": n, "question": text, "options": list(options), "long": long, "most": most, "coming": coming}


@pytest.fixture()
def filling(client, h, popen, db):
    """An application whose form is open and still asks these: filling(questions, says) gives its id, the AI, the result file, and the look that the
    thread behind it takes every second or two."""
    def start(questions, says=None, state="filled", content=RESUME, about="", jd="Python"):
        if about:
            client.put("/api/settings/profile", json={"about": about}, headers=h)
        resume = client.post("/api/resumes", json={"name": "base", "content": content}, headers=h).json()["id"]
        client.post(f"/api/resumes/{resume}/pdf", files={"file": ("cv.pdf", b"%PDF-1.4 test", "application/pdf")}, headers=h)
        a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": "https://boards.greenhouse.io/acme/jobs/1", "resume_version_id": resume, "jd_text": jd},
                        headers=h).json()["id"]
        ai = Answering(says or {})
        app.dependency_overrides[get_llm] = lambda: ai
        client.post(f"/api/applications/{a}/autofill", json={}, headers=h)
        path = Path(json.loads(Path(popen[-1][0][3]).read_text())["result_path"])
        path.write_text(json.dumps({**runner.new_result("https://x"), "state": state, "open": questions}), encoding="utf-8")
        own, asked = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False), set()
        user = db.get(Application, a).user_id

        def look(wanted=lambda: True, anew=False):
            if anew:
                asked.clear()  # you've pressed "Let the AI try"
            return form_answers.look(own, user, a, ai, asked, wanted)

        return a, ai, path, look
    yield start
    app.dependency_overrides.pop(get_llm, None)


def sent(path):
    """The answers on their way to the window, by the question's number."""
    return {int(p.stem.rsplit("-", 1)[1]): json.loads(p.read_text()) for p in path.parent.glob("*-answer-*.json")}


BOARD = "Built a job board in FastAPI and React"


def test_a_long_answer_goes_into_the_form_by_itself_and_the_rest_waits_for_you(client, h, filling, db):
    a, ai, _path, look = filling([question(1, "Describe a project you built", coming=True), question(2, "Do you have experience with Python?", "Yes", "No"), question(3, "Codeforces rating"),
                                  question(4, "Describe a hard bug you fixed", coming=True)],
                                 {1: ("I built a job board in FastAPI and React.", BOARD), 2: ("Yes", "Languages: Python, C++, SQL"), 3: ("1200", "Languages: Python, C++, SQL"), 4: ("I fixed a race.", "fixed a race")})
    look()
    assert sent(_path)[1] == {"question": "Describe a project you built", "answer": "I built a job board in FastAPI and React.", "quote": BOARD, "by_itself": True, "waits": False}
    assert {n: (s["answer"], s["waits"]) for n, s in sent(_path).items() if n != 1} == {2: ("", True), 3: ("", True), 4: ("", False)}  # yours: two with an answer on the application's page
    now = client.get(f"/api/applications/{a}/autofill", headers=h).json()
    assert [d["id"] for d in now["drafts"]] == [1, 2, 3] and now["drafts"][2]["unbacked"] == ["1200"] and (now["tried"], now["busy"], now["trouble"]) == ([1, 2, 3, 4], False, "")  # also the first: the form may not take it
    look()
    assert len(ai.calls) == 1 and db.query(AIOutput).count() == 0  # each question once, and nothing is kept that you haven't approved


def test_what_neither_your_resume_nor_your_facts_say_never_goes_in_by_itself(filling, client, h):
    """Nobody reads a long answer before it's typed. So a skill that your facts rule out, and one that only the job's description or the question names, stop it."""
    asked = [question(n, q, coming=True) for n, q in enumerate(("Describe a project you built", "Describe your work with tools", "Describe how you'd use Spark", "Why Acme?", "Why this role?",
                                                                "Why should we hire you?", "How would you contribute to our team?"), 1)]
    a, _, path, look = filling(asked, {1: ("I built a job board and ran it in Docker.", BOARD), 2: ("I used Kubernetes.", "Never list these as my skills: Docker, Kubernetes"),
                                       3: ("I built a job board, and used Spark for it.", BOARD), 4: ("Acme's Mercury engine fits what I've done: I built a job board in FastAPI.", BOARD),
                                       5: ("I've worked on Mercury before.", BOARD), 6: ("Experience with Spark, which this role needs.", BOARD),
                                       7: ("Your team works on Mercury in Spark, and I'd bring my FastAPI.", BOARD)}, about=FACTS, jd="You'll work on Mercury, in Docker and Spark.")
    look()
    assert {n: bool(s["answer"]) for n, s in sent(path).items()} == {1: False, 2: False, 3: False, 4: True, 5: False, 6: False, 7: True}  # what the job is about may be named, not claimed
    assert {n: s["waits"] for n, s in sent(path).items() if not s["answer"]} == {1: True, 2: False, 3: True, 5: True, 6: True}  # which the window tells you
    waits = {d["id"]: d["unbacked"] for d in client.get(f"/api/applications/{a}/autofill", headers=h).json()["drafts"] if not sent(path)[d["id"]]["answer"]}
    assert waits == {1: ["Docker"], 3: ["Spark"], 5: ["Mercury"], 6: ["Spark"]}  # these you can check


def test_a_skill_you_rule_out_stops_an_answer_however_its_written(filling, client, h):
    """The check on names looks at neither a sentence's first word nor small letters."""
    says = {1: ("Docker was part of my work on a job board.", BOARD), 2: ("I built a job board, and used kubernetes.", BOARD), 3: ("I built a job board. Terraform too.", BOARD),
            4: ("Your team runs Docker, and I'd bring my FastAPI.", BOARD), 5: ("I built a job board, and docker is on this role's list.", BOARD)}
    a, _, path, look = filling([question(n, "Describe a project you built", coming=True) for n in says], says, about=FACTS, jd="Docker")
    look()
    assert {n: bool(s["answer"]) for n, s in sent(path).items()} == {1: False, 2: False, 3: False, 4: True, 5: False}
    assert {d["id"]: d["unbacked"] for d in client.get(f"/api/applications/{a}/autofill", headers=h).json()["drafts"] if d["id"] != 4} == {1: ["Docker"], 2: ["kubernetes"], 3: ["Terraform"], 5: ["docker"]}


def test_an_answer_that_is_too_long_for_its_box_waits_for_you_to_shorten_it(filling, client, h):
    a, ai, path, look = filling([question(1, "Describe a project you built", most=30, coming=True)], {1: ("I built a job board in FastAPI and React.", BOARD)})
    look()
    assert (sent(path)[1]["answer"], sent(path)[1]["waits"]) == ("", True) and "At most 30 characters." in ai.calls[0]
    assert [d["answer"] for d in client.get(f"/api/applications/{a}/autofill", headers=h).json()["drafts"]] == ["I built a job board in FastAPI and React."]


def test_what_goes_in_unread_is_read_a_second_time_first(filling, client, h):
    """One of 40 answers written by Claude on 29 Dec 2026 began "I enjoy-proof aside": no check on names and numbers finds that."""
    says = {1: ("I enjoy-proof aside, I built a job board.", BOARD), 2: ("I built a job board.", BOARD), 3: ("Yes", "Languages: Python, C++, SQL")}
    asked = [question(1, "Personal statement", coming=True), question(2, "Describe a project you built", coming=True), question(3, "Do you have experience with Python?", "Yes", "No")]
    a, ai, path, look = filling(asked, says, about=FACTS)
    ai.doubts = {1: "The first words are garbled."}
    look()
    assert {n: s["answer"] for n, s in sent(path).items()} == {1: "", 2: "I built a job board.", 3: ""} and len(ai.looks) == 1
    assert "Answer: I built a job board." in ai.looks[0] and "<answer number=3>" not in ai.looks[0] and "collapsed" in ai.looks[0].split("<only_for_interviews>")[1]  # a yes or no, you read yourself
    assert {d["id"]: d["doubt"] for d in client.get(f"/api/applications/{a}/autofill", headers=h).json()["drafts"]} == {1: "The first words are garbled.", 2: "", 3: ""}
    _, ai, path, look = filling([question(1, "Describe a project you built", coming=True)], {1: ("I built a job board.", BOARD)})
    ai.doubts = LLMError("Claude's limit is reached")
    look()
    assert (sent(path)[1]["answer"], sent(path)[1]["waits"]) == ("", True)  # nobody could: so you do


def test_what_a_free_backup_wrote_waits_for_you(filling, client, h, monkeypatch):
    """Claude keeps to the facts. A backup made a "production issue" of an internship, and called what it was about "erratic" (29 Dec 2026)."""
    a, ai, path, look = filling([question(1, "Describe a project you built", coming=True)], {1: ("I built a job board.", BOARD)})
    monkeypatch.setattr(form_answers, "MAIN_PROVIDERS", ("claude_code",))
    look()
    assert (sent(path)[1]["answer"], sent(path)[1]["waits"]) == ("", True)
    assert [(d["answer"], d["backup"]) for d in client.get(f"/api/applications/{a}/autofill", headers=h).json()["drafts"]] == [("I built a job board.", True)]


def test_an_answer_is_shown_only_when_your_resume_or_your_facts_back_it(client, h, filling):
    a, ai, _, look = filling([question(2, "Do you have experience in Java?", "Yes", "No"), question(5, "Which frameworks have you used?", "Django", "FastAPI"), question(6, "Achievements"),
                              question(8, "Do you have experience with Docker?", "Yes", "No"),
                              question(9, "Do you have experience with Kubernetes?", "Yes", "No"), question(10, "Do you have experience with Python?", "Yes", "No")],
                             {2: ("Yes", "Languages: Python, C++, SQL"), 5: ("Flask", BOARD), 6: ("I cut costs by [X%].", BOARD), 8: ("No", BOARD),
                              9: ("No", "Never list these as my skills: Docker, Kubernetes"), 10: ("Yes", "Languages: Python, C++, SQL"), 11: ("Yes", BOARD)}, about=FACTS)
    look()
    assert [(d["id"], d["answer"]) for d in client.get(f"/api/applications/{a}/autofill", headers=h).json()["drafts"]] == [(9, "No"), (10, "Yes")]
    before, kept_back = ai.calls[0].split("<only_for_interviews>")  # it's told what not to tell, apart from the facts
    assert "Options: Yes | No" in before and "collapsed" not in before and "collapsed" in kept_back


def test_whether_you_have_worked_there_is_read_off_your_resume(client, h, filling):
    asked = question(1, "Have you previously worked for Acme?", "Yes, I have", "No, never")
    a, ai, _, look = filling([asked])
    look()
    assert client.get(f"/api/applications/{a}/autofill", headers=h).json()["drafts"] == [{"id": 1, "answer": "No, never", "quote": "", "unbacked": [], "backup": False, "doubt": ""}] and ai.calls == []
    b, _, _, look = filling([asked], about="In 2025 I was a campus ambassador for Acme.")
    look()
    assert client.get(f"/api/applications/{b}/autofill", headers=h).json()["drafts"] == []  # what that counts as is yours to say


def test_without_the_ai_the_form_is_filled_in_as_before(client, h, filling, popen, monkeypatch):
    monkeypatch.setattr("app.routers.apply.use_ai", lambda *a: None)
    a, _, path, _ = filling([question(1, "Why Acme?")])
    assert json.loads(Path(popen[-1][0][3]).read_text())["writes"] is False and client.get(f"/api/applications/{a}/autofill", headers=h).json()["busy"] is False


def test_when_the_ai_cant_answer_it_says_why_and_can_be_asked_again(client, h, filling):
    a, ai, path, look = filling([question(1, "Describe a project you built", coming=True)], LLMError("Claude's limit is reached"))
    look()
    look()
    assert len(ai.calls) == 1  # not every second and a half again
    now = client.get(f"/api/applications/{a}/autofill", headers=h).json()
    assert (now["trouble"], now["tried"], now["busy"], sent(path)[1]["answer"]) == ("Claude's limit is reached", [], False, "")
    now = client.post(f"/api/applications/{a}/autofill/drafts", headers=h).json()
    assert (now["busy"], now["trouble"]) == (True, "")
    ai.says = {1: ("I built a job board.", BOARD)}
    form_answers._writing.clear()  # the app was restarted meanwhile: nobody is at it any more, and the page offers to ask again
    assert client.get(f"/api/applications/{a}/autofill", headers=h).json()["busy"] is False
    path.write_text(json.dumps({**json.loads(path.read_text()), "open": [question(1, "Describe a project you built")]}))  # the window has said that it's yours by now
    look(anew=True)
    assert sent(path)[1]["answer"] == "I built a job board."  # it goes into the form all the same


def test_a_fault_while_the_ai_answers_doesnt_leave_the_page_waiting(client, h, filling):
    a, ai, path, look = filling([question(1, "Describe a project you built", coming=True)], RuntimeError("something nobody thought of"))
    look()
    now = client.get(f"/api/applications/{a}/autofill", headers=h).json()
    assert (now["busy"], "server log" in now["trouble"], sent(path)[1]["answer"]) == (False, True, "")


def test_with_no_text_to_answer_from_it_says_so(filling):
    _, _, path, look = filling([question(1, "Why Acme?", coming=True)], {1: ("x", "y z")}, content="")
    look()
    assert "no text yet" in form_answers.launch.handover.read(path.with_name(path.name.replace("result", "notes")))["trouble"]


def test_nothing_is_written_for_a_window_that_is_closed_or_not_the_newest(filling):
    _, ai, path, look = filling([question(1, "Describe a project you built", coming=True)], {1: ("I built a job board.", BOARD)}, state="ended")
    assert look() == "ended" and ai.calls == []
    _, ai, path, look = filling([question(1, "Describe a project you built", coming=True)], {1: ("I built a job board.", BOARD)})
    assert look(wanted=lambda: False) == "ended" and len(ai.calls) == 1 and sent(path) == {}  # you pressed Fill application again while it wrote


def test_the_thread_ends_with_the_window(filling, db, monkeypatch, client, h):
    monkeypatch.undo()  # the real one
    monkeypatch.setattr(form_answers, "EVERY", 0.01)
    looks = iter(["none", "looking", "filled", "ended", "filled"])
    monkeypatch.setattr(form_answers, "look", lambda *a: next(looks))
    form_answers._while_open(None, 1, 1, None, lambda: True)
    assert next(looks) == "filled"  # it stopped at "ended"


def test_an_answer_goes_on_its_way_only_once_you_approve_it(client, h, filling, popen, db):
    a, _, path, _ = filling([question(1, "Why Acme?", long=True, most=60), question(2, "Do you have experience with Python?", "Yes", "No")])

    def approve(n, answer):
        return client.post(f"/api/applications/{a}/autofill/answers", json={"id": n, "answer": answer}, headers=h)

    for n, answer, why in ((1, "I cut costs by [X%].", "gap in [brackets]"), (1, "x" * 61, "at most 60 characters"), (2, "Perhaps", "own options"), (3, "Yes", "doesn't ask this any more")):
        r = approve(n, answer)
        assert r.status_code == 422 and why in r.json()["detail"], r.text
    assert sent(path) == {} and db.query(AIOutput).count() == 0
    assert approve(1, "  I like your work on compilers. ").status_code == 200
    assert sent(path) == {1: {"question": "Why Acme?", "answer": "I like your work on compilers.", "quote": "", "by_itself": False, "waits": False}}
    client.post(f"/api/applications/{a}/autofill", json={}, headers=h)  # the next time, it's there from the start, and nothing old is waiting
    assert {"question": "Why Acme?", "answer": "I like your work on compilers.", "by_ai": True, "only_there": True} in json.loads(Path(popen[-1][0][3]).read_text())["answers"]
    assert sent(path) == {}


def test_what_the_job_says_about_ai_and_what_the_ai_wrote_go_along(client, h, filling, popen, db):
    a, *_ = filling([])
    before = json.loads(Path(popen[-1][0][3]).read_text())
    assert (before["ai_rule"], before["tailored"]) == ("", False)
    application = db.get(Application, a)
    db.add(tailored := ResumeVersion(user_id=application.user_id, name="base → Acme", content=RESUME, parent_id=application.resume_version_id, application_id=a))
    db.commit()
    client.post(f"/api/resumes/{tailored.id}/pdf", files={"file": ("cv.pdf", b"%PDF-1.4 test", "application/pdf")}, headers=h)
    application.jd_text, application.resume_version_id = "Python.\nPlease write your application yourself, without the use of AI.", tailored.id
    db.commit()
    said = client.post(f"/api/applications/{a}/autofill", json={}, headers=h).json()["message"]
    now = json.loads(Path(popen[-1][0][3]).read_text())
    assert (now["ai_rule"], now["tailored"]) == ("Please write your application yourself, without the use of AI.", True) and "It attaches" not in said


def test_with_the_window_closed_an_answer_is_kept_for_the_next_time(client, h, filling, db):
    a, _, path, _ = filling([question(1, "Why Acme?")], state="ended")
    assert client.post(f"/api/applications/{a}/autofill/answers", json={"id": 1, "answer": "Compilers."}, headers=h).status_code == 200
    assert sent(path) == {} and db.query(AIOutput).one().output["answer"] == "Compilers."


def test_the_page_knows_whether_the_window_is_still_open(client, h, filling):
    a, _, path, _ = filling([])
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


NOTE = "() => document.getElementById('jt-banner').innerText"
LINES = "() => [why, proud, docker].map(el => el.style.outlineColor)"
PROUD = '<label for="proud">Describe a project that you are proud of *</label><textarea id="proud"></textarea>'


def asking(helped, also="", **more):
    return helped({**SITES, "careers.acme.test/apply/2016168": ASKS.replace("ALSO", also)}, ACME, **more)


def answers(folder, result, number, answer, by_itself=False):
    """An answer to one of the open questions, on its way to the window."""
    asked = next(q["question"] for q in result["open"] if q["id"] == number)
    handover.write(folder / f"answer-{number}.json", {"question": asked, "answer": answer, "quote": "Built a compiler", "by_itself": by_itself})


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
        answers(tmp_path, result, numbers[which], answer)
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
    handover.write(tmp_path / "answer-1.json", {"question": "Why do you want to work at Acme?", "answer": "Compilers", "quote": "", "by_itself": False})
    settle_again(helper, ctx)
    assert page.input_value("#why") == "My own words" and page.input_value("#python") == "No" and "any more" in " ".join(result["put_in"].values())
    assert web.sent == [] and list(tmp_path.glob("answer-*")) == []


FROM_THE_AI = {"cover_letter": "Dear Acme", "tailored": True, "answers": [{"question": "Why do you want to work at Acme?", "answer": "The AI's words", "by_ai": True},
                                                                         {"question": "Do you have experience with Python?", "answer": "Yes"}]}
LETTER = '<label for="letter">Cover letter</label><textarea id="letter"></textarea>'
IN_IT = "() => [why.value, letter.value, cv.files.length, python.value, first.value]"


@in_a_browser
@pytest.mark.parametrize(("also", "job_says"), [
    ("<p>Please do not use any AI tools during any part of the interview process.</p>", ""),
    ('<label><input type="checkbox" required> I confirm that my application was not written with the help of AI *</label>', ""),
    ("", "Applications written by AI will not be considered.")])
def test_nothing_that_the_ai_wrote_goes_in_where_they_have_a_rule_on_it(helped, also, job_says):
    _, ctx, _, result = helped({**SITES, "careers.acme.test/apply/2016168": ASKS.replace("ALSO", LETTER + also)}, ACME, **FROM_THE_AI, ai_rule=job_says)
    assert ctx.pages[-1].evaluate(IN_IT) == ["", "", 0, "Yes", "Asha"]  # your own answers do
    note = ctx.pages[-1].evaluate(NOTE)
    assert f"They have a rule about AI: “{result['ai_rule']}”" in note and "is in already" not in note and "If an AI helped with your resume, that counts, too." in note
    assert "AI" in result["ai_rule"] and (result["open"], result["by_ai"]) == ([], []) and {"Why do you want to work at Acme? *", "Resume *"} <= set(result["needs_input"])


@in_a_browser
def test_the_apps_own_note_isnt_taken_for_what_they_say(helped):
    """It lists the questions that are left in one line, where the words of two make a rule that nobody made."""
    also = '<label for="which">Which AI tools do you use at work? *</label><input id="which"><label><input type="checkbox" required> I confirm that this application is not my first here *</label>'
    _, ctx, helper, result = asking(helped, also)
    page = ctx.pages[-1]
    assert "Which AI tools do you use at work? * · I confirm that this application is not" in page.evaluate(NOTE)
    page.evaluate("() => document.querySelector('form').insertAdjacentHTML('beforeend', '<label for=next>Your team size *</label><input id=next>')")  # the next step
    settle_again(helper, ctx)
    assert "Your team size *" in result["needs_input"] and result["ai_rule"] == ""


@in_a_browser
def test_what_the_ai_wrote_is_named_when_the_rule_shows_on_a_later_step(helped, tmp_path):
    _, ctx, helper, result = helped({**SITES, "careers.acme.test/apply/2016168": ASKS.replace("ALSO", LETTER)}, ACME, **FROM_THE_AI)
    page = ctx.pages[-1]
    assert page.evaluate(IN_IT) == ["The AI's words", "Dear Acme", 1, "Yes", "Asha"] and result["ai_rule"] == "" and result["open"]
    approved = result["open"][0]
    page.evaluate("() => document.querySelector('form').insertAdjacentHTML('beforeend', '<label><input type=checkbox required> I confirm that no AI wrote my application *</label>')")
    settle_again(helper, ctx)
    assert (result["ai_rule"], result["open"]) == ("I confirm that no AI wrote my application", [])
    assert sorted(result["by_ai"]) == ["Cover letter", "Resume *", "Why do you want to work at Acme? *"]
    note = page.evaluate(NOTE)  # where you are about to confirm it
    assert "They have a rule about AI" in note and all(x in note.split("is in already", 1)[1] for x in ("Cover letter", "Resume", "Why do you want to work at Acme?"))
    handover.write(tmp_path / f"answer-{approved['id']}.json", {"question": approved["question"], "answer": "No", "quote": "", "by_itself": False})  # nor what you approved a moment before
    settle_again(helper, ctx)
    assert "rule about AI" in result["put_in"][str(approved["id"])] and len(result["by_ai"]) == 3


@in_a_browser
def test_long_answers_come_into_the_form_and_are_marked_as_the_ais(helped, tmp_path):
    web, ctx, helper, result = asking(helped, PROUD, writes=True)
    page = ctx.pages[-1]
    assert {q["question"]: q["coming"] for q in result["open"]} == {"Why do you want to work at Acme?": True, "Do you have experience with Python?": False, "Have you ever worked for Acme?": False,
                                                                    "Do you have hands-on experience with Docker?": False, "Describe a project that you are proud of": True}
    assert "The AI is writing 2 long answer(s)" in page.evaluate(NOTE) and "Why do you want" not in page.evaluate(NOTE) and page.evaluate(LINES) == ["", "", "rgb(245, 158, 11)"]
    why, proud = (q["id"] for q in result["open"] if q["coming"])
    text = "I built a compiler, and I'd like to work on yours. " * 4
    answers(tmp_path, result, why, text, by_itself=True)
    answers(tmp_path, result, proud, "", by_itself=True)  # the AI had nothing to go by
    settle_again(helper, ctx)
    assert page.input_value("#why") == text and page.input_value("#proud") == ""
    assert page.evaluate(LINES) == ["rgb(37, 99, 235)", "rgb(245, 158, 11)", "rgb(245, 158, 11)"]  # blue is the AI's, orange is yours
    assert page.evaluate("() => why.scrollHeight <= why.clientHeight + 1")  # you can read it whole
    assert "Read what the AI wrote before you submit: 1 answer(s)" in page.evaluate(NOTE) and "Describe a project" in page.evaluate(NOTE) and "application's page" not in page.evaluate(NOTE)
    docker = next(q for q in result["open"] if "Docker" in q["question"])
    handover.write(tmp_path / f"answer-{docker['id']}.json", {"question": docker["question"], "answer": "", "quote": "", "by_itself": False, "waits": True})
    settle_again(helper, ctx)
    assert "For 1 of the rest, the AI has an answer on the application's page" in page.evaluate(NOTE) and page.evaluate(LINES)[2] == "rgb(245, 158, 11)"
    assert result["written"] == [{"question": "Why do you want to work at Acme?", "answer": text, "quote": "Built a compiler"}]
    assert "Describe a project that you are proud of *" in result["needs_input"] and web.sent == []


@in_a_browser
def test_in_a_form_that_stands_in_a_frame_it_is_said_and_marked_too(helped, tmp_path):
    """Many careers sites show Greenhouse's form in a frame of their own page."""
    job = "<title>Software Engineer (Freshers) | Acme</title><h1>Software Engineer (Freshers)</h1><iframe src='/form' width='900' height='900'></iframe>"
    _, ctx, helper, result = helped({"careers.acme.test/job/ACME2016168/Software-Engineer": job, "careers.acme.test/form": ASKS.replace("ALSO", PROUD)}, ACME, writes=True)
    page = ctx.pages[-1]
    why = next(q["id"] for q in result["open"] if q["coming"])
    answers(tmp_path, result, why, "I built a compiler, and I'd like to work on yours. " * 4, by_itself=True)
    settle_again(helper, ctx)
    assert "Read what the AI wrote before you submit: 1 answer(s)" in page.evaluate(NOTE)
    assert page.frames[1].evaluate(LINES)[::2] == ["rgb(37, 99, 235)", "rgb(245, 158, 11)"] and page.frames[1].evaluate("() => why.scrollHeight <= why.clientHeight + 1")


@in_a_browser
def test_an_answer_that_the_form_doesnt_take_isnt_lost(helped, tmp_path, monkeypatch):
    _, ctx, helper, result = asking(helped, writes=True)
    monkeypatch.setattr(left_to_you.hands, "carry_out", lambda page, plan: (0, []))
    why = next(q["id"] for q in result["open"] if q["coming"])
    answers(tmp_path, result, why, "I built a compiler.", by_itself=True)
    settle_again(helper, ctx)
    assert "didn't take it" in result["put_in"][str(why)] and not any(q["coming"] for q in result["open"])
    assert "For 1 of the rest, the AI has an answer on the application's page" in ctx.pages[-1].evaluate(NOTE)


@in_a_browser
def test_a_long_answer_in_a_box_of_one_line_is_to_be_read_on_the_page(helped, tmp_path):
    _, ctx, helper, result = asking(helped, '<label for="proud">Achievements you are proud of *</label><input id="proud">', writes=True)
    why, proud = (q["id"] for q in result["open"] if q["coming"])
    answers(tmp_path, result, why, "", by_itself=True)
    answers(tmp_path, result, proud, "I built a compiler. " * 9, by_itself=True)
    settle_again(helper, ctx)
    assert "easier to read on the application's page" in ctx.pages[-1].evaluate(NOTE)


@in_a_browser
def test_a_box_that_you_begin_to_type_in_this_very_moment_is_left_alone(helped):
    _, ctx, _, _ = asking(helped)
    page = ctx.pages[-1]
    why = next(f for f in fields(page) if f.id == "why")
    page.fill("#why", "My own")  # after it was read as empty, and before the answer is typed
    plan = plan_fill([why], {}, [{"question": why.label, "answer": "The AI's"}], None, None)
    assert hands.carry_out(page, plan) == (0, [why.label]) and page.input_value("#why") == "My own"


@in_a_browser
def test_what_you_type_yourself_is_never_written_over(helped, tmp_path, monkeypatch):
    monkeypatch.setattr(left_to_you, "PATIENCE", 2.0)
    _, ctx, helper, result = asking(helped, PROUD, writes=True)
    page = ctx.pages[-1]
    why, proud = (q["id"] for q in result["open"] if q["coming"])
    page.fill("#why", "My own")
    answers(tmp_path, result, why, "The AI's", by_itself=True)
    handover.write(tmp_path / f"answer-{proud}.json", {"question": "Something the last form asked", "answer": "Late", "quote": "", "by_itself": True})
    settle_again(helper, ctx)
    assert page.input_value("#why") == "My own" and page.input_value("#proud") == "" and result["written"] == []
    page.wait_for_timeout(2000)
    settle_again(helper, ctx)  # no answer comes any more: it's yours
    assert not any(q["coming"] for q in result["open"]) and "Describe a project that you are proud of" in page.evaluate(NOTE)
