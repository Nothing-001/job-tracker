"""Oracle Recruiting Cloud (Texas Instruments, JPMorgan, Oracle) and Jibe (AMD) careers sites."""

from urllib.parse import unquote

import httpx
import pytest

from app.services import catalog
from app.services import sources as S
from app.services.fetching import search_terms
from app.user_settings import Preferences

from .test_discovery import TERMS, _mock


def _oracle_handler(total_india=30):
    seen: list[str] = []

    def handler(request):
        url = unquote(str(request.url))
        seen.append(url)
        if "recruitingCEJobRequisitionDetails" in url:
            assert 'ById;Id="25020664",siteNumber=CX' in url
            return httpx.Response(200, json={"items": [{
                "ExternalDescriptionStr": "<p>Design analog blocks for motor drivers.</p>",
                "ExternalQualificationsStr": "<ul><li>Bachelor's degree in Electrical Engineering</li></ul>",
                "PrimaryLocation": "Bengaluru, Karnataka, India", "secondaryLocations": [],
            }]})
        assert "findReqs;siteNumber=CX" in url  # sent unencoded, as the careers page does
        if "facetsList=LOCATIONS" in url:
            return httpx.Response(200, json={"items": [{"TotalJobsCount": 874, "requisitionList": [], "locationsFacet": [
                {"Id": 100001734561645, "Name": "Bengaluru, Karnataka, India", "TotalCount": 107},
                {"Id": 300000000361484, "Name": "India", "TotalCount": total_india},
            ]}]})
        assert "selectedLocationsFacet=300000000361484" in url
        offset = int(url.split("offset=")[1].split(",")[0])
        rows = [{"Id": str(25020664 + i), "Title": "Analog Design Engineer" if i == 0 else f"Test Engineer {i}",
                 "PostedDate": "2026-12-07", "PrimaryLocation": "Bengaluru, Karnataka, India", "secondaryLocations": []}
                for i in range(offset, min(offset + 25, total_india))]
        return httpx.Response(200, json={"items": [{"TotalJobsCount": total_india, "requisitionList": rows}]})

    return handler, seen


def test_oracle_careers_sites_are_read_for_india(monkeypatch):
    handler, seen = _oracle_handler()
    _mock(monkeypatch, handler)
    raws = S.fetch_oracle("edbz.fa.us2.oraclecloud.com/CX", "Texas Instruments", TERMS)
    assert len(raws) == 30 and len([u for u in seen if "offset=" in u]) == 2  # 25 a page
    first = raws[0]
    assert first.title == "Analog Design Engineer" and first.company == "Texas Instruments" and first.india_checked
    assert first.url == "https://edbz.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/job/25020664"
    assert first.posted_at.strftime("%Y-%m-%d") == "2026-12-07" and first.location == "Bengaluru, Karnataka, India"
    d = first.details()
    assert "motor drivers" in d["description"] and "Electrical Engineering" in d["description"]


@pytest.mark.parametrize(("sent", "text"), [
    ({"ExternalDescriptionStr": "", "ExternalQualificationsStr": None}, "As an Application Engineer II you will lead a team."),
    ({"ExternalDescriptionStr": "<p>&nbsp;</p>"}, "As an Application Engineer II you will lead a team."),
    ({"ExternalQualificationsStr": "<p>A degree in engineering.</p>"}, "A degree in engineering."),
])
def test_a_job_that_oracle_has_only_a_short_text_for(monkeypatch, sent, text):
    """Honeywell publishes some of its jobs like that (29 Dec 2026), and they had none here. What it says of itself is no job's text."""
    job = {"ShortDescriptionStr": "<p>As an Application Engineer II you will lead a team.</p>", "PrimaryLocation": "Pune, India",
           "CorporateDescriptionStr": "<p>Honeywell helps organizations solve the world's most complex challenges.</p>", **sent}
    _mock(monkeypatch, lambda request: httpx.Response(200, json={"items": [job]}))
    site = S.oracle.oracle_site("ibqbjb.fa.ocs.oraclecloud.com/Honeywell")
    assert S.oracle.oracle_details(site, "Honeywell careers (Oracle)", "164544") == {"description": text, "location": "Pune, India"}


