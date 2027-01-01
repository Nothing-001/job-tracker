"""One card for a job, however many sites list it (services/same.py). The pairs are from Kush's list on 28 Dec 2026: 17 of the 255
that looked alike were one job, and every way in which the others weren't has its line here. When in doubt a job shows twice."""

from datetime import timedelta

import pytest

from app.models import JobPosting, User, utcnow
from app.services import discovery, same
from app.services.fetching import SourceResult
from app.services.matching import ai_verdict, display_score, not_for_you
from app.services.pay import Pay, make_pay
from app.services.pay_estimates import RealFigures
from app.services.postings import PostingIndex, add_postings, dedupe_key, fill_in, key_of
from app.services.sources import RawPosting
from app.user_settings import Preferences, preferences_of

from .test_discovery import _prefs

WD = "https://acme.wd5.myworkdayjobs.com/External/job/Pune-India/"


def _words(name: str, n: int = 160) -> str:
    """A long text of its own: no run of four words is in another one."""
    return " ".join(f"{name}{i}" for i in range(n))


ADVERT = _words("advert")
HALF = _words("advert", 80) + " " + _words("half", 80)  # as two openings of one company have it


def job(title, company="Acme", location="Pune, India", source="serpapi", url=None, text=None, **kw) -> JobPosting:
    job.made += 1
    return JobPosting(id=job.made, user_id=1, title=title, company=company, location=location, source=source,
                      url=url or f"https://jobs{job.made}.example/{job.made}", description=text, **kw)


job.made = 0


def _is_same(a: JobPosting, b: JobPosting) -> bool:
    x, y = same.Listing(a), same.Listing(b)
    assert same.same_job(x, y) == same.same_job(y, x)
    return same.same_job(x, y)


@pytest.mark.parametrize(("a", "b"), [
    # the company's own list, and Google's link to the same number on its careers site
    (job("Software Engineer (Database Developer)", "Mastercard", "Pune, India", "workday:mastercard.wd1/CorporateCareers",
         "https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/Pune-India/Software-Engineer--Database-Developer-_R-294983"),
     job("Software Engineer (Database Developer)", "Mastercard", "Pune, Maharashtra",
         url="https://careers.mastercard.com/us/en/job/R-294983/Software-Engineer-Database-Developer?utm_source=google_jobs_apply")),
    # the same text, under the names two sites have for the company, with a slip in the title, and Google's New Delhi for Noida
    (job("AI/ML Engineer-LMTS", "Siemens", "Noida, Uttar Pradesh", text=ADVERT), job("AI/ML Engineer-LMTS", "Siemens AG", "New Delhi, Delhi", text=ADVERT)),
    (job("AI/ML Engineer-LMTS", "Siemens", "Noida, Uttar Pradesh", text=ADVERT),
     job("AL/ML Engineer-LMTS", "Siemens EDA (Siemens Digital Industries Software)", "Noida, Uttar Pradesh", text=ADVERT)),
    (job("Off Campus Drive - Non Engg - Batch 2027", "Bain & Company", "New Delhi, Delhi", text=ADVERT),
     job("Off Campus Drive - Non Engg - Batch 2027", "Bain & Co.", "Gurugram, Haryana", text=ADVERT)),
    # the same words in another order, and a campus drive that each blog writes up in its own words
    (job("2027 Campus Hire_Engineer_SW", "Qualcomm", "Greater Hyderabad Area", "alert:linkedin", text=ADVERT),
     job("2027 Campus Hire - Engineer, Software", "Qualcomm", "Hyderabad, Telangana")),
    (job("2027 Campus Hire_Engineer_SW", "Qualcomm", "Greater Hyderabad Area", "alert:linkedin", text=ADVERT),
     job("Software Engineer (Campus Hire)", "Qualcomm India Private Limited", "Hyderabad, Telangana (+3 others)", text=_words("blog"))),
    (job("Software Engineer (Class of 2027)", "Bank of America", "Mumbai, Maharashtra", text=ADVERT),
     job("Software Engineer (Class of 2027)", "Bank of America", "Hyderabad, Telangana (+5 others)", text=_words("blog"))),
    # one site says New Delhi and another Bengaluru, of a job whose text names four cities
    (job("2027 Campus Hire_Associate Engineer_SW", "Qualcomm", "New Delhi, Delhi",
         text=f"Job Area : Engineering\nJob Location : Hyderabad / Bangalore / Chennai / Noida\n{ADVERT}"),
     job("2027 Campus Hire - Associate Engineer (Software)", "Qualcomm", "Bengaluru, Karnataka", text=_words("blog"))),
    # what an advert adds to a title
    (job("Data Scientist Noida Onsite Work From Office Wfo (India)", "BonusHub", "Noida, Uttar Pradesh", text=ADVERT),
     job("Data Scientist | Noida Onsite_Work From Office (WFO)", "BonusHub", "Noida, Uttar Pradesh", text=ADVERT)),
    (job("AI/Machine Learning Engineer", "SMC Corporation India", "Tamil Nadu", text=ADVERT),
     job("AI/Machine Learning Engineer", "Smc corporation India pvt ltd", "Chennai, Tamil Nadu", text=ADVERT)),
    (job("SDE II", "Acme"), job("Software Development Engineer 2", "Acme Technologies Pvt. Ltd.", "Remote (India)")),
    # the company's name in full, as a part of the title: 2nd and 4th on the list of 28 Dec
    (job("Software Developer, 2027 Leadership Development Program, ION Group, India", "Ion", "Noida; Mumbai; Pune", "lever:ion",
         "https://jobs.lever.co/ion/6f66cbb4-c882-4234-b84e-68baea56e1ea", text=ADVERT),
     job("Software Developer, 2027 Leadership Development Program", "ION Group", "Noida, Uttar Pradesh (+2 others)")),
    (job("Data Engineer at Acme Pvt. Ltd.", text=ADVERT), job("Data Engineer (Acme Group)", text=ADVERT)),
    # one ad that the company has put up twice, word for word
    (job("Software Engineer", url="https://jobs.lever.co/acme/7b352691-118c-47ff-a4d2-14fe1b33617d", text=ADVERT),
     job("Software Engineer", url="https://jobs.lever.co/acme/f881172d-44c8-4629-ad74-0bada9554620", text=ADVERT)),
    # a place that isn't a city the app knows, and a state that the city is in
    (job("Software Engineer", location="Nashik, Maharashtra"), job("Software Engineer", location="Nashik Maharashtra")),
    (job("Software Engineer", location="Tamil Nadu"), job("Software Engineer", location="Chennai, Tamil Nadu")),
], ids=lambda p: p.title[:28])
def test_one_job_on_two_sites(a, b):
    assert _is_same(a, b)


