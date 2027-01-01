"""Migrations: a new database and an earlier one both end up exactly like the models, with their data. On SQLite, and on
Postgres too when TEST_DATABASE_URL names one."""

import json
import os
import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app import backup, migrate
from app.config import get_settings
from app.db import Base, make_engine
from app.models import JobPosting, StatedPay
from app.services.pay import Pay, parse_pay
from app.services.postings import pay_of
from app.services.sources import RawPosting

PG = os.environ.get("TEST_DATABASE_URL", "")
ALL = [r.revision for r in ScriptDirectory.from_config(migrate._config()).walk_revisions()][::-1]  # oldest first


def _wipe(eng) -> None:
    """Start from nothing, whichever way the tables were made (their constraint names can differ)."""
    if eng.dialect.name == "postgresql":
        with eng.begin() as c:
            c.exec_driver_sql("DROP SCHEMA public CASCADE")
            c.exec_driver_sql("CREATE SCHEMA public")


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.skipif(
    not PG.startswith("postgresql"), reason="needs TEST_DATABASE_URL, a Postgres test database"))])
def empty(request, tmp_path, monkeypatch):
    """A database with nothing in it, which the app's settings point at."""
    url = PG if request.param == "postgres" else f"sqlite:///{tmp_path / 'jobtracker.db'}"
    monkeypatch.setattr(get_settings(), "database_url", url)
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path / "data"))
    eng = make_engine(url)
    _wipe(eng)
    yield eng
    _wipe(eng)
    eng.dispose()


def _to(eng, revision: str, step=command.upgrade) -> None:
    migrate._apply(eng, migrate._config(), lambda cfg: step(cfg, revision))


def _run(eng, *statements: str) -> None:
    with eng.begin() as c:
        for s in statements:
            c.execute(text(s))


USER = ("INSERT INTO users (id, email, name, password_hash, token_version, created_at) "
        "VALUES (1, 'a@b.co', 'A', 'x', 0, '2026-11-01')")
APPLICATION = ("INSERT INTO applications (user_id, company, role, role_type, status, created_at, updated_at) "
               "VALUES (1, 'Adobe', 'SDE', 'sde', 'applied', '2026-11-02', '2026-11-02')")


def _jobs(eng, *jobs: dict) -> None:
    """Jobs as an earlier version stored them, with the keys k0, k1 and so on. Each says what's special about it."""
    with eng.begin() as c:
        for i, job in enumerate(jobs):
            row = {"user_id": 1, "source": "lever:acme", "dedupe_key": f"k{i}", "title": "SDE", "company": "Acme", "fetched_at": "2026-12-01",
                   "keyword_score": 0, "ai_reasons": "[]", "ai_gaps": "[]", "status": "new", **job}
            c.execute(text(f"INSERT INTO job_postings ({', '.join(row)}) VALUES (:{', :'.join(row)})"), row)


def _kept_pay(eng, **pays: dict) -> None:
    """What a check kept of the pay of the jobs with these keys."""
    with eng.begin() as c:
        for key, pay in pays.items():
            c.execute(text("INSERT INTO stated_pay (user_id, key, company, title, pay, seen_at) VALUES (1, :k, 'Acme', 'SDE', :p, '2026-12-01')"),
                      {"k": key, "p": json.dumps(pay)})


def _like_the_models(eng) -> bool:
    with eng.connect() as c:
        return compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata) == []


def _copies() -> list:
    return list((get_settings().data_path / "backups").glob("jobtracker-before-upgrade-*.db"))


def test_a_new_database_gets_every_migration_and_matches_the_models(empty):
    assert migrate.run_migrations(empty) == ALL
    assert _like_the_models(empty)
    # the use_alter key between resume_versions and applications (0004 adds it where 0001 couldn't)
    assert any(k["constrained_columns"] == ["application_id"] for k in inspect(empty).get_foreign_keys("resume_versions"))
    assert migrate.run_migrations(empty) == []  # nothing left to do the second time
    assert not _copies()  # nothing to save


