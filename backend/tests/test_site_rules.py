"""Every reader stops at a bot check and slows down when told to, because the HTTP client does it for them.

The readers come from the tables the app itself uses (PLATFORMS, BOARDS, SITES), so a new one is checked here without
being added."""

import re
from pathlib import Path

import httpx
import pytest

from app.services import sources as S
from app.services.fetching import PlannedSource, fetch_one
from app.services.registry import BOARDS
from app.services.sources import polite
from app.services.sources.careers_pages import SITES

from .test_discovery import TERMS

CHALLENGE = "<html><head><title>Just a moment...</title></head><body>checking your browser</body></html>"
# A name each platform accepts, where "acme" isn't one.
KEYS = {"workday": "acme.wd5/Jobs", "eightfold": "microsoft.com", "oracle": "eeho.fa.us2.oraclecloud.com/CX",
        "jibe": "careers.amd.com", "radancy": "careers.arm.com", "zohorecruit": "careers.zohocorp.com"}
READERS = {
    **{kind: lambda kind=kind: S.fetch_token(f"{kind}:{KEYS.get(kind, 'acme')}", None, TERMS) for kind in S.PLATFORMS if kind != "site"},
    **{f"site:{name}": lambda name=name: S.fetch_token(f"site:{name}", None, TERMS) for name in SITES},
    **{b.id: lambda b=b: b.fetch(TERMS) for b in BOARDS},
    "rss": lambda: S.fetch_rss("https://feeds.example.org/jobs.rss"),
    "a pasted link": lambda: S.safe_get("https://jobs.example.org/1", ("html",)),
}
PAID_BY_THE_SEARCH = {"adzuna", "jooble", "jsearch", "serpapi", "apify"}


@pytest.fixture(autouse=True)
def keys_and_budgets(monkeypatch, settings, tmp_path):
    """Every keyed source has a key and a fresh month; links resolve to a public address."""
    settings(**{k: "x" for b in BOARDS for k in b.keys})
    monkeypatch.setattr(S.boards, "_usage_path", lambda: tmp_path / "jsearch.json")
    monkeypatch.setattr(S.boards, "_serpapi_usage_path", lambda: tmp_path / "serpapi.json")
    monkeypatch.setattr(S.apify, "_usage_path", lambda: tmp_path / "apify.json")
    monkeypatch.setattr(S.boards, "_jooble_host", None)
    monkeypatch.setattr(polite, "_resolve", lambda host: ["93.184.216.34"])


@pytest.fixture
def site(monkeypatch):
    """A site that gives every page the same answer. Returns the hosts asked, robots.txt aside, and the waits."""
    asked: list[str] = []
    waits: list[float] = []
    monkeypatch.setattr(polite.time, "sleep", waits.append)

    def answers(status, **kw):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            asked.append(request.url.host)
            return httpx.Response(status, **kw)

        monkeypatch.setattr(polite, "transport", httpx.MockTransport(handler))
        return asked, waits

    return answers


@pytest.mark.parametrize("name", READERS)
def test_a_bot_check_stops_every_reader(site, name):
    asked, _ = site(403, html=CHALLENGE, headers={"cf-mitigated": "challenge"})
    with pytest.raises(S.BotCheck, match="answered with a bot check"):
        READERS[name]()
    assert len(asked) == 1 and polite.resting(asked[0])  # asked once, then left alone for hours
    with pytest.raises(S.BotCheck):
        READERS[name]()
    assert len(asked) == 1


@pytest.mark.parametrize("name", READERS)
def test_every_reader_slows_down_when_a_site_says_so(site, name):
    """Asked again once after the wait the site names, then left alone. A search that counts against your plan isn't
    asked again at all."""
    asked, waits = site(429, headers={"Retry-After": "7"})
    with pytest.raises(S.DiscoveryError):
        READERS[name]()
    if name in PAID_BY_THE_SEARCH:
        assert len(asked) == 1 and 7.0 not in waits
    else:
        assert asked == [asked[0]] * 2 and waits.count(7.0) == 1
    before = len(asked)
    with pytest.raises(S.DiscoveryError):
        READERS[name]()
    assert len(asked) == before, "it was asked again after saying no"


def test_a_429_that_passes_costs_nothing_but_the_wait(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(polite.time, "sleep", waits.append)
    answers = iter([httpx.Response(429, headers={"Retry-After": "3"}),
                    httpx.Response(200, json={"jobs": [{"id": 1, "title": "SDE", "absolute_url": "https://x.example/1"}]})])
    monkeypatch.setattr(polite, "transport", httpx.MockTransport(lambda r: next(answers)))
    assert [p.title for p in S.fetch_greenhouse("acme", "Acme")] == ["SDE"]
    assert waits == [3.0] and not polite.resting("boards-api.greenhouse.io")


def test_a_refused_page_of_any_length_is_only_read_at_its_start(monkeypatch):
    """A pasted link is streamed. Telling a bot check from a plain refusal needs the page's first lines, not all of it."""
    sent = []

    def endless():
        while len(sent) < 10_000:
            sent.append(1)
            yield b"<p>no</p>" * 100

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(403, headers={"content-type": "text/html"}, content=endless())

    monkeypatch.setattr(polite, "transport", httpx.MockTransport(handler))
    with pytest.raises(S.DiscoveryError, match="returned 403"):
        S.safe_get("https://jobs.example.org/1", ("html",))
    assert len(sent) * 900 < 2 * polite.CHALLENGE_BYTES
    assert not polite.resting("jobs.example.org")  # a plain refusal


def test_a_platform_too_busy_to_say_is_not_a_company_without_a_board(monkeypatch):
    """Looking for a company's board asks each platform. "No board" is remembered for a week, so a platform that only
    said "slow down" must not count as one."""
    def handler(request):
        if request.url.host == "api.ashbyhq.com" and "/busy" in request.url.path:
            return httpx.Response(429, headers={"Retry-After": "600"})
        if request.url.host == "api.smartrecruiters.com":
            return httpx.Response(200, json={"totalFound": 2 if "/found" in request.url.path else 0})
        return httpx.Response(404)

    monkeypatch.setattr(polite, "transport", httpx.MockTransport(handler))
    assert S.detect("nowhere") is None  # every platform answered: there's no board
    with pytest.raises(S.SlowDown):
        S.detect("busy")
    assert S.detect("found") == "smartrecruiters:found"  # Ashby is still resting, but another platform has the board
    res, _ = fetch_one(PlannedSource("auto:busy", "Busy", "busy", "Busy"), TERMS, {})
    assert res.resolved is None and not res.skipped and "rate-limited" in res.error  # looked for again next time


def test_no_reader_makes_requests_of_its_own():
    """The rules are in polite.client(). A reader that called httpx directly would leave them out."""
    folder = Path(S.__file__).parent
    for f in folder.glob("*.py"):
        if f.name != "polite.py":
            assert not re.search(r"\bhttpx\.(Client|AsyncClient|get|post|put|request|stream)\(", f.read_text("utf-8")), f.name