@pytest.mark.parametrize(("a", "b"), [
    # one word makes another job of it, with the same text and all: Qualcomm's adverts share theirs
    (job("2027 Campus Hire_Engineer_SW", "Qualcomm", text=ADVERT), job("2027 Campus Hire_Associate Engineer_SW", "Qualcomm", text=ADVERT)),
    (job("2027 Campus Hire_Engineer_SW", "Qualcomm", text=ADVERT), job("2027 Campus Hire_Engineer_HW", "Qualcomm", text=ADVERT)),
    (job("Engineer I - SQA", "Silicon Labs", text=ADVERT), job("Engineer I - Design Validation", "Silicon Labs", text=ADVERT)),
    (job("Data Scientist (1-5 Years of Experience)", text=ADVERT), job("Data Scientist (1-3 Years of Experience)", text=ADVERT)),
    (job("Software Engineer II", text=ADVERT), job("Software Engineer III", text=ADVERT)),
    (job("Graduate Engineer Trainee 2026", text=ADVERT), job("Graduate Engineer Trainee 2027", text=ADVERT)),
    (job("Software Engineer", text=ADVERT), job("Software Engineer 2027", text=ADVERT)),
    # a department after the company's name, and a manager of a group
    (job("Intern, Acme HR", text=ADVERT), job("Intern, Acme", text=ADVERT)),
    (job("Software Engineer - Siemens Technology", "Siemens", text=ADVERT), job("Software Engineer", "Siemens", text=ADVERT)),
    (job("Acme Group Product Manager", text=ADVERT), job("Product Manager, Acme", text=ADVERT)),
    # another company, whose advert is made from the same mould or whose name begins the same
    (job("Machine Learning Engineer", "GirnarSoft", text=ADVERT), job("Machine Learning Engineer", "Testbook", text=ADVERT)),
    (job("Software Engineer", "Siemens"), job("Software Engineer", "Siemens Energy")),
    (job("Data Scientist", "A Client of Analytics Vidhya"), job("Data Scientist", "A Client of Analytics Vidhya")),
    (job("Data Scientist", ""), job("Data Scientist", "")),
    # another opening of the same name: another number, another posting on the company's site, another text, another place
    (job("Software Engineer", "Cisco", "Bangalore, India", "workday:cisco.wd5/Cisco_Careers",
         "https://cisco.wd5.myworkdayjobs.com/Cisco_Careers/job/Bangalore-India/Software-Engineer_2032557"),
     job("Software Engineer", "Cisco", "Bengaluru, Karnataka (+1 other)",
         url="https://careers.cisco.com/global/en/job/CISCISGLOBAL2031250EXTERNALENGLOBAL/Software-Engineer?utm_source=google_jobs_apply")),
    (job("Software Engineer", url="https://jobs.lever.co/acme/7b352691-118c-47ff-a4d2-14fe1b33617d", text=ADVERT),
     job("Software Engineer", url="https://jobs.lever.co/acme/f881172d-44c8-4629-ad74-0bada9554620", text=f"{ADVERT} 5 to 8 years")),
    (job("Software Engineer - AI", "Barclays", text=ADVERT), job("Software Engineer AI", "Barclays", text=HALF)),
    (job("Python Developer", "Uplers", "India", text=ADVERT), job("Python Developer", "Uplers", "India", text=_words("client"))),
    (job("Software Engineer", location="Pune, India", text=ADVERT), job("Software Engineer", location="Bengaluru, India", text=ADVERT)),
    (job("Software Engineer - Pune", location="India"), job("Software Engineer - Noida", location="India")),
    # Google adds the places of several openings up; the company's list has one for each
    (job("Software Engineer", location="Bengaluru, India", source="workday:acme.wd5/External", url=WD + "Software-Engineer_R100200"),
     job("Software Engineer", location="Noida, Uttar Pradesh (+3 others)")),
    # a place the app doesn't know is a place all the same: only the text could tell
    (job("Software Engineer", location="Sanand, Gujarat"), job("Software Engineer", location="Savli, Gujarat")),
    (job("Careers at Acme"), job("Careers at Acme")),  # a title that says nothing
    # a form can be for several jobs
    (job("Data Analyst", url="https://forms.gle/acmeCampus2027a1"), job("Web Developer", url="https://forms.gle/acmeCampus2027a1")),
], ids=lambda p: p.title[:28])
def test_two_jobs_that_look_alike(a, b):
    assert not _is_same(a, b)


