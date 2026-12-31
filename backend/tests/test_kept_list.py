"""New is worked out once, however many ask for it, and kept until something changes (listing.tab_to_show)."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import object_session

from app.models import JobPosting, User, UserSettings, utcnow
from app.services import listing
from app.user_settings import preferences_of

from .conftest import TEST_DB, register
from .test_discovery import _prefs

sqlite_only = pytest.mark.skipif(bool(TEST_DB), reason="Postgres has nothing that tells of a change, so there the list is made each time")


@pytest.fixture
def me(client, db):
    h = register(client)
    _prefs(client, h, locations=["India"], level="fresher", min_score=50)
    uid = db.scalar(select(User.id))
    db.add_all([JobPosting(user_id=uid, source="greenhouse:acme", dedupe_key=f"k{i}", title="Software Engineer", company=f"Acme {i}", location="Noida, India",
                           description="Python", keyword_score=90 - i, fetched_at=utcnow(), posted_at=utcnow() - timedelta(days=i)) for i in range(20)])
    db.commit()
    return h


@pytest.fixture
def made(monkeypatch):
    """How often New was worked out."""
    times, on_tab = [], listing.on_tab
    monkeypatch.setattr(listing, "on_tab", lambda *a: times.append(1) or on_tab(*a))
    return times


def _seen(client, me):
    return [(p["id"], p["score"]) for p in client.get("/api/jobs?limit=500", headers=me).json()["items"]]


def _today(db):
    """As it is now, worked out anew."""
    db.expire_all()
    user = db.scalar(select(User))
    return [(p.id, score) for p, score in listing.on_tab(db, user, preferences_of(db, user)).rows]


@sqlite_only
def test_the_page_the_menu_and_the_board_have_it_made_once(client, me, made):
    asked = ["/api/jobs?min_score=yours", "/api/overview/sidebar", "/api/overview/board", "/api/jobs?min_pay=9&sort=pay"]
    with ThreadPoolExecutor(4) as pool:  # at the same moment, as the website asks
        answers = list(pool.map(lambda address: client.get(address, headers=me).json(), asked))
    assert len(made) == 1 and answers[0]["total"] == answers[1]["jobs"] == answers[2]["matches"] == 20
    client.get("/api/jobs?status=saved", headers=me)
    client.get("/api/jobs?q=acme", headers=me)
    assert len(made) == 3  # another tab and a search are worked out each time: they're small


def _by_another_program(db):
    with sqlite3.connect(db.get_bind().url.database) as c:
        c.execute("update job_postings set keyword_score = 95 where company = 'Acme 7'")
    c.close()


CHANGES = {
    "you dismiss a job": lambda client, me, db, ids: client.patch(f"/api/jobs/{ids[0]}", json={"status": "dismissed"}, headers=me),
    "you save one": lambda client, me, db, ids: client.patch(f"/api/jobs/{ids[1]}", json={"status": "saved"}, headers=me),
    "you say that one is closed": lambda client, me, db, ids: client.put(f"/api/jobs/{ids[2]}/closed", json={"closed": True}, headers=me),
    "you type what one pays": lambda client, me, db, ids: client.put(f"/api/jobs/{ids[3]}/pay", json={"text": "3 LPA"}, headers=me),
    "you change what you look for": lambda client, me, db, ids: _prefs(client, me, locations=["India"], exclude_keywords=["software"]),
    "a check stores one": lambda client, me, db, ids: (db.add(JobPosting(
        user_id=db.scalar(select(User.id)), source="lever:acme", dedupe_key="new", title="Data Engineer", company="Beta", location="Noida, India",
        description="Python", keyword_score=99, fetched_at=utcnow(), posted_at=utcnow())), db.commit()),
    "another program writes": lambda client, me, db, ids: _by_another_program(db),
}


@pytest.mark.parametrize("change", [pytest.param(c, marks=sqlite_only) if c == "another program writes" else c for c in CHANGES])
def test_whatever_changes_it_shows_at_once(client, me, db, change):
    before = _seen(client, me)
    assert before == _seen(client, me) == _today(db) and len(before) == 20
    answer = CHANGES[change](client, me, db, [i for i, _ in before])
    assert getattr(answer, "status_code", 200) == 200
    assert _seen(client, me) == _today(db) != before


@sqlite_only
def test_a_new_hour_makes_it_anew(client, me, made, monkeypatch):
    """A last day to apply passes, and a job gets too old, without anything being written."""
    _seen(client, me)
    now = datetime.now()
    monkeypatch.setattr(listing, "datetime", type("Later", (), {"now": staticmethod(lambda: now)}))
    _seen(client, me)
    for hours in (0, 1, 24):
        now += timedelta(hours=hours)
        _seen(client, me)
    assert len(made) == 3


@sqlite_only
def test_what_is_kept_is_in_nobodys_session(client, me, db, made):
    """Or a request that ends, or goes wrong, would take the others' list with it. And each account has its own."""
    user = db.scalar(select(User))
    first, again = (listing.tab_to_show(db, user, preferences_of(db, user)) for _ in range(2))
    assert first is again and len(made) == 1
    assert all(object_session(p) is None for p, _ in first.rows) and first.rows[0][0].description == "Python"
    db.rollback()
    other = register(client, "friend@example.com")
    assert _seen(client, other) == [] and len(_seen(client, me)) == 20


@sqlite_only
def test_a_write_while_its_being_made_isnt_missed(client, me, db, monkeypatch):
    on_tab = listing.on_tab

    def slow(own, *a):
        tab = on_tab(own, *a)
        if own is not db and not db.info.get("written"):  # read already, and only then something is written
            db.info["written"] = True
            db.scalar(select(JobPosting).order_by(JobPosting.id)).status = "dismissed"
            db.scalar(select(UserSettings)).discovery_ran_at = utcnow()
            db.commit()
        return tab

    monkeypatch.setattr(listing, "on_tab", slow)
    assert (len(_seen(client, me)), len(_seen(client, me))) == (20, 19)