def test_an_upgrade_from_the_first_migration_keeps_data_and_copies_first(empty):
    _to(empty, "0001")
    _run(empty, USER, APPLICATION)
    assert migrate.run_migrations(empty) == ALL[1:]
    assert _like_the_models(empty)
    with empty.connect() as c:
        assert c.execute(text("SELECT company, ghost_snooze_until FROM applications")).one() == ("Adobe", None)
    assert len(_copies()) == (1 if empty.dialect.name == "sqlite" else 0)  # Postgres has its own backups


def test_source_names_that_were_cut_get_their_end_back(empty):
    rockwell = "workday:rockwellautomation.wd1/External-Rockwell-Automation-Early-Careers"
    rockwell_job = "https://rockwellautomation.wd1.myworkdayjobs.com/External-Rockwell-Automation-Early-Careers/job/Noida/E_R1"
    bank = "oracle:a-long-name-for-one-bank.fa.us2.oraclecloud.com/CX_1001_CAMPUS"
    bank_job = "https://a-long-name-for-one-bank.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001_CAMPUS/job/7"
    elsewhere = "workday:acme.wd5/" + "x" * 43
    rows = [  # source, its link, the twin's source and link; then what they should become
        (rockwell[:60], rockwell_job, None, None, rockwell, None),
        ("alert:linkedin", "https://www.linkedin.com/jobs/view/1", bank[:60], bank_job, "alert:linkedin", bank),
        (elsewhere, "https://example.com/jobs/1", None, None, elsewhere, None),  # nothing in the link to go by
        ("lever:acme", "https://jobs.lever.co/acme/1", None, None, "lever:acme", None),
    ]
    _to(empty, "0006")
    _run(empty, USER)
    _jobs(empty, *({"source": source, "url": url, "twin_source": twin, "twin_url": twin_url} for source, url, twin, twin_url, *_ in rows))
    names = text("SELECT source, twin_source FROM job_postings ORDER BY id")
    assert migrate.run_migrations(empty) == ALL[ALL.index("0007"):]
    with empty.connect() as c:
        assert [tuple(r) for r in c.execute(names)] == [tuple(r[4:]) for r in rows]
    _to(empty, "0006", command.downgrade)
    with empty.connect() as c:
        assert [tuple(r) for r in c.execute(names)] == [(r[0], r[2]) for r in rows]


def test_jobs_whose_application_was_deleted_go_back_to_new(empty):
    _to(empty, "0007")
    _run(empty, USER, "INSERT INTO applications (id, user_id, company, role, role_type, status, created_at, updated_at) "
                      "VALUES (5, 1, 'Acme', 'SDE', 'sde', 'wishlist', '2026-12-01', '2026-12-01')")
    _jobs(empty, {"status": "added"}, {"status": "added", "application_id": 5}, {"status": "dismissed"})
    assert migrate.run_migrations(empty) == ALL[ALL.index("0008"):]
    with empty.connect() as c:
        assert list(c.execute(text("SELECT status FROM job_postings ORDER BY id")).scalars()) == ["new", "added", "dismissed"]


def test_estimates_from_the_ais_memory_go_and_stated_pay_stays(empty):
    _to(empty, "0008")
    _run(empty, USER)
    stated, guess = (json.dumps({"min": low, "max": high, "currency": "INR", "period": "year", "source": source, "confidence": "high", "note": ""})
                     for low, high, source in ((1800000, 2400000, "posting"), (60000000, 80000000, "ai")))
    _jobs(empty, *({"pay": pay} for pay in (stated, guess, "null", None)))
    assert migrate.run_migrations(empty) == ALL[ALL.index("0009"):]
    assert _like_the_models(empty)
    with Session(empty) as db:
        assert [p.pay and p.pay.source for p in db.scalars(select(JobPosting).order_by(JobPosting.id))] == ["posting", None, None, None]