@pytest.mark.parametrize(("url", "number"), [
    ("https://acme.wd5.myworkdayjobs.com/External/job/Pune/Software-Engineer_JR-0000131322", "131322"),
    ("https://acme.wd5.myworkdayjobs.com/External/job/Pune/Validation-Engineer_1219051-2", "1219051"),  # the same opening in a second place
    ("https://acme.wd5.myworkdayjobs.com/External/job/Pune/Field-Engineer_R26-9781", "269781"),
    ("https://careers.cisco.com/global/en/job/CISCISGLOBAL2031250EXTERNALENGLOBAL/Software-Engineer", "2031250"),
    ("https://acme.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_45001/job/352432/apply", "352432"),
    ("https://search.jobs.barclays/job/pune/software-engineer-ai/13015/103767320992", "103767320992"),  # not 13015, which is Barclays
    ("https://jobs.sw.siemens.com/noida-ind/aiml-engineer-lmts/098DF65CFDFB4146A22D1F50DC36EA57/job/", None),  # a code isn't a number
    ("https://jobs.lever.co/acme/7b352691-118c-47ff-a4d2-14fe1b33617d", None),
    ("https://jobs.ashbyhq.com/acme/12345678-1234-4234-a234-123456789012/application", None),
    ("https://apply.workable.com/j/99727C198A", None),
    ("https://boards.greenhouse.io/acme/jobs/4738006006", "4738006006"),
    (None, None),
])
def test_the_number_in_a_posting_s_address(url, number):
    assert same.number_in(url) == number


# ------------------------------------------------------------------ many of them
@pytest.fixture
def me(db):
    user = User(email="p@x.io", name="P", password_hash="x")
    db.add(user)
    db.flush()
    return user


def test_texts_are_compared_by_their_runs_of_four_words():
    """In any case and with any marks between the words. Shorter runs would be shared by texts that have nothing to do with each other."""
    one, same_words, shorter = (same.Listing(job("Engineer", text=t)).text for t in ("You will build and ship code.", "YOU will build, and ship: code!", "build and ship"))
    assert len(one) == 3 and one == same_words and not shorter
    assert not one & same.Listing(job("Engineer", text="We build and ship")).text


@pytest.fixture
def stored(db, me):
    """Store a job; `days` ago, 10 unless it says otherwise."""
    def add(title="Software Engineer", days=10, **kw) -> JobPosting:
        p = job(title, **kw)
        p.id, p.user_id, p.dedupe_key, p.fetched_at = None, me.id, f"{job.made}", utcnow() - timedelta(days=days)
        p.status = kw.get("status", "new")
        db.add(p)
        db.flush()
        return p
    return add


def _put_together(db, me, *found):
    news = same.put_together(db, me, Preferences(locations=["Noida", "India"]), found)
    db.commit()
    return news


def _own(number, **kw):
    return {"source": "workday:acme.wd5/External", "url": f"{WD}Software-Engineer_R{number}", **kw}


def test_the_company_s_own_opening_is_the_card(db, me, stored):
    blog, own, board = stored(), stored(**_own(100200)), stored(source="jsearch")
    assert _put_together(db, me) == []
    assert (own.status, own.same_as) == ("new", None)
    assert [(p.status, p.same_as) for p in (blog, board)] == [("copy", own.id)] * 2
    assert [p.id for p in same.copies_of(db, [own])[own.id]] == [blog.id, board.id]
    db.expire_all()
    _put_together(db, me)
    assert own.status == "new" and blog.same_as == own.id


def test_a_company_with_two_lists_has_the_same_jobs_on_both(db, me, stored):
    """Micron's and NVIDIA's are read from Workday and from Eightfold, each with numbers of its own."""
    second = {"source": "eightfold:acme.com", "url": "https://careers.acme.com/careers/job/893398948059"}
    one, other = stored(**_own(100200, text=ADVERT)), stored(**_own(100300, text=HALF))
    _put_together(db, me)
    assert one.status == other.status == "new"
    also, unclear = stored(text=ADVERT, **second), stored("Data Analyst", **{**second, "url": second["url"] + "1"})
    analyst = stored("Data Analyst", source="workday:acme.wd5/External", url=WD + "Data-Analyst_R100400")
    _put_together(db, me)
    assert (also.same_as, unclear.same_as, analyst.same_as) == (one.id, None, None)  # with the same text, that is


def test_a_listing_that_fits_two_openings_of_the_company_is_on_neither(db, me, stored):
    openings = [stored(**_own(100200)), stored(**_own(100300)), stored(status="saved")]
    blog = stored()
    _put_together(db, me)
    assert [p.status for p in openings] == ["new", "new", "saved"]
    assert blog.same_as == openings[2].id  # but the two that other sites list can be put together
    blog.description = "Apply under job ID 100300."
    _put_together(db, me)
    assert blog.same_as == openings[1].id  # until one says which it is


def test_one_ad_that_a_company_has_put_up_ten_times_is_one_row(db, me, stored):
    """Bosch had ten openings for one Calibration Engineer on 1 Jan 2027, word for word the same. Ads that are nearly the same can ask for 3 years and
    for 5, so they stay apart."""
    ten = [stored(**_own(100200 + i, text=ADVERT)) for i in range(10)]
    others = [stored(**_own(100300 + i, text=text, location=place)) for i, (text, place) in enumerate([
        (f"{ADVERT} 5 to 8 years", "Pune, India"), (ADVERT, "Noida, India"), (None, "Pune, India"), ("Short and the same.", "Pune, India"),
        ("Short and the same.", "Pune, India")])]
    _put_together(db, me)
    assert [p.same_as for p in ten] == [None] + [ten[0].id] * 9 and [p.same_as for p in others] == [None] * 5
    others[2].description = ADVERT  # read by a later check
    _put_together(db, me)
    assert others[2].same_as == ten[0].id


def test_the_row_for_one_ad_goes_on_with_an_opening_that_is_still_listed(db, me, stored):
    first, second, third = (stored(**_own(100200 + i, text=ADVERT)) for i in range(3))
    first.ai_score, first.ai_summary = 81, "Fits"
    _put_together(db, me)
    assert second.same_as == third.same_as == first.id
    first.missed = 1  # its link has left the list
    _put_together(db, me)
    assert (second.status, second.ai_score, second.ai_summary) == ("new", 81, "Fits") and first.same_as == third.same_as == second.id


