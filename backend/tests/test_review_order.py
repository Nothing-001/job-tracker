"""Which jobs the AI reads whole first. It looks at every new title, a hundred in one request, and the reviews then take turns
between the titles it liked best and the best keyword matches: each finds good jobs the other misses."""

import pytest
from sqlalchemy import select

from app.llm import LLM, LLMLimitError
from app.models import JobPosting, User, utcnow
from app.security import create_access_token
from app.services import matching
from app.services.matching import ai_rerank, look_at_titles, review_candidates
from app.user_settings import preferences_of

from .conftest import JobsAI, register
from .test_discovery import _prefs


@pytest.fixture
def me(client, db):
    h = register(client)
    _prefs(client, h, career_sites=[], use_adzuna=False, locations=["Noida"], level="fresher")
    client.post("/api/resumes", json={"name": "base", "content": "Python SQL backend"}, headers=h)
    return db.scalar(select(User))


@pytest.fixture
def job(db, me):
    def add(title, **kw):
        p = JobPosting(user_id=me.id, dedupe_key=title, title=title, company="Acme", fetched_at=utcnow(),
                       **{"source": "greenhouse:acme", "location": "Noida, India", "description": "Python.", "keyword_score": 30.0, **kw})
        db.add(p)
        db.commit()
        return p
    return add


def _look(db, me, ai):
    look_at_titles(db, me, ai, preferences_of(db, me), lambda *step: None)


def test_every_new_title_is_looked_at_once_newest_first(db, me, job, monkeypatch):
    monkeypatch.setattr(matching, "TITLES_BATCH", 2)
    monkeypatch.setattr(matching, "TITLES_PER_CHECK", 4)
    jobs = [job(f"Engineer, Team {t}") for t in "ABCD"]
    unread = job("Firmware Engineer", source="workday:acme.wd3/External", description=None)  # its site says more; the title comes first
    for kw in ({"ai_score": 60}, {"title_score": 20}, {"status": "saved"}, {"closed_at": utcnow()}, {"location": "Berlin, Germany"},
               {"description": "7+ years of experience."}):
        job(f"Engineer, {next(iter(kw))}", **kw)
    ai = JobsAI()
    _look(db, me, ai)
    assert ai.about("titles") == [[unread.id, jobs[3].id], [jobs[2].id, jobs[1].id]]  # four a check, two a request
    _look(db, me, ai)
    _look(db, me, ai)
    assert ai.about("titles")[2:] == [[jobs[0].id]]  # and none twice
    assert {p.title_score for p in (*jobs, unread)} == {50}
    line = f"{jobs[0].id} | Engineer, Team A | Acme | Noida, India | ?"
    assert line in ai.calls[-1] and "Python SQL backend" in ai.calls[-1] and "Python." not in ai.calls[-1]  # no descriptions


def test_a_job_for_other_graduation_years_stays_below_your_minimum(client, db, me, job):
    """Claude gave one for the 2026 batch 83: a good match in all but the year. The year in Your details decides."""
    scored = job("Trainee", description="Python. B.E. graduates from the 2026 batch.", ai_score=83, ai_gaps=["Check that 2027 is fine"], ai_by="groq")
    said = job("Developer", description="For 2025 and 2026 graduates only.", ai_score=60, ai_gaps=["Only for 2026 graduates"])
    new, mine = job("Software Intern", description="Year of Graduation 2028"), job("Engineer (Batch 2027)", ai_score=80)

    def row(p):
        jobs = client.get("/api/jobs?status=new", headers=h).json()["items"]
        return next((j["score"], j["graduates"], j["not_for_you"], j["ai_gaps"]) for j in jobs if j["id"] == p.id)

    h = {"Authorization": f"Bearer {create_access_token(me)}"}
    assert row(scored) == (83, "2026 graduates", None, ["Check that 2027 is fine"])  # until the app knows your year
    client.put("/api/settings/profile", json={"graduation_year": "2027"}, headers=h)
    why = "For 2026 graduates; you graduate in 2027"
    assert row(scored) == (35, "2026 graduates", why, [why, "Check that 2027 is fine"])
    assert row(said)[0] == 35 and row(said)[3] == ["Only for 2026 graduates"]  # said once
    assert row(mine)[:3] == (80, "2027 graduates", None)
    ai, prefs = JobsAI(), preferences_of(db, me)
    _look(db, me, ai)
    assert ai_rerank(db, me, ai, prefs, 12) == 0 and not ai.asked and new.ai_score is None  # no AI is spent on one


