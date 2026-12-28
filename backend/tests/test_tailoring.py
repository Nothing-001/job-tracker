"""Tailoring a resume to a job, from what you give the AI to the PDF you send: your facts go along with the resume, what the
AI adds of its own is pointed out, and every version with text has a PDF that says what the text says."""

import os
import re

import pytest

from app.llm import LLM, get_llm
from app.main import app
from app.models import ResumeVersion
from app.services import files
from app.services.claims import only_true, unbacked
from app.services.typeset import html_of, typeset

from .conftest import FakeLLM, JobsAI, register

RESUME = """ASHA RAO
B.E., Electronics, Delhi, 2027 | CGPA: 9.1
Email: asha@example.com | GitHub: https://github.com/asha-rao

SKILLS
Languages: C++, Java, Python
Statistics (coursework): PCA

WORK EXPERIENCE
Embedded Software Intern, Texas Instruments (May 2026 - Jul 2026)
- Built a tuning tool with **8 validated motors** & a <GUI>
- Cut tuning time from hours to minutes (4x)
Volunteering
- Taught Python
School: Class X (2021)

## Certifications
Machine Learning Specialization - DeepLearning.AI
"""


@pytest.fixture
def me(client, fake_llm):
    h = register(client)
    base = client.post("/api/resumes", json={"name": "Base", "content": RESUME}, headers=h).json()
    job = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "jd_text": "Python, Kubernetes"}, headers=h).json()
    return h, base, job


# ------------------------------------------------------------------ what the AI knows about you
def test_the_ai_reads_your_facts_with_your_resume(client, me, fake_llm):
    h, base, job = me
    asks = [(f"/api/resumes/{base['id']}/review", {}), (f"/api/applications/{job['id']}/tailor", {"resume_id": base["id"]}),
            (f"/api/applications/{job['id']}/cover-letter", {}), (f"/api/applications/{job['id']}/answer", {"question": "Why us?"}),
            (f"/api/applications/{job['id']}/prep", {})]
    for address, body in asks:
        assert client.post(address, json=body, headers=h).status_code == 200
        assert "<more_about_the_candidate>" not in fake_llm.calls[-1]  # nothing to add yet
    client.put("/api/settings/profile", json={"first_name": "Asha", "about": "Built CiteRAG, a RAG system."}, headers=h)
    for address, body in asks:
        assert client.post(address, json=body, headers=h).status_code == 200
        assert "<more_about_the_candidate>\nBuilt CiteRAG, a RAG system.\n</more_about_the_candidate>" in fake_llm.calls[-1], address


def test_what_the_ai_adds_of_its_own_is_pointed_out(client, me, fake_llm, monkeypatch):
    h, base, job = me
    client.put("/api/settings/profile", json={"about": "I use Docker."}, headers=h)
    written = RESUME.replace("Languages: C++, Java, Python", "Languages: C++, Java, Python\nTools: Docker, Kubernetes") + "\n- Cut costs by 40%"
    monkeypatch.setattr(FakeLLM, "complete_json", lambda self, system, prompt, schema, **kw: {"tailored_resume": written})
    out = client.post(f"/api/applications/{job['id']}/tailor", json={"resume_id": base["id"]}, headers=h).json()["output"]["output"]
    assert out["unbacked"] == ["40", "Kubernetes"]


class Writer(JobsAI):
    """Writes a resume with a claim that suits the job, and finds it again when asked to check the text."""

    name, label = "groq", "Groq"
    claim = ", with risk-focused summaries for business partners"

    def complete_json(self, system, prompt, schema, **kw):
        if "jobs" in schema["properties"]:
            return super().complete_json(system, prompt, schema, **kw)
        self.calls.append(prompt)
        if "unsupported" in schema["properties"]:
            text = prompt.split("<text>\n")[1].split("\n</text>")[0].replace(self.claim, "")
            return {"unsupported": [self.claim.strip(", ")], "text": text}
        text = "I'd like to join your team. At Texas Instruments I tuned 8 motors in Python and measured each of them" + self.claim
        return {"tailored_resume": RESUME + self.claim, "body": text, "answer": text, "pitch": text, "subject": "Hello", "match_score_before": 40, "match_score_after": 99, "matched_keywords": ["Python", "risk"], "missing_keywords": ["Spark"]}

    def review(self, job):
        return {"score": 60 + 5 * len(self.about("review")), "summary": "", "reasons": [], "gaps": []}