def test_an_opening_whose_link_has_changed_is_the_same_one(db, me, stored):
    """Workday's links end in the company's number, and sometimes in a "-1". In another place it's a job of its own, which could be in one of your cities."""
    seen = stored(**_own(100200, status="dismissed", dismissed_at=utcnow() - timedelta(days=3), seen_at=utcnow()))
    moved, elsewhere, other = (stored(**{**_own(number, days=0), **kw}) for number, kw in (("100200-1", {}), ("100200-2", {"location": "Noida, India"}), ("100201", {})))
    assert _put_together(db, me, moved, elsewhere, other) == [elsewhere, other] and moved.same_as == seen.id


def test_two_on_one_list_whose_links_say_nothing_are_two_jobs(db, me, stored):
    openings = [stored(source="site:acme", url=f"https://careers.acme.com/openings?page={i}") for i in (1, 2)]
    _put_together(db, me)
    assert [p.status for p in openings] == ["new", "new"]


def test_dismissing_an_ad_keeps_away_every_opening_it_was_put_up_for(db, me, stored):
    first, second = (stored(**_own(100200 + i, text=ADVERT, seen_at=utcnow())) for i in range(2))
    _put_together(db, me)
    first.status, first.dismissed_at = "dismissed", utcnow() - timedelta(days=1)
    later, another = stored(**_own(100204, text=ADVERT, days=0)), stored(**_own(100205, text=HALF, days=0))
    assert _put_together(db, me, later, another) == [another]
    assert second.same_as == later.same_as == first.id and another.status == "new"


def test_with_no_company_list_the_card_is_in_your_cities_and_says_most(db, me, stored):
    title = "Software Engineer (Campus Hire)"
    mumbai = stored(title, location="Mumbai", text=ADVERT, ai_score=90)
    short = stored(title, location="Noida (+3 others)")
    noida = stored(title, location="Noida (+3 others)", text=ADVERT, ai_score=60)
    better = stored(title, location="Noida (+3 others)", text=ADVERT, ai_score=70)
    _put_together(db, me)
    assert better.status == "new" and {p.same_as for p in (mumbai, short, noida)} == {better.id}


@pytest.mark.parametrize("status", ["saved", "added"])
def test_what_you_decided_on_stays_the_card_and_leads_to_the_company(db, me, stored, status):
    pay = _pays(900_000, 900_000, "you", note="You entered “9 LPA”")
    yours, own = stored(status=status), stored(**_own(100200, ai_score=81, ai_summary="Fits", pay=pay))
    _put_together(db, me)
    assert (yours.status, own.status, own.same_as) == (status, "copy", yours.id)
    assert (yours.twin_url, yours.twin_source) == (own.url, own.source)  # so that Open, form filling and checks follow it
    assert (yours.ai_score, yours.ai_summary, yours.pay) == (81, "Fits", pay)
    assert yours.seen_at == own.fetched_at  # found there, it was still up


def test_a_job_a_search_found_at_the_company_is_followed_on_its_list(db, me, stored):
    yours, own = stored(status="saved", url="https://careers.acme.com/job/R100200"), stored(**_own(100200))
    _put_together(db, me)
    assert own.same_as == yours.id and (yours.twin_url, yours.twin_source) == (own.url, own.source)


def test_a_saved_job_has_the_text_of_another_listing_only_while_it_is_one(db, me, stored):
    alert, board = stored(source="alert:linkedin", status="saved"), stored(text=ADVERT)
    for _ in range(2):
        _put_together(db, me)
        assert alert.description == ADVERT
    same.set_apart(db, board)
    assert alert.description is None and board.description == ADVERT


def _pays(low, high, source="posting", confidence="high", note="Stated in the posting: “₹5.5L–₹6.5L”"):
    return make_pay(low, high, "INR", "year", source, confidence, note)


def test_a_card_has_the_pay_that_only_another_listing_states(db, me, stored):
    """Gartner's own posting said "competitive salary", and a job blog 5.5 to 6.5 lakhs. The row went on showing the AI's guess."""
    own = stored(**_own(100200, pay=_pays(550_000, 800_000, "ai", "medium", "AI estimate")))
    silent, blog = stored(), stored(url="https://www.blog.example/1", pay=_pays(350_000, 450_000))
    for _ in range(2):
        _put_together(db, me)
        assert own.pay == _pays(350_000, 450_000, "listing", "medium", "Stated on blog.example: “₹5.5L–₹6.5L”")
    assert not_for_you(own, Preferences(least_pay=6)) is None  # a blog can have guessed it, so it lowers no score
    same.set_apart(db, silent)
    assert own.pay.source == "listing"
    same.set_apart(db, blog)
    assert own.pay is None and blog.pay.source == "posting"


@pytest.mark.parametrize("first", ["you", "posting"])
def test_pay_you_typed_comes_before_what_another_site_states(db, me, stored, first):
    own, pays = stored(**_own(100200)), [_pays(900_000, 900_000, "you", note="You entered “9 LPA”"), _pays(550_000, 650_000)]
    for pay in pays if first == "you" else pays[::-1]:
        stored(pay=pay)
    _put_together(db, me)
    assert own.pay == pays[0]


def test_the_company_s_text_when_it_comes_in_has_the_last_word_on_pay(db, me, stored):
    own, _ = stored(**_own(100200)), stored(pay=_pays(550_000, 650_000))
    _put_together(db, me)
    fill_in(own, RawPosting(own.source, own.title, own.company, description="CTC: 8-10 LPA"))
    _put_together(db, me)
    assert (own.pay.source, own.pay.max) == ("posting", 1_000_000)


def test_an_estimate_in_another_listing_is_no_pay_that_it_states(db, me, stored):
    own, _ = stored(**_own(100200)), stored(pay=_pays(430_000, 750_000, confidence="medium"))
    _put_together(db, me)
    assert own.pay is None


