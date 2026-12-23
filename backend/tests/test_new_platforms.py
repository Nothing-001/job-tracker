"""Recruitee, Personio, Breezy HR, Teamtailor and Rippling boards, and the platform table they join."""

import httpx
import pytest

from app.services import closing, filters
from app.services import sources as S
from app.services.sources.rippling import rippling_details

from .test_discovery import TERMS, _mock


# ------------------------------------------------------------------ links and the platform table
@pytest.mark.parametrize("link,token", [
    ("https://acme.recruitee.com/o/backend-engineer", "recruitee:acme"),
    ("https://acme.jobs.personio.de/job/123", "personio:acme"),
    ("https://acme.jobs.personio.com/", "personio:acme"),
    ("https://acme.breezy.hr/p/abc-engineer", "breezy:acme"),
    ("https://acme.teamtailor.com/jobs/1-engineer", "teamtailor:acme"),
    ("https://ats.rippling.com/acme/jobs/84d3", "rippling:acme"),
    ("recruitee:Acme", "recruitee:acme"),
    ("rippling:acme", "rippling:acme"),
])
def test_careers_links_on_the_new_platforms_are_recognised(link, token):
    assert S.parse_source(link) == token


def test_www_and_api_hosts_are_not_taken_for_company_names():
    for link in ("https://www.recruitee.com/", "https://ats.rippling.com/api/v2/board/x/jobs"):
        with pytest.raises(ValueError):
            S.parse_source(link)


def test_every_platform_has_a_name_careers_page_and_closing_rule():
    for kind, p in S.PLATFORMS.items():
        assert p.name and p.listing in ("full", "search")
        assert kind in filters.COMPANY_KINDS
    for kind in ("recruitee", "personio", "breezy", "teamtailor", "rippling"):
        assert S.platform_name(f"{kind}:acme") != kind
        assert S.careers_page(f"{kind}:acme").startswith("https://")
        assert kind in closing.LISTED_ONLY  # full listings: missing three times closes a job
    assert closing.LISTED_AND_LOOKUP == ("greenhouse", "lever", "radancy")
    assert set(closing.SEARCHED) == {"workday", "oracle", "eightfold", "smartrecruiters"}


def test_an_unknown_token_is_an_error():
    with pytest.raises(S.DiscoveryError):
        S.fetch_token("nosuch:acme", None, TERMS)


# ------------------------------------------------------------------ readers
def test_recruitee_offers_with_locations_remote_and_pay(monkeypatch):
    def handler(request):
        assert request.url.host == "acme.recruitee.com" and request.url.path == "/api/offers/"
        return httpx.Response(200, json={"offers": [
            {"id": 7, "title": "Backend Engineer", "status": "published", "careers_url": "https://acme.recruitee.com/o/be",
             "locations": [{"city": "Bengaluru", "country": "India"}], "remote": True, "company_name": "Acme",
             "description": "<p>Go and Postgres</p>", "requirements": "<p>2 years</p>",
             "published_at": "2026-12-15 10:26:39 UTC", "salary": {"min": 1800000, "max": 2400000, "currency": "INR",
                                                                     "period": "year"}},
            {"id": 8, "title": "Draft role", "status": "draft"},
        ]})

    _mock(monkeypatch, handler)
    [r] = S.fetch_token("recruitee:acme", "Acme Corp", TERMS)
    assert (r.source, r.external_id, r.company) == ("recruitee:acme", "7", "Acme Corp")
    assert r.location == "Bengaluru, India, Remote" and "Go and Postgres" in r.description and "2 years" in r.description
    assert r.posted_at.year == 2026 and r.pay.min == 1800000 and r.pay.currency == "INR"