def test_reviews_made_from_a_long_jobs_opening_are_made_again(empty):
    _to(empty, "0010")
    _run(empty, USER)
    _jobs(empty, *({"ai_score": score, "description": "x" * length, "ai_by": by} for score, length, by in
                   [(60, 4000, None), (60, 4000, "claude_code"), (20, 4000, None), (60, 900, None), (None, 4000, None)]))
    assert migrate.run_migrations(empty) == ALL[ALL.index("0011"):]
    with empty.connect() as c:
        assert list(c.execute(text("SELECT ai_by FROM job_postings ORDER BY id")).scalars()) == ["opening", "opening", None, None, None]
        assert set(c.execute(text("SELECT ai_basis FROM job_postings")).scalars()) == {None}  # 0012: for which resume, nobody kept


def test_pay_ranges_that_had_lost_their_dash_are_whole_again(empty):
    lost, once = "Company: Acme\nSalary: 3.5L7.5L a year\n\nPython", "Salary: 7.5L a year"
    read = {"min": 750000, "max": 750000, "currency": "INR", "period": "year", "source": "posting", "confidence": "high",
            "note": "Stated in the posting: “7.5L a year”"}
    whole = parse_pay(lost).as_dict()
    assert (whole["min"], whole["max"]) == (350000, 750000)
    rows = [(lost, read, whole), (once, read, read), ("Salary: 12L7.5L a year", read, read),  # what was read, and what it should be now
            *((lost, pay, pay) for pay in (read | {"note": "Stated in the ad"}, read | {"source": "you", "note": "You entered “7.5L a year”"}, None))]
    _to(empty, "0015")
    _run(empty, USER)
    _jobs(empty, *({"source": "serpapi", "description": description, "pay": json.dumps(pay)} for description, pay, _ in rows))
    _kept_pay(empty, k0=read, k1=read, k9=read)
    _to(empty, "0016")
    with Session(empty) as db:
        assert list(db.scalars(select(JobPosting.pay).order_by(JobPosting.id))) == [pay and Pay(**pay) for *_, pay in rows]
        assert list(db.scalars(select(StatedPay.pay).order_by(StatedPay.id))) == [Pay(**pay) for pay in (whole, read, read)]  # k9: that job isn't stored


def test_what_only_a_job_site_says_isnt_stated_by_the_posting(empty):
    def pay(note, source="posting", confidence="high"):
        return {"min": 600000, "max": 900000, "currency": "INR", "period": "year", "source": source, "confidence": confidence, "note": note}

    def theirs(site):
        return {"source": "listing", "confidence": "medium", "note": f"Stated on {site}"}

    google, leads = "Stated in the posting: “₹6L–₹9L”", "https://www.jobleads.com/in/job/1"
    rows = [  # where it's from, its company, link, text and pay, and what of its pay is another one afterwards
        ("serpapi", "Qualcomm", leads, "Python", pay(google), theirs("jobleads.com: “₹6L–₹9L”")),
        ("jsearch", "Acme", leads, None, pay("Stated in the ad"), theirs("jobleads.com")),
        ("jobicy", "Acme", "https://jobicy.com/jobs/1", "Python", pay("Stated in the posting (Jobicy)"), theirs("jobicy.com")),
        ("himalayas", "Acme", "https://himalayas.app/companies/acme/jobs/1", "Python", pay("Stated in the posting (Himalayas)"), {}),  # the employer's page there
        ("serpapi", "Acme", leads, "Salary: 7L9L a year", pay(google), {}),  # the text bears it out, in its own words
        ("jsearch", "Beta", leads, "CTC 5 LPA", pay("Stated in the ad"), {"min": 500000, "max": 500000, "note": "Stated in the posting: “5 LPA”"}),
        ("serpapi", "Beta", leads, "Estimated CTC: 6-9 LPA", pay(google), {"confidence": "medium", "note": "Stated in the posting: “6-9 LPA”"}),
        ("serpapi", "Logic Clutch", "https://logicclutch.ai/jobs/1", "Python", pay(google), {}),  # the company's own site
        ("serpapi", "Acme", "https://boards.greenhouse.io/acme/jobs/1", "Python", pay(google), {}),  # and where it takes applications
        ("lever:acme", "Acme", "https://jobs.lever.co/acme/1", "Python", pay("Stated in the posting"), {}),
        ("serpapi", "Acme", leads, "Python", pay("AI estimate: fresher", "ai", "low"), {}),
        ("serpapi", "Acme", leads, "Python", pay("You entered “6-9 LPA”", "you"), {}),
        ("serpapi", "Acme", leads, "Python", pay("Stated in the posting: “estimated ₹6L–₹9L”", confidence="medium"), {}),
        ("serpapi", "Acme", leads, "Python", None, {}),
    ]
    _to(empty, "0016")
    _run(empty, USER)
    _jobs(empty, *({"source": source, "company": company, "url": url, "description": description, "pay": json.dumps(was)}
                   for source, company, url, description, was, _ in rows))
    _kept_pay(empty, k0=rows[0][4])
    assert migrate.run_migrations(empty) == ALL[ALL.index("0017"):]
    with Session(empty) as db:
        got = list(db.scalars(select(JobPosting.pay).order_by(JobPosting.id)))
        assert got == [was and Pay(**(was | changed)) for *_, was, changed in rows] and db.scalar(select(StatedPay.pay)) == got[0]
        for pay_now, (source, company, url, description, was, _) in zip(got, rows, strict=True):  # and that's what a new job gets
            if was and was["source"] == "posting" and was["confidence"] == "high" and "Jobicy" not in was["note"]:
                assert pay_of(RawPosting(source, "SDE", company, url=url, description=description, pay=Pay(**was))) == pay_now