@pytest.mark.parametrize(("name", "calls"), [("groq", 2), ("claude_code", 1)])
def test_what_a_backup_writes_is_read_again_against_your_facts(client, me, name, calls):
    """No new name or number gives such a claim away. Claude doesn't make them, so its texts aren't checked."""
    h, base, job = me
    ai = Writer()
    ai.name = name
    app.dependency_overrides[get_llm] = lambda: ai
    asks = [("tailor", {"resume_id": base["id"]}, "tailored_resume"), ("cover-letter", {}, "body"), ("answer", {"question": "Why us?"}, "answer"), ("prep", {}, "pitch")]
    for address, body, text in asks:
        ai.calls.clear(), ai.asked.clear()
        got = client.post(f"/api/applications/{job['id']}/{address}", json=body, headers=h).json()
        out = got["output"]["output"] if address == "tailor" else got["output"]
        assert len(ai.calls) - len(ai.about("review")) == calls, address
        assert (Writer.claim in out[text]) == (name == "claude_code") and out["cut"] == ([Writer.claim.strip(", ")] if name == "groq" else [])
    out = client.get(f"/api/applications/{job['id']}/ai-outputs", headers=h).json()[-1]["output"]
    notes = out["matched_keywords"], out["missing_keywords"], out["match_score_before"], out["match_score_after"]
    # Without the claim it doesn't show "risk" either, and the scores come from the model that judges jobs.
    assert notes == ((["Python"], ["Spark", "risk"], 65, 70) if name == "groq" else (["Python", "risk"], ["Spark"], 40, 99))
    kept = next(r for r in client.get("/api/resumes", headers=h).json() if r["parent_id"])["content"]
    assert (Writer.claim in kept) == (name == "claude_code")  # the resume version that's kept is the checked one


@pytest.mark.parametrize("answer", [
    {"unsupported": [Writer.claim], "text": RESUME + Writer.claim},  # named, and left where it was
    {"unsupported": ['"With  risk‑focused summaries for business partners."'], "text": RESUME + Writer.claim},
    {"unsupported": ["everything"], "text": "ASHA"}, {"nonsense": 1}])
def test_a_check_that_goes_wrong_is_left_to_the_next_provider(answer):
    class Broken(Writer):
        def complete_json(self, system, prompt, schema, **kw):
            return answer

    written = RESUME + Writer.claim
    text, cut = only_true(LLM([Broken(), Writer()]), "groq", written, RESUME)
    assert (text.strip(), cut) == (RESUME.strip(), [Writer.claim.strip(", ")])
    assert only_true(Broken(), "groq", written, RESUME) == (written, None)  # nobody could check it, and you're told


def test_a_word_that_is_untrue_in_one_place_may_stand_in_another():
    class Checker(Writer):
        def complete_json(self, system, prompt, schema, **kw):
            return {"unsupported": ["Python"], "text": RESUME}

    assert "Python" in RESUME and only_true(Checker(), "groq", RESUME + "\n- Taught Python", RESUME) == (RESUME, ["Python"])


@pytest.mark.parametrize(("text", "new"), [
    ("Built a tuning tool for 8 motors with Python.", []),
    ("Languages: Java, C++\nTools: Go, Docker", ["Go", "Docker"]),  # "Go" isn't in "GUI" or "goal"
    ("- Reduced effort by 1,200 hours. Used Spark daily.", ["1200", "Spark"]),
    ("WORK EXPERIENCE\nIntern at Google (May 2026 - Jul 2026)", ["Google"]),
    ("Delhi | Open to relocate | Available now", []),
    ("Python on a TI board, with MLS and AWS", ["AWS"]),  # Texas Instruments, Machine Learning Specialization
    ("Volunteer, Jan 2027 to Sept 2027, building GUIs", []),  # a month is no claim, and neither is a plural
    ("Validated on 8 motors at Texas Instruments, in PyTorch", ["PyTorch"]),
])
def test_numbers_and_names_that_are_new(text, new):
    assert unbacked(text, RESUME) == new


