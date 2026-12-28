"""A search on Google words a job's place its own way, and lists the same job under several. Without this, one job stood on the list
three times, and one Kush had dismissed came back as new (26 Dec 2026). What makes two listings one job is in test_one_card.py."""

from datetime import timedelta

import pytest

from app.models import JobPosting, User, utcnow
from app.services import postings, same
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


def _found(location, source="serpapi", title=TITLE, company="Qualcomm India Private Limited", url=None, **kw):
    return RawPosting(source, title, company, location, url=url or f"https://board.example/{location}", **kw)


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
@pytest.mark.parametrize("status", ["saved", "dismissed", "added"])
def test_a_job_you_have_isnt_new_under_another_wording_of_its_place(db, me, stored, ours, theirs, status):
    have = stored(ours, status=status, dismissed_at=LAST_WEEK if status == "dismissed" else None)
    assert _add(db, me, _found(theirs)) == [] and have.status == status
    assert [p.location for p in same.copies_of(db, [have])[have.id]] == [theirs]
    assert have.seen_at and have.seen_at > LAST_WEEK  # and it's confirmed: somebody lists it


def test_one_search_that_lists_it_three_times_adds_it_once(db, me):
    [new] = _add(db, me, _found("Bengaluru, Karnataka"), _found("Karnataka", source="jsearch"), _found("India"))
    assert len(same.copies_of(db, [new])[new.id]) == 2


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


@pytest.mark.parametrize("place", ["Bengaluru, Karnataka", "Bengaluru, Karnataka (+1 other)"])
def test_a_link_to_another_opening_of_the_name_is_another_job(db, me, place):
    """Cisco has several called Software Engineer in Bengaluru. The search's own link says which one it found."""
    mine = RawPosting("workday:cisco.wd5/Cisco_Careers", "Software Engineer", "Cisco", "Bengaluru, Karnataka",
                      url="https://cisco.wd5.myworkdayjobs.com/Cisco_Careers/job/Bangalore-India/Software-Engineer_2032557")
    google = RawPosting("serpapi", "Software Engineer", "Cisco", place,
                        url="https://careers.cisco.com/global/en/job/CISCISGLOBAL2031250EXTERNALENGLOBAL/Software-Engineer?utm_source=google_jobs_apply")
    assert len(_add(db, me, mine)) == len(_add(db, me, google)) == 1
    assert _add(db, me, google) == []  # found again


def test_a_link_to_the_company_takes_the_place_of_a_blog_s(db, me):
    [blog] = _add(db, me, _found("Pune, Maharashtra"))
    assert _add(db, me, _found("Pune, Maharashtra", url="https://careers.qualcomm.com/careers/job/446719783573")) == []
    [direct] = db.query(JobPosting).filter(JobPosting.id != blog.id)
    assert (direct.status, blog.same_as) == ("new", direct.id)


def test_one_that_was_taken_down_or_expired_can_come_back(db, me, stored):
    closed, expired = stored("Hyderabad, India", closed_at=LAST_WEEK, closed_by="check"), stored("Pune, India", status="expired", title="Firmware Engineer")
    [again, other] = _add(db, me, _found("Hyderabad, Telangana"), _found("Pune, Maharashtra", title="Firmware Engineer"))
    assert again.repost_of == closed.id and other.id != expired.id


@pytest.mark.parametrize("status", ["new", "saved"])
def test_a_job_without_a_text_has_it_from_the_listing_with_one(db, me, stored, status):
    """Jobs from alert emails come without a text, and the sites they're on can't be read."""
    have = stored("Greater Hyderabad Area", status=status)
    text = "Write drivers in C. " + " ".join(f"word{i}" for i in range(200))
    _add(db, me, _found("Hyderabad, Telangana", description=text))
    [card] = db.query(JobPosting).filter(JobPosting.status != "copy")
    assert card.description == text and (card is have) == (status == "saved")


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