def test_two_you_decided_on_are_both_kept(db, me, stored):
    a, b = stored(status="saved"), stored(status="added")
    copy = stored()
    _put_together(db, me)
    assert (a.status, b.status, copy.same_as) == ("saved", "added", b.id)


def test_a_dismissed_job_stays_away_but_takes_nothing_with_it_that_you_left(db, me, stored):
    beside = stored(days=5)  # there when you dismissed the other one
    dismissed = stored(days=5, status="dismissed", dismissed_at=utcnow() - timedelta(days=3), seen_at=utcnow())
    _put_together(db, me)
    assert beside.status == "new" and beside.same_as is None
    beside.status, beside.dismissed_at = "dismissed", utcnow() - timedelta(days=2)
    later = stored(days=1)
    assert _put_together(db, me, later) == [] and later.same_as in (dismissed.id, beside.id)
    own = stored(**_own(100200, days=1))
    _put_together(db, me)
    assert own.status == "new"  # the company's own opening could be another one: it needs proof
    own.description = later.description = dismissed.description = ADVERT
    _put_together(db, me)
    assert own.same_as == dismissed.id


def test_a_job_dismissed_before_the_app_noted_when_takes_nothing_with_it(db, me, stored):
    stored(status="dismissed")
    fresh = stored(days=0)
    assert _put_together(db, me, fresh) == [fresh]


def test_the_next_opening_of_a_name_is_news(db, me, stored):
    long_ago = utcnow() - timedelta(days=60)
    stored(days=80, status="dismissed", dismissed_at=long_ago, seen_at=long_ago)
    fresh = stored(days=0)
    assert _put_together(db, me, fresh) == [fresh]


def test_a_closed_job_keeps_the_listings_that_outlive_it(db, me, stored):
    closed = stored(**_own(100200, text=ADVERT))
    with_it = stored()
    _put_together(db, me)
    closed.closed_at = utcnow() - timedelta(days=4)
    blog, other = stored(days=1, text=ADVERT), stored(days=1)
    assert _put_together(db, me, blog, other) == [other]  # nothing shows that this one is the closed one
    assert with_it.same_as == blog.same_as == closed.id
    closed.closed_at = utcnow() - timedelta(days=40)
    again = stored(days=1, text=ADVERT)
    _put_together(db, me, again)
    assert again.status == "new" and other.same_as == again.id  # after a month it's open again


def test_what_the_company_goes_on_listing_isn_t_hidden_by_a_closed_job(db, me, stored):
    """One of its two lists dropped the job, or a check erred: the other still has it."""
    closed = stored(source="eightfold:acme.com", url="https://careers.acme.com/careers/job/893398948059", text=ADVERT)
    own, blog = stored(**_own(100200, text=ADVERT)), stored(text=ADVERT)
    _put_together(db, me)
    assert [p.status for p in (closed, own, blog)].count("copy") == 2
    closed.status, closed.same_as, closed.closed_at = "new", None, utcnow() - timedelta(days=2)
    own.seen_at = utcnow() - timedelta(days=3)
    _put_together(db, me)
    assert own.same_as == blog.same_as == closed.id  # it hasn't been seen since
    own.seen_at = utcnow()
    _put_together(db, me)
    assert own.status == "new" and blog.same_as == own.id


def test_you_say_that_a_listing_is_a_job_of_its_own(db, me, stored):
    card = stored(**_own(100200, seen_at=utcnow()))
    other, third = stored(ai_score=88, ai_summary="Fits", days=20), stored()
    _put_together(db, me)
    assert card.ai_score == 88
    same.set_apart(db, other)
    assert (other.status, other.same_as, other.seen_at) == ("new", other.id, card.seen_at)
    assert card.ai_score is None  # that was the other job's review
    _put_together(db, me)
    assert other.status == card.status == "new" and third.same_as == card.id


def test_a_description_that_comes_in_later_takes_two_jobs_apart(db, me, stored):
    saved, other = stored(status="saved", text=ADVERT), stored(url="https://jobs.lever.co/acme/7b352691-118c-47ff-a4d2-14fe1b33617d")
    _put_together(db, me)
    assert other.same_as == saved.id and saved.twin_url == other.url
    other.description = HALF
    _put_together(db, me)
    assert (other.status, other.same_as, saved.twin_url, saved.twin_source) == ("new", None, None, None)


def test_a_card_that_found_the_company_s_posting_itself_keeps_it(db, me, stored):
    """The page of a listing led there (originals.py), so the two are one job, though their titles differ."""
    own = stored(**_own(100200))
    listed = stored("Acme is hiring freshers", status="saved", twin_url=own.url, twin_source=own.source)
    for _ in range(2):
        _put_together(db, me)
        assert (own.same_as, listed.twin_url, listed.twin_source) == (listed.id, own.url, own.source)


def test_only_jobs_you_did_not_have_are_news(db, me, stored):
    old = stored()
    copy, new, its_copy = stored(days=0), stored("Data Analyst", days=0), stored("Data Analyst", days=0)
    assert _put_together(db, me, copy, new, its_copy) == [new]
    own = stored(**_own(100200, days=0))
    assert _put_together(db, me, own) == [] and old.same_as == own.id  # it takes the place of one you had


# ------------------------------------------------------------------ in a check, an alert email and an import
# ------------------------------------------------------------------ one text for many companies
def _with_one_text(stored, *companies, site="https://all-jobs.example/{}", text=ADVERT, says="{0} is hiring for its {0} team.", **kw) -> list[JobPosting]:
    return [stored(company=c, url=site.format(i), text=f"{says.format(c)} {text}", **kw) for i, c in enumerate(companies)]