def test_pay_ranges_with_decimals_go_to_their_end(empty):
    said = "Work Location: In person\n\nCompensation: 10,051.00 - 15,567.00 per month"
    cut = {"min": 10051, "max": 10051, "currency": "INR", "period": "month", "source": "posting", "confidence": "high",
           "note": "Stated in the posting: “Compensation: 10,051”"}
    whole = parse_pay(said).as_dict()
    assert (whole["min"], whole["max"]) == (10051, 15567)
    rows = [(said, cut, whole), ("Compensation: 10,051.00 per month", cut, cut), (None, cut, cut),  # what was read, and what it should be now
            *((said, pay, pay) for pay in (cut | {"source": "listing"}, cut | {"source": "you"}, cut | {"min": 9000, "max": 9000}, cut | {"period": "year"},
                                           cut | {"max": 20000}, None))]
    _to(empty, "0017")
    _run(empty, USER)
    _jobs(empty, *({"source": "jsearch", "description": description, "pay": json.dumps(pay)} for description, pay, _ in rows))
    _kept_pay(empty, k0=cut, k1=cut, k9=cut)
    _to(empty, "0018")
    with Session(empty) as db:
        assert list(db.scalars(select(JobPosting.pay).order_by(JobPosting.id))) == [pay and Pay(**pay) for *_, pay in rows]
        assert list(db.scalars(select(StatedPay.pay).order_by(StatedPay.id))) == [Pay(**pay) for pay in (whole, cut, cut)]


