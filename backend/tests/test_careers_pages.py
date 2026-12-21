"""Companies' own careers pages (D. E. Shaw, Google) and Zoho Recruit sites: what each reader keeps and what it refuses."""

import json

import httpx
import pytest

from app.services import catalog
from app.services import sources as S

from .test_discovery import TERMS, _mock

DESHAW = """<div class="jobs"><div class="job" data-job-id="7913"><div class="information"><p class="category">Core Tech</p>
<span class="location">HYD/BLR</span></div><div class="description-wrapper"><a class="parent-arrow-long"
href="/careers/core-tech-senior-member-techops-python-infra-7913"><p><span class="job-display-name">Core Tech/Senior Member, TechOps</span>
<span>: We are looking for a candidate to lead operations&hellip;</span></p></a></div></div>
<div class="job" data-job-id="2781"><div class="information"><p class="category">Operations</p><span class="location">GGM</span></div>
<div class="description-wrapper"><a href="/careers/all-positions-in-financial-operations-2781"><p>
<span class="job-display-name">All positions in Financial Operations</span><span>x</span></p></a></div></div></div>"""


def test_deshaw_reads_the_page_and_skips_category_links(monkeypatch):
    _mock(monkeypatch, lambda request: httpx.Response(200, text=DESHAW))
    raws = S.fetch_token("site:deshaw", None, TERMS)
    assert [r.title for r in raws] == ["Core Tech/Senior Member, TechOps"]
    r = raws[0]
    assert r.location == "Hyderabad; Bengaluru" and r.company == "D. E. Shaw India" and r.india_checked
    assert r.url == "https://www.deshawindia.com/careers/core-tech-senior-member-techops-python-infra-7913"
    assert r.external_id == "7913" and "Core Tech" in r.description


def test_deshaw_page_with_no_openings_is_an_error_not_an_empty_list(monkeypatch):
    _mock(monkeypatch, lambda request: httpx.Response(200, text="<html>changed</html>"))
    with pytest.raises(S.DiscoveryError, match="no openings"):
        S.fetch_token("site:deshaw", None, TERMS)


def test_a_careers_page_without_a_reader_is_refused():
    with pytest.raises(ValueError):
        S.parse_source("site:nowhere")
    assert S.parse_source("site:DESHAW") == "site:deshaw"


def _google_page(jobs):
    data = json.dumps([jobs, None, len(jobs), 20])
    links = "".join(f'<a href="/about/careers/applications/jobs/results/{j[0]}-{slug}">x</a>' for j, slug in
                    zip(jobs, ("software-engineer-ml", "sales-manager"), strict=False))
    return f"<html>{links}<script>AF_initDataCallback({{key: 'ds:1', hash: '2', data:{data}, sideChannel: {{}}}});</script></html>"


def _google_job(jid, title, place):
    return [jid, title, "https://www.google.com/about/careers/applications/signin?jobId=abc", [None, "<ul><li>Build things</li></ul>"],
            [None, "<ul><li>BS in CS</li></ul>"], "p", None, "Google", "en-US", [[place, ["addr"], "city", "1", "KA"]], [None, "x"], [2],
            [1797228440, 375000000]]


def test_google_careers_keeps_india_jobs_and_asks_once_per_role(monkeypatch):
    page = _google_page([_google_job("111", "Software Engineer, ML", "Bengaluru, Karnataka, India"),
                         _google_job("222", "Sales Manager", "Dublin, Ireland")])
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, text=page)

    _mock(monkeypatch, handler)
    raws = S.fetch_token("googlecareers:india", None, TERMS)
    assert [r.title for r in raws] == ["Software Engineer, ML"]  # the Dublin job drops out; the same job twice counts once
    assert raws[0].url.endswith("/results/111-software-engineer-ml") and raws[0].posted_at.year == 2026 and raws[0].company == "Google"
    assert len(seen) == 1 + len(TERMS.queries[:3])
    assert not any("page=" in u for u in seen)  # Google's robots.txt keeps tools off page=N


def test_google_careers_page_without_job_data_is_an_error(monkeypatch):
    _mock(monkeypatch, lambda request: httpx.Response(200, text="<html>nothing</html>"))
    with pytest.raises(S.DiscoveryError, match="job data"):
        S.fetch_token("googlecareers:india", None, TERMS)


ZOHO_RSS = """<?xml version='1.0' encoding='utf-8'?><rss version='2.0'><channel><title>Zoho - Careers</title>
<item><title><![CDATA[Software Developers]]></title><link>https://careers.zohocorp.com/jobs/Careers/193779000024446019/Software-Developers?source=RSS</link>
<description><![CDATA[Category: Technology <br><br>Location: Tamil Nadu Tamil Nadu India <br><br><br><span id="spandesc"><ul><li>Design low-latency apps.</li></ul></span>]]></description>
<guid>1</guid><pubDate>Mon, 29 Sep 2025 10:00:13 IST</pubDate></item></channel></rss>"""


def test_zoho_recruit_reads_the_sites_own_rss_feed(monkeypatch):
    handler_seen = []

    def handler(request):
        handler_seen.append(str(request.url))
        return httpx.Response(200, text=ZOHO_RSS)

    _mock(monkeypatch, handler)
    raws = S.fetch_token("zohorecruit:careers.zohocorp.com", None, TERMS)
    assert handler_seen == ["https://careers.zohocorp.com/jobs/Careers/rss"]
    r = raws[0]
    assert r.title == "Software Developers" and r.company == "Zoho" and r.location == "Tamil Nadu India"
    assert r.url == "https://careers.zohocorp.com/jobs/Careers/193779000024446019/Software-Developers"
    assert r.external_id == "193779000024446019" and "low-latency" in r.description


def test_zoho_recruit_only_accepts_its_own_hosts():
    assert S.parse_source("https://acme.zohorecruit.in/jobs/Careers") == "zohorecruit:acme.zohorecruit.in"
    assert S.parse_source("zohorecruit:acme.zohorecruit.com/Openings") == "zohorecruit:acme.zohorecruit.com/Openings"
    for bad in ("zohorecruit:evil.example.com", "zohorecruit:zohorecruit.in.evil.test"):
        with pytest.raises(ValueError):
            S.parse_source(bad)


def test_google_deshaw_and_zoho_are_automatic_in_the_catalog():
    for cid, token in {"google": "googlecareers:india", "deshaw": "site:deshaw", "zoho": "zohorecruit:careers.zohocorp.com"}.items():
        company = catalog.BY_ID[cid]
        assert company.sources == (token,) and company.group != "alerts"