def test_a_site_with_one_text_for_three_companies_made_it_from_a_template(db, me, stored):
    made = _with_one_text(stored, "PhonePe", "Testbook", "GirnarSoft", ai_score=83, ai_gaps=["No REST API"])
    own = stored(company="Thoughtworks", url="https://all-jobs.example/9", text=_words("own"), ai_score=76)
    _put_together(db, me)
    assert [p.same_text for p in (*made, own)] == [3, 3, 3, None]
    why, prefs = "Made from a template: all-jobs.example has the same text for 3 companies", Preferences()
    assert not_for_you(made[0], prefs) == why and ai_verdict(made[0], prefs) == (35, [why, "No REST API"])
    assert [display_score(p, prefs) for p in (made[0], own)] == [35, 76]


@pytest.mark.parametrize("listings", [
    {"companies": ("PhonePe", "Testbook")},  # one hires through the other, say
    {"companies": ("Siemens", "Siemens Energy", "Siemens EDA")},  # one company, as far as its name tells
    {"says": "Our client is hiring."},  # recruiters with one client's advert, which names none of them
    {"site": "https://jobs{}.example/1"},  # each on a site of its own
    {"text": _words("short", 60)},  # too little to go by
    # a placement cell writes all of its emails alike, and a company's own list is taken at its word
    {"site": "https://app.joinsuperset.com/students/jobprofiles/{}", "source": "alert:email"}, {"source": "lever:acme"},
], ids=["two", "related", "recruiters", "sites", "short", "emails", "own"])
def test_what_is_not_a_template(db, me, stored, listings):
    made = _with_one_text(stored, *listings.pop("companies", ("PhonePe", "Testbook", "GirnarSoft")), **listings)
    _put_together(db, me)
    assert {p.same_text for p in made} == {None}


def test_a_template_stands_for_no_real_job(db, me, stored):
    real = stored(company="PhonePe", ai_score=60, url="https://other-jobs.example/1")
    first, second = _with_one_text(stored, "PhonePe", "Testbook")
    _put_together(db, me)
    assert (real.status, real.same_as) == ("copy", first.id)  # nothing tells yet
    third = stored(company="GirnarSoft", url="https://all-jobs.example/3", text=f"GirnarSoft is hiring. {ADVERT}")
    _put_together(db, me)
    assert (real.status, real.same_as, real.same_text) == ("new", None, None) and first.status == "new"
    assert {p.same_text for p in (first, second, third)} == {3}


def test_which_are_templates_is_worked_out_anew_and_by_the_expired_ones_too(db, me, stored):
    made = _with_one_text(stored, "PhonePe", "Testbook", "GirnarSoft")
    made[2].status = "expired"
    _put_together(db, me)
    assert {p.same_text for p in made} == {3}
    made[1].description = _words("own")
    _put_together(db, me)
    assert {p.same_text for p in made} == {None}


def _raw(source="serpapi", title="Software Engineer (Campus Hire)", location="Noida, Uttar Pradesh", url="https://blog.example/1", text=None):
    return RawPosting(source, title, "Acme", location, url=url, description=text)


GH, OWN = "greenhouse:acme", "https://job-boards.greenhouse.io/acme/jobs/100200"


@pytest.fixture
def account(client, h, db):
    _prefs(client, h, career_sites=[GH], locations=["Noida", "India"], use_adzuna=False)
    return db.query(User).one()


def _check(db, user, monkeypatch, *found):
    by_source = {}
    for raw in found:
        by_source.setdefault(raw.source, []).append(raw)
    monkeypatch.setattr(discovery, "fetch_all", lambda *a: [
        (SourceResult(source, source, None, ok=True, fetched=len(raws)), raws) for source, raws in by_source.items()])
    return discovery.run_discovery(db, user, None)


def _new(client, h, **params):
    return client.get("/api/jobs", params=params, headers=h).json()["items"]


def test_a_check_brings_one_job_that_two_sites_list(client, h, db, account, monkeypatch):
    own, blog = _raw(GH, url=OWN, text=ADVERT), _raw(title="Campus Hire: Software Engineer", location="Noida (+2 others)")
    r = _check(db, account, monkeypatch, own, blog)
    assert r.added == len(r.new_ids) == 1
    assert [(s["kept"], s["dropped"]) for s in r.sources] == [(1, {}), (0, {"same": 1})]
    [card] = _new(client, h)
    [listing] = card["also_listed"]
    assert card["url"] == OWN and (listing["site"], listing["title"]) == ("blog.example", "Campus Hire: Software Engineer")
    for pay, words in ((make_pay(500_000, 700_000, "INR", "year", "ai", "low"), None), (make_pay(500_000, 700_000, "INR", "year"), "₹5–7 LPA")):
        db.get(JobPosting, listing["id"]).pay = pay
        db.commit()
        assert (_new(client, h)[0]["also_listed"][0]["pay"] or {}).get("words") == words  # what that site states, not what the AI made of it
    db.get(JobPosting, listing["id"]).pay = Pay(500_000, 600_000, "INR", "year", "listing", "medium", "Stated on blog.example")  # in its salary field
    db.commit()
    _check(db, account, monkeypatch, own, blog)
    [card] = _new(client, h)
    assert (card["pay"]["words"], card["pay"]["note"], card["also_listed"][0]["pay"]["words"]) == ("₹5–6 LPA", "Stated on blog.example", "₹5–6 LPA")
    assert [f.amount for f in RealFigures(db, account).all] == ["5 to 6 LPA"]  # one job, one figure
    assert [p["id"] for p in _new(client, h, q="campus hire: software")] == [card["id"]]  # found by what the other site says

    # The company's site can't be read any more, and the blog goes on listing it: that confirms the job, and nothing is new.
    db.query(JobPosting).update({"seen_at": utcnow() - timedelta(days=9)})
    db.commit()
    db.expire_all()
    assert _check(db, account, monkeypatch, blog).added == 0
    assert _new(client, h)[0]["unverified_days"] == 0 and db.query(JobPosting).count() == 2