def test_oracle_site_with_nothing_in_india(monkeypatch):
    def handler(request):
        return httpx.Response(200, json={"items": [{"TotalJobsCount": 5, "requisitionList": [],
                                                    "locationsFacet": [{"Id": 1, "Name": "Germany", "TotalCount": 5}]}]})

    _mock(monkeypatch, handler)
    assert S.fetch_oracle("jpmc.fa.oraclecloud.com/CX_1001", "JPMorgan Chase", TERMS) == []


def test_oracle_sites_on_the_ocs_domain_and_a_listed_own_address_are_accepted():
    assert S.oracle.oracle_site("ibqbjb.fa.ocs.oraclecloud.com/Honeywell").key == "ibqbjb.fa.ocs.oraclecloud.com/Honeywell"
    dell = S.oracle.oracle_site("https://enterpriseplatform.dell.com/hcmUI/CandidateExperience/en/sites/careers/jobs")
    assert dell.host == "enterpriseplatform.dell.com" and dell.site == "careers"
    assert S.parse_source("https://enterpriseplatform.dell.com/hcmUI/CandidateExperience/en/sites/careers/jobs") == (
        "oracle:enterpriseplatform.dell.com/careers"
    )


def test_oracle_refuses_an_address_that_is_not_listed():
    for key in ("evil.example.com/CX", "https://evil.example.com/hcmUI/CandidateExperience/en/sites/CX/jobs",
                "enterpriseplatform.dell.com.evil.test/CX"):
        try:
            S.oracle.oracle_site(key)
        except ValueError:
            continue
        raise AssertionError(f"{key} should have been refused")


def test_companies_moved_from_check_yourself_to_automatic_readers():
    for cid, token in {
        "amex": "oracle:egug.fa.us2.oraclecloud.com/CX_1",
        "dell": "oracle:enterpriseplatform.dell.com/careers",
        "honeywell": "oracle:ibqbjb.fa.ocs.oraclecloud.com/Honeywell",
        "exl": "oracle:fa-ewjt-saasfaprod1.fa.ocs.oraclecloud.com/CX_2",
        "expedia": "workday:expedia.wd108/search",
        "thoughtworks": "ashby:thoughtworks",
    }.items():
        company = catalog.BY_ID[cid]
        assert token in company.sources and company.group != "alerts", cid
        S.parse_source(token)  # a token the app can read


def test_smartrecruiters_leaves_no_gap_in_a_place(monkeypatch):
    """Its own words for a place have an empty part where a company names no state: "Hyderabad, , India"."""
    posting = {"id": "7", "name": "Engineer", "location": {"city": "Hyderabad", "region": "", "country": "in", "fullLocation": "Hyderabad, , India"}}
    _mock(monkeypatch, lambda request: httpx.Response(200, json={"totalFound": 1, "content": [posting]}))
    assert [r.location for r in S.fetch_smartrecruiters("Experian", None, TERMS)] == ["Hyderabad, India"]


def test_jibe_careers_sites(monkeypatch):
    pages = {1: [("104343", "Staff Researcher - AI Agents"), ("102332", "Firmware Applications Engineer")],
             2: [("102297", "Board Design Engineer")]}

    def handler(request):
        assert request.url.host == "careers.amd.com" and request.url.path == "/api/jobs"
        assert request.url.params["location"] == "India" and request.url.params["sortBy"] == "posted_date"
        page = int(request.url.params["page"])
        jobs = [{"data": {"slug": s, "req_id": s, "title": t, "city": "Bangalore", "country": "India",
                          "full_location": "Bangalore, India", "posted_date": "2026-12-07T11:42:00+0000",
                          "description": "<p>Build firmware.</p>", "qualifications": "<p>BE in EE</p>"}}
                for s, t in pages.get(page, [])]
        return httpx.Response(200, json={"jobs": jobs, "totalCount": 3, "count": 3})

    calls = _mock(monkeypatch, handler, robots={"careers.amd.com": "User-agent: *\nAllow: /\ncrawl-delay: 5\n"})
    raws = S.fetch_jibe("careers.amd.com", "AMD", TERMS)
    assert [r.title for r in raws] == ["Staff Researcher - AI Agents", "Firmware Applications Engineer", "Board Design Engineer"]
    r = raws[1]
    assert r.url == "https://careers.amd.com/careers-home/jobs/102332?lang=en-us" and r.india_checked
    assert "Build firmware" in r.description and "BE in EE" in r.description
    assert len(calls) == 2  # stopped once all three were in