def test_pay_read_wrongly_from_a_text_is_read_again(empty):
    def read(figure, top, currency="USD", period="year", low=None, **other):
        return {"min": low or top, "max": top, "currency": currency, "period": period, "source": "posting", "confidence": "high",
                "note": f"Stated in the posting: “{figure}”"} | other

    there, here = "The base salary is $150,000 if located in New York.", "US: $20/hr + equity; India: USD 1,500/month"
    york, lakhs = read("$150,000", 150_000), "Salary: ₹1.8 lakh per month"
    rows = [  # the job's place, its text, the pay that was read, and what it should be now
        ("New York, Bangalore", there, york, None), ("New York", there, york, york), (None, there, york, None),
        ("REMOTE (US or India)", here, read("$20/hr", 20, period="hour"), read("USD 1,500/month", 1_500, period="month")),
        ("Bengaluru", "20 employees a year, each earning a $250,000 equity grant", read("$250,000", 250_000), None),
        ("India", "a pay range of $6-to- $65 per hour", read("$65 per hour", 65, period="hour"), read("$6-to- $65 per hour", 65, period="hour", low=6)),
        ("India", lakhs, read("₹1.8 lakh", 180_000, "INR"), read("₹1.8 lakh per month", 180_000, "INR", "month")),
        ("India", "Group Insurance for employees, their spouses and up to 2 Kids of INR\u00a0400,000 per annum", read("INR 400,000 per annum", 400_000, "INR"), None),
        *(("India", "Compensation: 10,051.00 per month", pay, pay) for pay in (read("Compensation: 10,051", 10_051, "INR", "month"),)),  # the same figure
        # from a salary field, from you, from another site, and an estimate
        ("India", "a pay range of $8 to $65 per hour", None, read("$8 to $65 per hour", 65, period="hour", low=8)),  # was more than six times as much
        *(("New York, Bangalore", there, pay, pay) for pay in (read("$140K", 140_000), york | {"note": "Stated in the posting (salary range)"}, york | {"source": "you"},
                                                               york | {"source": "listing"}, york | {"source": "ai", "confidence": "low"}, None)),
    ]
    _to(empty, "0018")
    _run(empty, USER)
    _jobs(empty, *({"source": "greenhouse:acme", "location": place, "description": said, "pay": json.dumps(was)} for place, said, was, _ in rows))
    _kept_pay(empty, k4=rows[8][2], k6=rows[6][2], k7=rows[7][2], k8=rows[8][2])
    assert migrate.run_migrations(empty) == ALL[ALL.index("0019"):]
    with Session(empty) as db:
        assert list(db.scalars(select(JobPosting.pay).order_by(JobPosting.id))) == [pay and Pay(**pay) for *_, pay in rows]
        assert list(db.scalars(select(StatedPay.key).order_by(StatedPay.key))) == ["k4", "k6", "k8"]  # k4 was kept from another listing
        assert db.scalar(select(StatedPay.pay).where(StatedPay.key == "k6")) == Pay(**rows[6][3])
        for place, said, _, pay in rows[:8]:  # and that's what a new job gets
            assert pay_of(RawPosting("greenhouse:acme", "SDE", "Acme", location=place, description=said)) == (pay and Pay(**pay))


def test_copying_a_table_during_an_upgrade_doesnt_cascade_deletes(tmp_path):
    """SQLite changes a column by copying the table and dropping the old one; with foreign keys on, the drop would
    delete every application of every user. Migrations run with them off."""
    eng = make_engine(f"sqlite:///{tmp_path / 'fk.db'}")
    migrate.run_migrations(eng)
    _run(eng, USER, APPLICATION)

    def recreate_users(cfg):  # what Alembic's batch mode does to change a column of users
        conn = cfg.attributes["connection"]
        ddl = conn.execute(text("SELECT sql FROM sqlite_master WHERE name = 'users'")).scalar()
        conn.execute(text(ddl.replace("CREATE TABLE users", "CREATE TABLE users_copy", 1)))
        conn.execute(text("INSERT INTO users_copy SELECT * FROM users"))
        conn.execute(text("DROP TABLE users"))
        conn.execute(text("ALTER TABLE users_copy RENAME TO users"))

    migrate._apply(eng, migrate._config(), recreate_users)
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM applications")).scalar() == 1
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1  # back on afterwards


def test_file_databases_use_a_write_ahead_log(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'wal.db'}")
    with eng.connect() as c:
        assert c.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1
    mem = make_engine("sqlite://")
    with mem.connect() as c:
        assert c.execute(text("PRAGMA journal_mode")).scalar() == "memory"


def test_backups_of_a_wal_database_are_single_checked_files(tmp_path, monkeypatch):
    path = tmp_path / "jobtracker.db"
    monkeypatch.setattr(get_settings(), "database_url", f"sqlite:///{path}")
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path / "data"))
    eng = make_engine(f"sqlite:///{path}")
    migrate.run_migrations(eng)
    _run(eng, USER)
    made = backup.backup_if_due()
    with sqlite3.connect(made) as c:
        assert c.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert c.execute("SELECT count(*) FROM users").fetchone()[0] == 1
    assert backup.verify(made, path)["rows"]["users"] == 1