def test_a_job_that_asks_for_no_experience_says_so(db, me, job):
    p, ai = job("Engineer", description="Python. 0-1 years of experience."), JobsAI()
    _look(db, me, ai)
    assert f"{p.id} | Engineer | Acme | Noida, India | 0\n" in ai.calls[0]


def test_reviews_take_turns_between_the_best_titles_and_the_best_keywords(db, me, job):
    by_words = [job(f"Engineer, Words {t}", keyword_score=90.0 - n, title_score=10) for n, t in enumerate("ABC")]
    by_title = [job(f"Engineer, Title {t}", keyword_score=10.0 - n, title_score=90 - n) for n, t in enumerate("ABC")]
    both = job("Engineer, Both", keyword_score=99.0, title_score=99)
    unseen = job("Engineer, Unseen", keyword_score=89.5)
    order = review_candidates(db, me, preferences_of(db, me), 20)
    assert order == [both, by_title[0], by_words[0], by_title[1], unseen, by_title[2], *by_words[1:]]
    assert review_candidates(db, me, preferences_of(db, me), 3) == order[:3]


def test_without_a_look_at_the_titles_the_best_keywords_go_first(db, me, job):
    jobs = [job(f"Engineer, Team {t}", keyword_score=float(n)) for n, t in enumerate("ABCD")]
    assert review_candidates(db, me, preferences_of(db, me), 20) == jobs[::-1]


class Backup(JobsAI):
    name, label = "groq", "Groq"


def test_without_claude_a_backup_does_it_all(db, me, job, monkeypatch):
    monkeypatch.setattr(matching, "TITLES_BATCH_SMALL", 3)
    jobs, ai = [job(f"Engineer, Team {t}") for t in "ABCDE"], Backup()
    _look(db, me, ai)
    assert ai_rerank(db, me, ai, preferences_of(db, me), 12) == 5
    assert [len(ids) for ids in ai.about("titles")] == [3, 2] and [len(ids) for ids in ai.about("review")] == [2, 2, 1]
    assert {(p.title_score, p.ai_score, p.ai_by) for p in jobs} == {(50, 70, "groq")}


def test_claude_looks_again_at_what_a_backup_scored(db, me, job):
    old = job("Engineer, Old", ai_score=80, ai_summary="From before the app kept who scored it")
    weak, strong = job("Engineer, Weak", ai_score=20, ai_by="groq"), job("Engineer, Strong", ai_score=85, ai_by="groq")
    new = job("Engineer, New", title_score=60, keyword_score=90.0)
    prefs = preferences_of(db, me)
    assert ai_rerank(db, me, Backup(), prefs, 12) == 1  # Claude is away: the new one, and nobody's twice
    assert (new.ai_by, strong.ai_score, weak.ai_score) == ("groq", 85, 20)
    new.ai_score, new.ai_by = None, None
    db.commit()

    newer = job("Engineer, Newer")
    assert review_candidates(db, me, prefs, 12, again=True) == [new, strong, newer, weak]  # in turn with jobs nobody has scored
    claude = JobsAI()
    assert ai_rerank(db, me, claude, prefs, 12) == 4 and claude.about("review") == [[new.id, strong.id, newer.id, weak.id]]
    assert {(p.ai_score, p.ai_by) for p in (strong, new, weak)} == {(70, "anthropic_api")} and old.ai_score == 80
    assert ai_rerank(db, me, claude, prefs, 12) == 0  # once


def test_a_backup_that_takes_over_midway_leaves_earlier_scores_alone(db, me, job):
    class Away(JobsAI):
        def complete_json(self, system, prompt, schema, **kw):
            raise LLMLimitError("weekly limit", 9e9)

    scored, new = job("Engineer, Scored", ai_score=85, ai_by="groq"), job("Engineer, New")
    assert ai_rerank(db, me, LLM([Away(), Backup()]), preferences_of(db, me), 12) == 1
    assert (scored.ai_score, new.ai_score, new.ai_by) == (85, 70, "groq")


def test_a_limit_leaves_the_rest_for_the_next_check(db, me, job, monkeypatch):
    monkeypatch.setattr(matching, "TITLES_BATCH", 1)

    class Tired(JobsAI):
        name, label = "claude_code", "Claude Code"

        def complete_json(self, system, prompt, schema, **kw):
            if self.asked:
                raise LLMLimitError("weekly limit", 9e9)
            return super().complete_json(system, prompt, schema, **kw)

    first, second = job("Engineer, Team A"), job("Engineer, Team B")
    chain = LLM([Tired(), Backup()])
    _look(db, me, chain.without_backups())
    assert (first.title_score, second.title_score) == (None, 50)
    assert ai_rerank(db, me, chain, preferences_of(db, me), 12) == 2  # the backup still reviews
