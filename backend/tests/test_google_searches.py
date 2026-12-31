"""What the two Google searches (SerpApi and JSearch) ask for, and how many a check makes: your roles in your cities, said for
your level, in turn with jobs for people who graduate when you do; and no more than the month's free searches allow."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from app.services import catalog
from app.services import sources as S
from app.services.campus import CampusPay
from app.services.fetching import google_searches, out_of_reach, search_terms
from app.services.sources import plans
from app.user_settings import Preferences

from .test_discovery import _mock


def _prefs(year=None, **kw):
    prefs = Preferences(**{"roles": ["software engineer", "data scientist"], "locations": ["Noida", "Delhi", "India"], "level": "fresher", **kw})
    prefs._graduates_in = year
    return prefs


def _in(year, month=6, day=1):
    """A clock that stands still."""
    class Then(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(year, month, day, 12, tzinfo=tz)
    return Then


@pytest.fixture(autouse=True)
def fresh_budget(monkeypatch, settings, tmp_path):
    settings(data_dir=str(tmp_path), serpapi_api_key="k", jsearch_api_key="k")
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])


def test_every_role_is_searched_in_every_city_and_then_in_india():
    assert google_searches(_prefs()) == [f"fresher {role} in {place}" for place in ("Noida", "Delhi", "India")
                                         for role in ("software engineer", "data scientist")]
    assert google_searches(_prefs(locations=["Noida"])) == ["fresher software engineer in Noida", "fresher data scientist in Noida"]
    assert google_searches(_prefs(roles=[], locations=[])) == ["fresher software engineer in India"]
    six = [f"role {n}" for n in range(6)]
    assert len(google_searches(_prefs(roles=six, locations=["Noida"]))) == 6  # not the first few only


@pytest.mark.parametrize(("level", "said"), [("intern", "software engineer intern"), ("junior", "junior software engineer"), ("any", "software engineer")])
def test_a_search_says_your_level(level, said):
    assert google_searches(_prefs(level=level, roles=["software engineer"], locations=["Noida"])) == [f"{said} in Noida"]


def test_every_second_search_is_for_people_who_graduate_when_you_do(monkeypatch):
    year = datetime.now(UTC).year + 1
    asked = google_searches(_prefs(year))
    assert asked[::2] == google_searches(_prefs())
    assert asked[1::2][:2] == [f"{year} batch fresher engineer in India", f"{year} graduate software engineer in India"]
    assert all(str(year) in q for q in asked[1::2]) and len(set(asked[1::2])) == 6  # different wordings, in turn
    # graduated long ago, or not looking for a first job: the year is no use
    assert google_searches(_prefs(year - 3)) == google_searches(_prefs())
    assert "20" not in " ".join(google_searches(_prefs(year, level="any")))


def test_the_two_services_dont_ask_the_same_thing_in_one_check(monkeypatch):
    asked = []

    def answer(request):
        asked.append(request.url.params.get("q") or request.url.params["query"])
        return httpx.Response(200, json={"jobs_results": [], "data": {"jobs": []}})

    _mock(monkeypatch, answer)
    terms = search_terms(_prefs(datetime.now(UTC).year + 1))
    monkeypatch.setattr(plans, "datetime", _in(2026, 6, 1))
    S.fetch_serpapi(terms)
    ours = len(asked)
    S.fetch_jsearch(terms)
    assert (ours, len(asked)) == (4, 7) and len(set(asked)) == 7
    assert asked[:4] == terms.google[:4] and asked[4] == terms.google[-1] and asked[6] == terms.google[-2]
    assert f" at {terms.sweep[0]} in India" in asked[5]  # every second JSearch search is one company's


def test_who_is_looked_for_on_google_the_best_payers_at_your_campus_first(monkeypatch):
    """No job board of PhonePe, Myntra and 27 others can be found: they counted as read, and nobody looked for them (1 Jan 2027)."""
    prefs = _prefs(least_pay=12)
    pays = lambda middle: CampusPay("x", "2023", 9, middle, middle, middle)  # noqa: E731
    paid = {"goldman sachs": pays(20), "phonepe": pays(30.5), "zomato": pays(31.5), "delhivery": pays(8), "microsoft": pays(45)}
    last = [{"token": f"auto:{name}", "skipped": "no_feed"} for name in ("phonepe", "zomato", "delhivery", "razorpay")]
    last += [{"token": "workday:itron.wd5/Itron", "skipped": "robots"}, {"token": "workday:kla.wd1/UR", "skipped": "robots"},
             {"token": "workday:kla.wd1/Search", "skipped": None}, {"token": "jibe:careers.amd.com", "skipped": None, "ok": False}]
    asked = out_of_reach(prefs, last, paid)
    assert asked[:3] == ["Zomato", "PhonePe", "Goldman Sachs"]  # as Google knows it, without what's in brackets
    assert "Delhivery" in asked[3:] and "Apple" in asked[3:]  # paid too little, or not known
    assert "Itron" in asked  # its site asks tools to stay away
    assert not {"Microsoft", "Swiggy", "KLA", "AMD"} & set(asked)  # read; not looked up yet; read in part; only didn't answer
    assert "Razorpay" not in asked  # another list has its board
    assert not {c.name for c in catalog.CATALOG if c.group == "yc"} & set(asked)
    assert "PhonePe" not in out_of_reach(prefs, last[1:], paid)  # its board was found, or you don't track it
    months = []
    for month in (1, 2):
        monkeypatch.setattr("app.services.fetching.utcnow", lambda m=month: datetime(2027, m, 1))
        months.append(out_of_reach(prefs, last, paid))
    assert months[0][:3] == months[1][:3] and months[0][3] != months[1][3] and set(months[0]) == set(months[1])


def test_a_company_gets_another_role_each_month(monkeypatch):
    """A month hasn't enough searches to go through the companies twice, so each has the same place in it, month after month."""
    asked = []
    _mock(monkeypatch, lambda r: asked.append(r.url.params["query"]) or httpx.Response(200, json={"data": {"jobs": []}}))
    monkeypatch.setattr(plans.Plan, "searches", lambda self: iter((2,)))
    terms = S.SearchTerms(queries=["software engineer", "data scientist"], places=[], india=True, remote_ok=False, google=["x"], sweep=["Uber"])
    for month in (1, 2):
        monkeypatch.setattr(S.boards, "utcnow", lambda m=month: datetime(2027, m, 1))
        S.fetch_jsearch(terms)
    assert sorted(asked) == ["data scientist at Uber in India", "software engineer at Uber in India"]