def test_new_kinds_parse_and_name():
    assert S.parse_source("https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/jobs") == \
        "oracle:jpmc.fa.oraclecloud.com/CX_1001"
    assert S.parse_source("oracle:edbz.fa.us2.oraclecloud.com/CX") == "oracle:edbz.fa.us2.oraclecloud.com/CX"
    assert S.parse_source("jibe:careers.amd.com") == "jibe:careers.amd.com"
    assert S.platform_name("oracle:edbz.fa.us2.oraclecloud.com/CX") == "Oracle careers site"
    assert S.careers_page("jibe:careers.amd.com") == "https://careers.amd.com/careers-home/jobs?location=India"
    assert S.eightfold_host("infineon.com") == "jobs.infineon.com"
    for cid in ("ti", "oracle", "jpmorgan", "amd", "infineon", "renesas", "morganstanley", "microchip"):
        comp = catalog.BY_ID[cid]
        assert comp.sources and not comp.sources[0].startswith("auto:"), cid
        for token in comp.sources:
            assert S.parse_source(token) == token, token


ST_ROBOTS = "User-agent: *\nDisallow: /\nAllow: /$\nAllow: /careers\nAllow: /api/apply\nAllow: /api/pcsx\n"


def test_eightfold_site_without_the_newer_search_api(monkeypatch):
    """STMicroelectronics' Eightfold site answers only the older API that its careers page uses."""
    jobs = [
        {"id": 563637170419917, "name": "Analog Design Engineer", "display_job_id": "8835",
         "location": "Greater Noida, India", "locations": ["Greater Noida, India"], "t_create": 1796044110,
         "canonicalPositionUrl": "https://stmicroelectronics.eightfold.ai/careers/job/563637170419917"},
        {"id": 563637173783672, "name": "Security Service Manager", "display_job_id": "15845",
         "location": "Crolles, France", "locations": ["Crolles, France", "Greater Noida, India"], "t_create": 1796044110},
    ] + [{"id": 900 + i, "name": f"Test Engineer {i}", "locations": ["Bengaluru, India"], "t_create": 1796044110}
         for i in range(10)]

    def handler(request):
        p = request.url.params
        assert request.url.host == "stmicroelectronics.eightfold.ai" and p["domain"] == "stmicroelectronics.com"
        if request.url.path == "/api/pcsx/search":
            return httpx.Response(403, text='{"message": "PCSX is not enabled for this user."}\n')
        if request.url.path == "/api/apply/v2/jobs/563637170419917":
            return httpx.Response(200, json={"id": 563637170419917, "job_description": "<p>Design LDOs and ADCs.</p>"})
        assert request.url.path == "/api/apply/v2/jobs" and p["location"] == "India"
        assert p["query"] == "software engineer" and p["num"] == "10"
        start = int(p["start"])
        return httpx.Response(200, json={"positions": jobs[start:start + 10], "count": len(jobs)})

    calls = _mock(monkeypatch, handler, robots={"stmicroelectronics.eightfold.ai": ST_ROBOTS})
    raws = S.fetch_eightfold("stmicroelectronics.com", "STMicroelectronics", TERMS)
    assert len(raws) == 12 and len(calls) == 3  # one refused newer-API call, then two pages of 10
    first, second = raws[0], raws[1]
    assert first.title == "Analog Design Engineer" and first.company == "STMicroelectronics" and first.india_checked
    assert first.external_id == "8835" and first.source == "eightfold:stmicroelectronics.com"
    assert first.url == "https://stmicroelectronics.eightfold.ai/careers/job/563637170419917"
    assert second.location == "Crolles, France; Greater Noida, India" and second.india_checked
    assert second.url == "https://stmicroelectronics.eightfold.ai/careers/job/563637173783672"
    assert first.posted_at.year == 2026 and "LDOs" in first.details()["description"]