@pytest.mark.parametrize("when", ["in the same check", "later"])
def test_openings_of_a_company_with_one_name_are_jobs_of_their_own(client, h, db, account, monkeypatch, when):
    """Texas Instruments had six Test Engineers in Bengaluru on 1 Jan 2027, each with another text, and only the first was stored. On 15 lists 57 ads of the
    last 45 days were missing that way. What other sites and the company's second list have under that name is still one of them."""
    monkeypatch.setattr(discovery.closing, "track", lambda *a, **k: {})
    one, two = _raw(GH, url=OWN, text=ADVERT), _raw(GH, url=OWN + "1", text=HALF)
    elsewhere = _raw(), _raw("alert:linkedin", url="https://www.linkedin.com/jobs/view/1"), _raw("eightfold:acme.com", url="https://careers.acme.com/careers/job/893398948059")
    if when == "later":
        assert _check(db, account, monkeypatch, one, two).added == 2
    assert _check(db, account, monkeypatch, one, two, *elsewhere).added == (0 if when == "later" else 2)
    assert {p["url"] for p in _new(client, h)} == {one.url, two.url} and db.query(JobPosting).count() == 2
    assert {x for p in db.query(JobPosting) for x in p.also_on or []} == {"alert:linkedin", "eightfold:acme.com", "serpapi"}
    assert _check(db, account, monkeypatch, one, two, _raw(GH, url=OWN + "2", text=_words("third"))).added == 1


def test_what_a_blog_says_of_one_of_several_openings_is_given_to_none(client, h, db, account, monkeypatch):
    """Which one it means isn't known. Where they're one job, it's that one's."""
    monkeypatch.setattr(discovery.closing, "track", lambda *a, **k: {})
    one, two, blog = _raw(GH, url=OWN), _raw(GH, url=OWN + "1"), _raw(text=f"Salary: 5-7 LPA. {ADVERT}")
    _check(db, account, monkeypatch, one, two)
    _check(db, account, monkeypatch, blog)
    assert [(p.pay, p.description, p.also_on) for p in db.query(JobPosting)] == [(None, None, ["serpapi"])] * 2  # both are confirmed
    for p in db.query(JobPosting):
        p.description = HALF
    db.commit()
    for _ in range(2):  # they're one ad, put up twice: one row after the first check, and the second can tell whose the pay is
        _check(db, account, monkeypatch, blog)
    assert [p.pay and p.pay.max for p in db.query(JobPosting).order_by(JobPosting.id)] == [700_000, None]


@pytest.mark.parametrize("again", [("greenhouse:acme", "https://job-boards.greenhouse.io/acme/jobs/100201"),
                                   ("eightfold:acme.com", "https://careers.acme.com/careers/job/893398948059")], ids=["on the same list", "on its other list"])
def test_a_closed_opening_hides_what_blogs_go_on_listing_of_it_and_not_what_its_company_does(client, h, db, account, monkeypatch, again):
    monkeypatch.setattr(discovery.closing, "track", lambda *a, **k: {})
    one = _raw(GH, url=OWN)
    _check(db, account, monkeypatch, one)
    db.query(JobPosting).one().closed_at, db.query(JobPosting).one().closed_by = utcnow(), "check"
    db.commit()
    assert _check(db, account, monkeypatch, _raw()).added == 0 and db.query(JobPosting).count() == 1
    assert _check(db, account, monkeypatch, _raw(again[0], url=again[1])).added == 1
    assert [p["url"] for p in _new(client, h)] == [again[1]]


def test_an_opening_stored_under_its_name_alone_is_known_by_its_link(client, h, db, account, monkeypatch):
    """As all of them were until 1 Jan 2027."""
    monkeypatch.setattr(discovery.closing, "track", lambda *a, **k: {})
    one, two = _raw(GH, url=OWN, text=ADVERT), _raw(GH, url=OWN + "1", text=HALF)
    _check(db, account, monkeypatch, one)
    db.query(JobPosting).one().dedupe_key = dedupe_key(one.company, one.title, one.location, None)
    db.commit()
    assert _check(db, account, monkeypatch, one, _raw()).added == 0
    assert _check(db, account, monkeypatch, one, two).added == 1 and len(_new(client, h)) == 2


def test_the_key_of_a_long_link_keeps_its_end():
    """Where the number is. Motorola's link for one job has 297 letters."""
    links = [f"{WD}{'-'.join(['Software-Engineer'] * 16)}_R10020{i}" for i in range(2)]
    a, b = (key_of(_raw("workday:acme.wd5/External", url=u)) for u in links)
    assert a != b and max(len(a), len(b)) <= 400


def test_importing_the_text_of_a_job_gives_the_one_on_the_company_s_list(client, h, db, account, monkeypatch):
    monkeypatch.setattr(discovery.closing, "track", lambda *a, **k: {})
    _check(db, account, monkeypatch, _raw(GH, "Software Engineer", None, OWN, ADVERT))
    r = client.post("/api/jobs/import", json={"text": "Software Engineer\n" + "Build and ship Python services. " * 8, "company": "Acme"}, headers=h).json()
    assert r["url"] == OWN and db.query(JobPosting).count() == 1


