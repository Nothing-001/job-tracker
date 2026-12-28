"""A search on Google words a job's place its own way, and lists the same job under several. Without this, one job stood on the list
three times, and one Kush had dismissed came back as new (26 Dec 2026)."""

from datetime import timedelta

import pytest

from app.models import JobPosting, User, utcnow
from app.services import postings
from app.services.filters import cities_in
from app.services.sources import RawPosting

TITLE = "2027 Campus Hire_Associate Engineer_SW"
LAST_WEEK = utcnow() - timedelta(days=7)


@pytest.fixture
def me(db):
    user = User(email="p@x.io", name="P", password_hash="x")
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def stored(db, me):
    def add(location, source="alert:linkedin", title=TITLE, **kw):
        p = JobPosting(user_id=me.id, source=source, title=title, company="Qualcomm", location=location, fetched_at=LAST_WEEK,
                       dedupe_key=postings.dedupe_key("Qualcomm", title, location, None), url=f"https://x.example/{source}/{location}", **kw)
        db.add(p)
        db.flush()
        return p
    return add


def _found(location, source="serpapi", title=TITLE, company="Qualcomm India Private Limited", **kw):
    return RawPosting(source, title, company, location, url=f"https://board.example/{location}", **kw)


def _add(db, me, *raws):
    return postings.add_postings(db, me, list(raws))


@pytest.mark.parametrize(("place", "cities"), [
    ("Bangalore, Karnataka (+1 other)", {"bengaluru"}), ("New Delhi, Delhi", {"delhi"}), ("Greater Noida; Gurgaon", {"noida", "gurugram"}),
    ("India", set()), ("Karnataka", set()), (None, set()),
])
def test_the_cities_a_place_names(place, cities):
    assert cities_in(place) == cities


@pytest.mark.parametrize(("ours", "theirs"), [
    ("Greater Hyderabad Area", "Hyderabad, Telangana"), ("Pune, India", "Pune, Maharashtra"), ("NOIDA, India", "Noida, Uttar Pradesh"),
    ("India", "Bengaluru, Karnataka"), ("Bengaluru, Karnataka", "Karnataka"), (None, "Pune, Maharashtra"),
])
@pytest.mark.parametrize("status", ["new", "dismissed", "added"])
def test_a_job_you_have_isnt_new_under_another_wording_of_its_place(db, me, stored, ours, theirs, status):
    have = stored(ours, status=status)
    assert _add(db, me, _found(theirs)) == [] and have.also_on == ["serpapi"]
    assert have.seen_at and have.seen_at > LAST_WEEK  # and it's confirmed: somebody lists it


def test_one_search_that_lists_it_three_times_adds_it_once(db, me):
    [new] = _add(db, me, _found("Bengaluru, Karnataka"), _found("Karnataka", source="jsearch"), _found("India"))
    assert (new.location, new.also_on) == ("Bengaluru, Karnataka", None)


def test_it_gets_its_text_from_the_listing_that_has_one(db, me, stored):
    """Jobs from alert emails come without a text, and the sites they're on can't be read."""
    have = stored("Greater Hyderabad Area", description=None)
    ix = postings.PostingIndex.load(db, me)
    assert ix.find(_found("Hyderabad, Telangana")) == have.id and have.id in ix.undescribed


def test_a_job_from_an_alert_is_the_one_its_company_lists(db, me, stored):
    """Checks follow such a job on the company's own site (twin_url). Its opening there was added as a second one."""
    have = stored("Greater Hyderabad Area", description=None, twin_url="https://careers.qualcomm.com/careers/job/1", twin_source="eightfold:qualcomm.com")
    theirs = RawPosting("eightfold:qualcomm.com", TITLE, "Qualcomm", "Hyderabad, India", url="https://careers.qualcomm.com/careers/job/1?domain=qualcomm.com")
    ix = postings.PostingIndex.load(db, me)
    assert ix.find(theirs) == have.id and have.id in ix.undescribed  # so the check gives it the description
    listed = stored("Hyderabad, India", source="eightfold:qualcomm.com")
    listed.url = theirs.url
    db.flush()
    assert postings.PostingIndex.load(db, me).find(theirs) == listed.id


@pytest.mark.parametrize("raw", [
    _found("Chennai, Tamil Nadu"),  # another city
    _found("Hyderabad, Telangana", title="2027 Campus Hire_Engineer_SW"),
    _found("Hyderabad, Telangana", company="Broadcom"),
])
def test_another_job_is_another_job(db, me, stored, raw):
    stored("Greater Hyderabad Area")
    assert len(_add(db, me, raw)) == 1


def test_the_company_s_own_opening_is_stored_and_takes_its_place(db, me, stored):
    """A company's own list says what's another opening, so it isn't dropped. When it can only be this one, it becomes the card."""
    have = stored("Greater Hyderabad Area")
    assert _add(db, me, _found("Hyderabad, Telangana", source="eightfold:qualcomm.com")) == []
    own = db.query(JobPosting).filter_by(source="eightfold:qualcomm.com").one()
    assert (own.status, have.status, have.same_as) == ("new", "copy", own.id)


def test_one_that_was_taken_down_or_expired_can_come_back(db, me, stored):
    closed, expired = stored("Hyderabad, India", closed_at=LAST_WEEK, closed_by="check"), stored("Pune, India", status="expired", title="Firmware Engineer")
    [again, other] = _add(db, me, _found("Hyderabad, Telangana"), _found("Pune, Maharashtra", title="Firmware Engineer"))
    assert again.repost_of == closed.id and other.id != expired.id


def test_the_closest_of_several_is_the_one(db, me, stored):
    anywhere, pune = stored("India", source="workday:qualcomm.wd5/External"), stored("Pune, India", source="workday:qualcomm.wd5/External")
    ix = postings.PostingIndex.load(db, me)
    assert ix.find(_found("Pune, Maharashtra")) == pune.id and ix.find(_found("Delhi")) == anywhere.id