# ------------------------------------------------------------------ the page
def test_a_plain_resume_becomes_a_page():
    page = html_of(RESUME)
    assert "<h1>Asha Rao</h1>" in page and '<p class="reach">B.E., Electronics, Delhi, 2027 | CGPA: 9.1</p>' in page
    assert '<a href="mailto:asha@example.com">asha@example.com</a>' in page
    assert '<a href="https://github.com/asha-rao">github.com/asha-rao</a>' in page
    assert re.findall(r"<h2>(.+?)</h2>", page) == ["SKILLS", "WORK EXPERIENCE", "CERTIFICATIONS"]
    assert "<p><b>Languages:</b> C++, Java, Python</p><p><b>Statistics (coursework):</b> PCA</p>" in page
    assert "<h3><span>Embedded Software Intern, Texas Instruments</span><time>May 2026 – Jul 2026</time></h3>" in page
    assert "<li>Built a tuning tool with <b>8 validated motors</b> &amp; a &lt;GUI&gt;</li>" in page  # nothing in it is run
    assert "minutes (4x)</li></ul><h3>Volunteering</h3><ul>" in page
    assert "<p><b>School:</b> Class X (2021)</p>" in page
    assert page.count("<ul>") == page.count("</ul>") == 2


def test_lines_broken_to_fit_a_width_are_put_together_again():
    page = html_of("""ASHA RAO

EXPERIENCE
Intern, Acme (May 2026 - Jul 2026)
- Built a tuning tool, part
of the main product, for 8 motors and
Python users
- Tested it
Teaching Assistant
- Helped 40 students
Courses: Operating Systems, Networks,
Machine Learning
""")
    assert "<li>Built a tuning tool, part of the main product, for 8 motors and Python users</li><li>Tested it</li>" in page
    assert "<h3>Teaching Assistant</h3>" in page and "<p><b>Courses:</b> Operating Systems, Networks, Machine Learning</p>" in page


def test_a_resume_without_headings_has_a_pdf_too():
    assert '<p class="reach">Python, C++</p>' in html_of("Asha Rao\nPython, C++") and "<h1>Asha Rao</h1>" in html_of("Asha Rao")


BROWSER = os.environ.get("JT_TEST_BROWSER")


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_the_pdf_is_one_page_when_it_can_be(monkeypatch):
    monkeypatch.setenv("JT_BROWSER_EXECUTABLE", BROWSER or "")

    def pages(text):
        return len(re.findall(rb"/Type\s*/Page[^s]", typeset(text)))

    job = "\nIntern, Acme (May 2026 - Jul 2026)\n" + "- Built and measured something useful for the people who asked for it, twice.\n" * 5
    assert pages(RESUME) == 1 and pages(RESUME + job * 6) == 1  # a full page is set smaller
    assert pages(RESUME + job * 20) > 1


# ------------------------------------------------------------------ the PDF of a version
def test_every_version_with_text_has_a_pdf_that_says_what_it_says(client, me, monkeypatch):
    h, base, _ = me
    monkeypatch.setattr(files, "typeset", lambda text: b"%PDF-" + text.encode())
    address = f"/api/resumes/{base['id']}/pdf"
    got = client.get(address, headers=h)
    assert got.content == b"%PDF-" + RESUME.encode() and "Asha%20Rao%20Resume.pdf" in got.headers["content-disposition"]
    client.put(f"/api/resumes/{base['id']}", json={"name": "Base", "content": "ASHA RAO\nNew"}, headers=h)
    assert client.get(address, headers=h).content == b"%PDF-ASHA RAO\nNew"  # never the text before the change

    client.post(address, files={"file": ("cv.pdf", b"%PDF-mine", "application/pdf")}, headers=h)
    assert client.get(address, headers=h).content == b"%PDF-mine"  # the one you attached comes first
    assert client.delete(address, headers=h).json()["pdf_path"] is None
    assert client.get(address, headers=h).content == b"%PDF-ASHA RAO\nNew"

    tex = client.post("/api/resumes", json={"name": "Tex", "content": "\\documentclass{article}"}, headers=h).json()
    empty = client.post("/api/resumes", json={"name": "Empty"}, headers=h).json()
    assert [client.get(f"/api/resumes/{r['id']}/pdf", headers=h).status_code for r in (tex, empty)] == [404, 404]


@pytest.mark.parametrize(("content", "name", "parent", "file"), [
    ("ASHA RAO\nDelhi", "Base", None, "Asha Rao Resume.pdf"),
    ("# Asha Rao\nDelhi", "Base → Acme / Labs", 1, "Asha Rao Resume - Acme Labs.pdf"),
    ("\\documentclass{article}", "Tex", None, "Resume.pdf"),
    (None, "Empty", None, "Resume.pdf"),
])
def test_the_pdf_is_named_for_whoever_gets_it(content, name, parent, file):
    assert ResumeVersion(content=content, name=name, parent_id=parent).pdf_name == file