@pytest.mark.parametrize(("day", "used", "today", "a_check"), [
    (1, 0, 0, 4),  # 240 over 31 days: 8 a day, half of them a check
    (1, 4, 4, 4),
    (1, 8, 8, 0),  # "Check now" a third time: today's are used
    (20, 180, 0, 3),  # 60 over 12 days: 5 a day
    (20, 183, 3, 2),
    (26, 16, 0, 6),  # plenty left at the end: more, within reason
    (31, 238, 0, 1),
    (31, 240, 0, 0),
])
def test_the_months_searches_are_shared_over_its_days(monkeypatch, tmp_path, day, used, today, a_check):
    monkeypatch.setattr(plans, "datetime", _in(2026, 12, day))
    (tmp_path / "serpapi-usage.json").write_text(json.dumps({"month": "2026-12", "used": used, "day": f"2026-12-{day:02}", "auto_today": today}))
    assert list(S.plans.SERPAPI.searches()) == list(range(used + 1, used + a_check + 1))


def test_twice_a_day_all_month_uses_them_all_and_no_more(monkeypatch):
    for plan in (S.plans.SERPAPI, S.plans.JSEARCH):
        made = []
        for day in range(1, 32):
            monkeypatch.setattr(plans, "datetime", _in(2026, 12, day))
            made.append(len([*plan.searches(), *plan.searches()]))
        assert sum(made) == plan.for_checks and max(made) - min(made) <= 2  # and evenly


def test_what_a_check_found_before_a_search_failed_is_kept(monkeypatch):
    monkeypatch.setattr(plans, "datetime", _in(2026, 6, 1))
    job = {"title": "ML Engineer", "company_name": "Fractal", "location": "Noida, India", "share_link": "https://x.example/1"}
    answers = [httpx.Response(200, json={"jobs_results": [job]}), httpx.Response(200, json={"jobs_results": [job]}), httpx.Response(429)]
    calls = _mock(monkeypatch, lambda request: answers[len(calls) - 1])
    with pytest.raises(S.PartialResults, match="plan limit") as e:
        S.fetch_serpapi(search_terms(_prefs()))
    assert [raw.title for raw in e.value.raws] == ["ML Engineer"] and len(calls) == 3  # once, and no more asking today


@pytest.mark.parametrize(("slow", "asked", "kept", "note"), [
    ({2}, 4, ["Job 1", "Job 3", "Job 4"], "One search wasn't answered."),
    ({1, 3}, 3, ["Job 2"], "Two searches weren't answered"),
])
def test_a_search_without_an_answer_doesnt_cost_the_others(monkeypatch, slow, asked, kept, note):
    """On 26 Dec 2026 the second of six took over 25 seconds, and the four after it were never made."""
    monkeypatch.setattr(plans, "datetime", _in(2026, 6, 1))

    def answer(request):
        if len(calls) in slow:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"jobs_results": [
            {"title": f"Job {len(calls)}", "company_name": "Fractal", "location": "Noida, India", "share_link": "https://x.example/1"}]})

    calls = _mock(monkeypatch, answer)
    with pytest.raises(S.PartialResults, match=note) as e:
        S.fetch_serpapi(search_terms(_prefs()))
    assert [raw.title for raw in e.value.raws] == kept and len(calls) == asked


def test_a_service_that_answers_nothing_is_reported_as_such(monkeypatch):
    calls = _mock(monkeypatch, lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request)))
    with pytest.raises(httpx.ReadTimeout):
        S.fetch_serpapi(search_terms(_prefs()))
    assert len(calls) == 2  # and it isn't asked four more times


@pytest.mark.parametrize(("title", "shown"), [
    ("Salesforce Software Engineer Job (AMTS) 2027 Batch Freshers - Bangalore/Hyderabad | Apply Link - JobInsider.in",
     "Salesforce Software Engineer Job (AMTS) 2027 Batch Freshers - Bangalore/Hyderabad"),
    ("IBM Software Developer Internship 2026 | Details, Apply Link - JobInsider.in", "IBM Software Developer Internship 2026"),
    ("Cognizant Drive 2026 | Java FSE | 2027 Batch \u2014 Apply Now", "Cognizant Drive 2026 | Java FSE | 2027 Batch"),
    ("Data Engineer - Apply online", "Data Engineer"),
    ("Full-Stack Developer (Applied AI)", "Full-Stack Developer (Applied AI)"),
])
def test_a_title_ends_where_the_board_starts_advertising(monkeypatch, title, shown):
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"jobs_results": [
        {"title": title, "company_name": "Acme", "location": "Noida, India", "share_link": "https://x.example/1"}]}))
    assert S.fetch_serpapi(search_terms(_prefs()))[0].title == shown