def test_eightfold_links_without_a_domain_and_the_newer_catalog_entries():
    assert S.parse_source("https://stmicroelectronics.eightfold.ai/careers?location=India") == \
        "eightfold:stmicroelectronics.com"
    assert S.parse_source("https://morganstanley.eightfold.ai/careers?domain=morganstanley.com") == \
        "eightfold:morganstanley.com"
    assert catalog.BY_ID["st"].sources == ("eightfold:stmicroelectronics.com",)
    assert catalog.BY_ID["nielsen"].sources == ("smartrecruiters:TheNielsenCompany",)
    assert catalog.BY_ID["sandisk"].portal == "https://avature.sandisk.com/Careers"


def test_jibe_site_with_its_own_job_links_and_written_dates(monkeypatch):
    """Schneider Electric's site links jobs as /jobs/<id> and writes dates as "December 7, 2026"."""
    def handler(request):
        assert request.url.host == "careers.se.com" and request.url.path == "/api/jobs"
        jobs = [{"data": {"slug": "149993", "req_id": "149993", "title": "Firmware Engineer", "country": "India",
                          "full_location": "Bangalore, India", "posted_date": "December 7, 2026",
                          "meta_data": {"canonical_url": "https://careers.se.com/jobs/149993?lang=en-us"}}},
                {"data": {"slug": "146033", "req_id": "146033", "title": "Test Engineer", "country": "India",
                          "full_location": "Gurugram, India", "posted_date": "not a date",
                          "create_date": "2026-12-01T09:00:00+0000",
                          "meta_data": {"canonical_url": "https://elsewhere.example/jobs/146033"}}}]
        return httpx.Response(200, json={"jobs": jobs, "totalCount": 2})

    _mock(monkeypatch, handler, robots={"careers.se.com": "User-agent: *\nAllow: /\ncrawl-delay: 5\n"})
    first, second = S.fetch_jibe("careers.se.com", "Schneider Electric", TERMS)
    assert first.url == "https://careers.se.com/jobs/149993?lang=en-us"
    assert (first.posted_at.year, first.posted_at.month, first.posted_at.day) == (2026, 12, 7)
    assert second.url == "https://careers.se.com/jobs/146033?lang=en-us"  # a link to another site isn't used
    assert second.posted_at.day == 1
    assert S.careers_page("jibe:careers.se.com") == "https://careers.se.com/jobs?location=India"


def test_companies_added_in_december():
    assert S.eightfold_host("ericsson.com") == "jobs.ericsson.com"
    assert S.eightfold_host("eaton.com") == "eaton.eightfold.ai"
    for cid in ("onsemi", "silabs", "altera", "ericsson", "nokia", "emerson", "eaton", "schneider", "hitachi",
                "medtronic"):
        comp = catalog.BY_ID[cid]
        assert comp.default and comp.sources and not comp.sources[0].startswith("auto:"), cid
        for token in comp.sources:
            assert S.parse_source(token) == token, token
        assert cid in catalog.DEFAULT_IDS


def test_companies_whose_workday_site_refuses_us_are_also_read_from_their_other_board():
    extra = {"nasdaq": "greenhouse:nasdaq", "nvidia": "eightfold:nvidia.com", "micron": "eightfold:micron.com",
             "paypal": "eightfold:paypal.com", "autodesk": "eightfold:autodesk.com"}
    for company_id, token in extra.items():
        sources = catalog.BY_ID[company_id].sources
        assert token in sources and any(t.startswith("workday:") for t in sources), company_id


def test_companies_with_no_readable_feed_sit_in_their_own_group_and_are_searched_on_google():
    silent = [c for c in catalog.CATALOG if not c.sources]
    assert silent and all(c.group == "alerts" for c in silent)
    assert all(c.group != "alerts" for c in catalog.CATALOG if c.sources)
    assert {"Apple", "Info Edge", "Yubi"} <= set(search_terms(Preferences()).sweep) and len(search_terms(Preferences()).sweep) == len(silent)
    assert "alerts" in dict(catalog.GROUPS)
