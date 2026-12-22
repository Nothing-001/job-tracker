"""Pay that other postings state is shown to the AI, so an estimate rests on data and not on memory alone."""

from app.models import JobPosting, User
from app.services.matching import estimate_pay, job_for_ai
from app.services.pay_reference import PayReference

from .conftest import FakeLLM, register

L = 100_000


def _job(db, user, title, company, location, pay=None, description=""):
    jp = JobPosting(user_id=user.id, source="manual", dedupe_key=f"{company}|{title}|{location}", title=title,
                    company=company, location=location, description=description, pay=pay)
    db.add(jp)
    db.commit()
    return jp


def _stated(lo, hi, currency="INR", period="year"):
    return {"min": lo, "max": hi, "currency": currency, "period": period, "source": "posting", "confidence": "high",
            "note": ""}


def _user(client, db):
    register(client)
    return db.query(User).one()


def test_the_same_companys_stated_pay_comes_first(client, db):
    user = _user(client, db)
    _job(db, user, "Software Engineer I", "Acme India", "Pune, India", _stated(18 * L, 24 * L))
    _job(db, user, "Backend Engineer", "Other Co", "Pune, India", _stated(30 * L, 40 * L))
    target = _job(db, user, "Software Engineer II", "Acme", "Noida, India")
    lines = PayReference(db, user.id).lines(target)
    assert lines[0] == "Software Engineer I (Pune, India): INR 1,800,000 to INR 2,400,000 per year"
    assert len(lines) == 1  # "Backend Engineer" is not alike enough to "Software Engineer II"


def test_similar_titles_elsewhere_count_but_only_in_the_same_country(client, db):
    user = _user(client, db)
    _job(db, user, "Machine Learning Engineer", "Beta", "Gurugram, India", _stated(20 * L, 30 * L))
    _job(db, user, "Machine Learning Engineer", "Gamma", "Austin, TX", _stated(150_000, 190_000, "USD"))
    target = _job(db, user, "Machine Learning Engineer", "Delta", "Noida, India")
    lines = PayReference(db, user.id).lines(target)
    assert len(lines) == 1 and "Gurugram" in lines[0] and "USD" not in lines[0]


def test_estimates_and_guesses_are_never_references(client, db):
    user = _user(client, db)
    for source in ("ai", "adzuna"):
        pay = _stated(10 * L, 12 * L) | {"source": source}
        _job(db, user, f"Software Engineer {source}", "Acme", "Pune, India", pay)
    target = _job(db, user, "Software Engineer", "Acme", "Noida, India")
    assert PayReference(db, user.id).lines(target) == []


def test_a_job_does_not_cite_itself_or_a_job_that_states_its_own_pay(client, db):
    user = _user(client, db)
    own = _job(db, user, "Software Engineer", "Acme", "Pune, India", _stated(18 * L, 24 * L))
    ref = PayReference(db, user.id)
    assert ref.lines(own) == []
    assert "reference" not in job_for_ai(own, ref)  # it states its own pay: nothing to calibrate
    guess = _job(db, user, "Software Engineer II", "Acme", "Pune, India", _stated(1, 2) | {"source": "ai"})
    assert job_for_ai(guess, PayReference(db, user.id))["reference"]  # an old AI guess is re-estimated with the data


def test_the_pay_prompt_carries_the_figures_and_the_experience_asked(client, db):
    user = _user(client, db)
    _job(db, user, "Software Engineer I", "Acme", "Pune, India", _stated(18 * L, 24 * L))
    target = _job(db, user, "Software Engineer III", "Acme", "Noida, India",
                  description="You have 5+ years of experience building services.")
    seen = []

    class Capture(FakeLLM):
        def complete_json(self, system, prompt, schema, **kw):
            seen.append(prompt)
            return {"pay_min": 3000000, "pay_max": 4500000, "pay_currency": "INR", "pay_period": "year",
                    "pay_confidence": "medium", "pay_basis": "Acme's own stated pay"}

    assert estimate_pay(db, user, Capture(), target) is True
    prompt = seen[0]
    assert "Pay stated in other postings" in prompt and "INR 1,800,000 to INR 2,400,000 per year" in prompt
    assert "Stated experience: 5+ years" in prompt and "Price the experience the posting asks for" in prompt
    assert target.pay["source"] == "ai" and target.pay["confidence"] == "medium"