PERSONIO_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs><position><id>42</id><subcompany>Acme GmbH</subcompany><office>Bengaluru</office>
<additionalOffices><office>Pune</office></additionalOffices><name>Firmware Engineer</name>
<jobDescriptions><jobDescription><name>Your tasks</name><value>&lt;p&gt;Write C for MCUs&lt;/p&gt;</value></jobDescription>
</jobDescriptions><createdAt>2026-12-03T10:48:46+00:00</createdAt></position></workzag-jobs>"""


def test_personio_xml_feed(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(200, content=PERSONIO_XML, headers={"content-type": "text/xml"}))
    [r] = S.fetch_personio("acme")
    assert r.title == "Firmware Engineer" and r.company == "Acme GmbH" and r.location == "Bengaluru; Pune"
    assert r.url == "https://acme.jobs.personio.de/job/42" and "Write C for MCUs" in r.description


def test_personio_refuses_documents_with_entities(monkeypatch):
    evil = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "boom">]><workzag-jobs/>'
    _mock(monkeypatch, lambda r: httpx.Response(200, content=evil))
    with pytest.raises(S.DiscoveryError, match="document type"):
        S.fetch_personio("acme")


def test_personio_site_that_opts_out_is_left_alone(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(200, content=PERSONIO_XML),
          robots={"acme.jobs.personio.de": "User-agent: *\nDisallow: /xml"})
    with pytest.raises(S.RobotsDisallowed):
        S.fetch_personio("acme")


def test_personio_board_not_found(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(404))
    with pytest.raises(S.BoardNotFound):
        S.fetch_personio("gone")


def test_breezy_positions(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(200, json=[{
        "id": "abc", "name": "ML Engineer", "url": "https://acme.breezy.hr/p/abc", "published_date": "2026-12-01T00:00:00Z",
        "locations": [{"country": {"name": "India", "id": "IN"}, "city": "Noida", "is_remote": False}],
        "company": {"name": "Acme"}, "salary": "₹12,00,000 - ₹18,00,000 / year"}]))
    [r] = S.fetch_breezy("acme")
    assert (r.title, r.company, r.location) == ("ML Engineer", "Acme", "Noida, India") and r.pay is not None


TEAMTAILOR_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Acme</title>
<item><title>Data Scientist</title><description>&lt;p&gt;Python, SQL&lt;/p&gt;</description>
<pubDate>Fri, 18 Dec 2026 09:13:51 +0100</pubDate><link>https://acme.teamtailor.com/jobs/1-data-scientist</link>
<remoteStatus>fully</remoteStatus><guid>g-1</guid><tt:locations><tt:location><tt:city>Gurugram</tt:city>
<tt:country>India</tt:country></tt:location></tt:locations></item></channel></rss>"""


def test_teamtailor_feed(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(200, content=TEAMTAILOR_RSS))
    [r] = S.fetch_teamtailor("acme", "Acme")
    assert r.location == "Gurugram, India; Remote" and r.external_id == "g-1" and "Python" in r.description
    assert r.posted_at.hour == 8  # 09:13 at +01:00, stored as UTC


def test_rippling_pages_through_the_board(monkeypatch):
    def handler(request):
        page = int(request.url.params["page"])
        assert request.url.params["pageSize"] == "100"
        items = [{"id": f"{page}-{i}", "name": "Software Engineer", "url": f"https://ats.rippling.com/acme/jobs/{page}-{i}",
                  "locations": [{"city": "Bengaluru", "country": "India", "workplaceType": "HYBRID"}]} for i in range(2)]
        return httpx.Response(200, json={"items": items, "page": page, "totalPages": 3})

    _mock(monkeypatch, handler)
    raws = S.fetch_rippling("acme", "Acme")
    assert len(raws) == 6 and raws[0].location == "Bengaluru, India"


def test_a_rippling_job_says_what_the_role_is_before_what_the_company_is(monkeypatch):
    def handler(request):
        if request.url.host == "ats.rippling.com":
            return httpx.Response(200, json={"items": [{"id": "x", "name": "SDE", "url": "https://ats.rippling.com/acme/jobs/854ee9f5-885b"}], "totalPages": 1})
        assert str(request.url) == "https://api.rippling.com/platform/api/ats/v1/board/acme/jobs/854ee9f5-885b"
        return httpx.Response(200, json={"createdOn": "2026-01-02T03:04:05-08:00", "description": {
            "company": "<p>Founded 15 years ago.</p>", "role": "<ul><li>Java</li><li>1+ years of experience</li></ul>"}})

    _mock(monkeypatch, handler)
    [raw] = S.fetch_rippling("acme", "Acme")
    assert raw.details() == {"description": "Java\n\n1+ years of experience\n\nFounded 15 years ago."}
    assert rippling_details("acme", "https://ats.rippling.com/acme/jobs", "Acme") == {}  # no job in the link


def test_rippling_keeps_earlier_pages_when_a_later_one_fails(monkeypatch):
    def handler(request):
        if request.url.params["page"] == "1":
            return httpx.Response(429)
        return httpx.Response(200, json={"items": [{"id": "1", "name": "SDE"}], "totalPages": 5})

    _mock(monkeypatch, handler)
    with pytest.raises(S.PartialResults) as e:
        S.fetch_rippling("acme")
    assert len(e.value.raws) == 1


def test_detect_finds_a_recruitee_board(monkeypatch):
    def handler(request):
        if request.url.host == "acme.recruitee.com":
            return httpx.Response(200, json={"offers": [{"id": 1}]})
        if "smartrecruiters" in request.url.host:
            return httpx.Response(200, json={"totalFound": 0})
        return httpx.Response(404)

    _mock(monkeypatch, handler)
    assert S.detect("acme") == "recruitee:acme"