@pytest.mark.parametrize("when", ["in the same check", "before"])
def test_a_job_that_one_of_the_company_s_two_lists_dropped_stays(client, h, db, account, monkeypatch, when):
    one, two = _raw(GH, url=OWN, text=ADVERT), _raw("lever:acme", location="Noida", url="https://jobs.lever.co/acme/7b352691-118c-47ff-a4d2-14fe1b33617d", text=ADVERT)
    assert _check(db, account, monkeypatch, one, two).added == 1
    card = db.query(JobPosting).filter_by(url=OWN).one()

    def close(*_a, at=utcnow(), **_k):
        card.closed_at, card.closed_by = at, "check"
        return {}

    if when == "before":
        close(at=utcnow() - timedelta(days=1))
        db.query(JobPosting).filter_by(status="copy").update({"seen_at": utcnow() - timedelta(days=2)})
        db.commit()
    monkeypatch.setattr(discovery.closing, "track", close if when == "in the same check" else lambda *a, **k: {})
    db.expire_all()
    _check(db, account, monkeypatch, two)
    assert [p["url"] for p in _new(client, h)] == [two.url]


def test_the_company_s_own_pay_and_yours_take_the_place_of_what_another_site_states(client, h, db, account, monkeypatch):
    own, blog = _raw(GH, url=OWN), _raw(title="Campus Hire: Software Engineer", text="Salary: 5-7 LPA")

    def after_a_check():
        db.expire_all()
        _check(db, account, monkeypatch, own, blog)
        return _new(client, h)[0]

    def typed(text):
        return client.put(f"/api/jobs/{card['id']}/pay", json={"text": text}, headers=h).json()["pay"]

    card = after_a_check()
    assert (card["pay"]["source"], card["pay"]["note"]) == ("listing", "Stated on blog.example: “5-7 LPA”")
    assert [f.amount for f in RealFigures(db, account).all] == ["5 to 7 LPA"]  # one job, one figure
    assert typed("9 LPA")["source"] == after_a_check()["pay"]["source"] == "you"
    assert typed("") is None and after_a_check()["pay"]["source"] == "listing"
    own.pay = make_pay(800_000, 1_000_000, "INR", "year", note="Stated in the posting")
    assert [after_a_check()["pay"]["words"] for _ in range(2)] == ["₹8–10 LPA"] * 2  # and it stays


def test_a_listing_can_be_set_apart(client, h, db, account, monkeypatch):
    _check(db, account, monkeypatch, _raw(GH, url=OWN), _raw(title="Campus Hire: Software Engineer"))
    [card] = _new(client, h)
    r = client.post(f"/api/jobs/{card['also_listed'][0]['id']}/apart", headers=h).json()
    assert r["status"] == "new" and r["also_listed"] == []
    assert len(_new(client, h)) == 2
    db.expire_all()
    _check(db, account, monkeypatch, _raw(GH, url=OWN))
    assert len(_new(client, h)) == 2


def test_what_you_press_on_an_older_page_counts_for_the_job(client, h, db, account, monkeypatch):
    """The page was opened before the check that put the two together."""
    _check(db, account, monkeypatch, _raw(GH, url=OWN), _raw(title="Campus Hire: Software Engineer"))
    [card] = _new(client, h)
    older = f"/api/jobs/{card['also_listed'][0]['id']}"
    assert client.get(older, headers=h).json()["id"] == card["id"]
    assert client.patch(older, json={"status": "dismissed"}, headers=h).json()["id"] == card["id"]
    assert _new(client, h) == [] and len(_new(client, h, status="dismissed")) == 1
    client.patch(older, json={"status": "new"}, headers=h)
    app = client.post(older + "/add", headers=h).json()
    assert app["job_url"] == OWN and len(_new(client, h, status="added")) == 1


def test_other_listings_are_on_no_tab_and_never_rated(client, h, db, account, monkeypatch):
    _check(db, account, monkeypatch, _raw(GH, url=OWN), _raw(title="Campus Hire: Software Engineer"))
    [card] = _new(client, h)
    client.put(f"/api/jobs/{card['id']}/closed", json={"closed": True}, headers=h)
    assert [len(_new(client, h, status=s)) for s in ("closed", "all", "new", "copy")] == [1, 1, 0, 0]
    client.post(f"/api/jobs/{card['id']}/label", json={"label": 2}, headers=h)
    assert client.get("/api/ranking/next", headers=h).json() is None


def test_a_job_that_expires_goes_with_its_listings_and_comes_back_when_it_is_found(client, h, db, account, monkeypatch):
    own, blog = _raw(GH, url=OWN), _raw(title="Campus Hire: Software Engineer")
    _check(db, account, monkeypatch, own, blog)
    db.query(JobPosting).update({"seen_at": utcnow() - timedelta(days=31)})
    db.commit()
    db.expire_all()
    _check(db, account, monkeypatch)
    assert {p.status for p in db.query(JobPosting)} == {"expired"} and _new(client, h) == []
    assert _check(db, account, monkeypatch, own).added == 0
    [card] = _new(client, h)  # its site lists it again
    assert card["url"] == OWN


def test_an_alert_email_about_a_job_you_have_brings_nothing_new(db, account):
    prefs = preferences_of(db, account)
    [have] = add_postings(db, account, [_raw(GH, url=OWN, text=ADVERT)], prefs)
    alert = _raw("alert:linkedin", "Campus Hire_SW Engineer", "Greater Noida Area", "https://www.linkedin.com/jobs/view/1")
    assert add_postings(db, account, [alert], prefs) == []
    [copy] = same.copies_of(db, [have])[have.id]
    assert copy.source == "alert:linkedin"
    assert PostingIndex.load(db, account).find(alert) == have.id  # found again, it's the job that is found


def test_importing_the_link_of_another_listing_gives_the_job_s_card(client, h, db, account, monkeypatch):
    _check(db, account, monkeypatch, _raw(GH, url=OWN), _raw(title="Campus Hire: Software Engineer"))
    [card] = _new(client, h)
    monkeypatch.setattr("app.services.postings.safe_fetch", lambda url: (url, "Software Engineer at Acme. " * 30))
    r = client.post("/api/jobs/import", json={"url": "https://blog.example/1", "company": "Acme"}, headers=h).json()
    assert r["id"] == card["id"] and len(r["also_listed"]) == 1
