"""Jobs that fit your search but that you leave out (Settings → What to look for): those asking for more experience than your
level, and internships. They stay stored, are counted under the list, and come back at once when you want them."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import JobPosting, User, utcnow
from app.services import fit

from .conftest import register
from .test_discovery import _prefs

FITS = {"Software Engineer", "Platform Engineer", "Graduate Engineer Trainee"}
INTERNSHIPS = {"Data Science Intern", "Machine Learning Trainee"}


@pytest.fixture
def shown(client, db):
    """What a tab lists, and how many jobs it leaves out, by why."""
    h = register(client)
    _prefs(client, h, locations=["India"], level="fresher", min_score=0)
    uid = db.scalar(select(User.id))
    old = utcnow() - timedelta(days=12)  # no check has confirmed it since
    for title, source, text, more in [
        ("Software Engineer", "greenhouse:acme", "Python. 0-2 years of experience.", {}),
        ("Graduate Engineer Trainee", "greenhouse:acme", "A full-time job.", {}),
        ("Data Science Intern", "greenhouse:acme", "Python.", {}),
        ("Machine Learning Trainee", "serpapi", "Key technical areas for this internship include Python.", {}),
        ("Backend Engineer", "greenhouse:acme", "Go. 5+ years of experience.", {}),
        ("Data Engineer", "alert:linkedin", "Spark. 3-6 years of experience.", {}),
        ("Platform Engineer", "manual", "You imported it. 8+ years of experience.", {}),
        ("ML Engineer", "greenhouse:acme", "You saved it. 4+ years of experience.", {"status": "saved"}),
        ("Cloud Engineer", "greenhouse:acme", "AWS. 7+ years of experience.", {"fetched_at": old}),
    ]:
        db.add(JobPosting(user_id=uid, source=source, dedupe_key=title, title=title, company="Acme", location="Noida, India",
                          description=text, keyword_score=50, **more))
    db.commit()

    def ask(**params):
        page = client.get("/api/jobs", params=params, headers=h).json()
        return {p["title"] for p in page["items"]}, page["hidden"]

    def choose(**changes):
        assert client.put("/api/settings/preferences", json=changes, headers=h).status_code == 200
    ask.h, ask.choose = h, choose
    return ask


def test_jobs_asking_for_too_much_are_left_out_and_counted(client, shown):
    assert shown() == (FITS | INTERNSHIPS, {"level": 2})
    assert client.get("/api/overview/sidebar", headers=shown.h).json()["jobs"] == 5  # the badge counts what the list shows
    assert shown(q="backend") == (set(), {"level": 1}) and shown(origin="alerts") == (set(), {"level": 1})
    assert shown(origin="company")[1] == {"level": 1} and shown(origin="boards")[1] == {}  # each only of where it's asked about
    assert shown(status="unverified") == (set(), {"level": 1})
    assert shown(status="saved") == ({"ML Engineer"}, {})


def test_internships_are_left_out_once_you_say_so(shown):
    shown.choose(hide_internships=True)
    assert shown() == (FITS, {"level": 2, "internship": 2})
    shown.choose(level="intern")  # searching for internships: then they're what you want
    assert shown() == (FITS | INTERNSHIPS, {"level": 2})


def test_showing_them_again_works_at_once(shown):
    shown.choose(hide_over_level=False)
    everything = FITS | INTERNSHIPS | {"Backend Engineer", "Data Engineer"}
    assert shown() == (everything, {}) and shown(status="unverified") == ({"Cloud Engineer"}, {})
    shown.choose(hide_over_level=True, level="any")
    assert shown() == (everything, {})


@pytest.mark.parametrize(("title", "internship"), [
    ("Intern - AI Engineer", True), ("Summer 2027 Intern- Technical Support", True), ("ASIC Engineer - Spring Internship hiring.", True),
    ("Software Engineer Co-op", True), ("Engineering Interns 2027", True),
    ("Internal Audit Analyst", False), ("International Sales Engineer", False), ("Apprentice Backend Engineer (Java)", False),
    ("Graduate Engineer Trainee", False), ("Software Engineer", False), ("Interim Engineering Intern_2027_HW", True), ("Internal Tools Engineer", False),
])
def test_what_counts_as_an_internship(title, internship):
    assert fit.is_internship(title) is internship


@pytest.mark.parametrize("text", [
    "This is an internship role for someone early in their career.",  # the first six from jobs on Kush's list, 29 Dec 2026
    "Acme is inviting applications for ML Trainee (Onsite · Internship) in Delhi, India.",
    "Key technical areas for this internship include Python.",
    "Employment Type : Internship / Trainee\nJob Types : Full time, Fresher, Internship",
    "Employment Type: Full-time\nAs a Python Developer Intern, you will work with our developers.",
    "Required Skills: PyTorch\nExperience: Fresher (Intern)",
    "This role is a paid, 6-month internship.", "The 8-week internship covers testing.", "As an intern you will ship code.",
])
def test_a_job_that_calls_itself_an_internship_in_its_text(text):
    assert fit.is_internship("Software Trainee", text)


@pytest.mark.parametrize("text", [
    "3+ years of non-internship professional software development experience.", "Mentor junior engineers and interns.",
    "Certifications in core subjects, industry internship, innovative projects.", "Prior internship is a plus.",
    "Excluding internship experience.", "Transparency thrives over titles: this is where interns question CXOs.",
    "If you've worked as a software intern, you can apply.", "More than an internship, you'll join the team for six months.",
    "Run the internship and build the new-grad funnels.", "This is not an internship.",
    "Software Engineer (Intern & Full-time), on-site for both intern and full-time roles.",  # it offers both, so it stays
    "Internship and full-time employment opportunities.", "Job Type: Internship / Full-time", "Job Types : Full time, Fresher, Internship",
    "12 months Internship stipend of INR 10,000 per month and then permanent job.", "Pre-placement offer (PPO) for top performers.",
    "Stipend / CTC: Competitive", "", None,
])
def test_a_text_that_only_mentions_internships(text):
    """Most of them do no more: a job isn't to be hidden for the word."""
    assert not fit.is_internship("Software Trainee", text)
