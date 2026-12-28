"""A check's speed: every server is asked side by side and at its own pace, over connections that stay open, and only
the openings worth storing have their description worked out."""

import threading
from collections import Counter
from functools import partial

import httpcore
import httpx
import pytest
from sqlalchemy import select

from app.models import JobPosting
from app.services import sources as S
from app.services.fetching import read_descriptions
from app.services.sources import base, polite
from app.services.sources.lanes import LANES, server_of

from .test_check_in_steps import GH, me  # noqa: F401  (a fixture)
from .test_discovery import _mock


def quiet(*_):
    pass


# ------------------------------------------------------------------ lanes
def test_a_server_with_many_sources_holds_up_nobody_else():
    lock, now, most, elsewhere, all_of_them = threading.Lock(), Counter(), Counter(), set(), threading.Event()

    def read(token):
        server = server_of(token)
        with lock:
            now[server] += 1
            most[server] = max(most[server], now[server])
        if server == "lever":
            all_of_them.wait(10)  # Lever's line stays long until everybody else has been read
        with lock:
            now[server] -= 1
            elsewhere.update({token} - {f"lever:{i}" for i in range(12)})
            if len(elsewhere) == 4:
                all_of_them.set()
        return token.upper()

    plan = [f"lever:{i}" for i in range(12)] + ["ashby:x", "workday:a.wd1/x", "workday:b.wd1/x", "workday:c.wd5/x"]
    told = []
    assert S.in_lanes(plan, str, read, workers=8, done=told.append) == [t.upper() for t in plan]  # answers in plan order
    assert told == list(range(1, 17))
    assert most["lever"] == LANES  # and no more at once, though five workers were free
    assert all_of_them.is_set()


@pytest.mark.parametrize("source, server", [
    ("workday:adobe.wd5/external_experienced", "wd5"), ("workday:sanofi.wd103/x", "wd103"), ("workday:odd", "workday"),
    ("greenhouse:acme", "greenhouse"), ("adzuna", "adzuna"), ("rss:https://a.example/jobs.rss", "rss"),
])
def test_whose_servers_a_source_is_read_from(source, server):
    assert server_of(source) == server


def test_a_mistake_in_the_app_isnt_swallowed():
    with pytest.raises(ZeroDivisionError):
        S.in_lanes(["lever:a", "lever:b"], str, lambda t: 1 / 0, workers=2)
    assert S.in_lanes([], str, str, workers=2) == []


# ------------------------------------------------------------------ connections
def test_clients_share_connections_and_leave_them_open(monkeypatch):
    answer = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 11\r\n\r\n{\"jobs\":[]}"
    opened = []

    class Backend(httpcore.MockBackend):
        def connect_tcp(self, host, *a, **kw):
            opened.append(host)
            return super().connect_tcp(host, *a, **kw)

    ours = polite._PublicTransport()
    ours._pool = httpcore.ConnectionPool(network_backend=Backend([answer] * 3))
    monkeypatch.setattr(polite, "transport", None)
    monkeypatch.setattr(polite, "_connections", lambda: ours)
    for board in ("a", "b", "c"):  # a client each, as the readers do
        assert polite.get_json(f"http://boards-api.greenhouse.io/v1/boards/{board}/jobs", "Greenhouse") == {"jobs": []}
    assert opened == ["boards-api.greenhouse.io"]


# ------------------------------------------------------------------ descriptions
def test_a_description_is_made_when_its_read_and_once():
    made = []
    raw = S.RawPosting(GH, "SDE", "Acme", description=lambda: made.append(1) or "Python")
    assert made == []
    assert (raw.description, raw.description, made) == ("Python", "Python", [1])
    raw.description = "The full text"
    assert raw.description == "The full text"
    assert S.RawPosting(GH, "SDE", "Acme").description is None
    odd = S.RawPosting(GH, "SDE", "Acme", description=partial(base._text, {"not": "text"}))
    assert odd.description is None  # one site's odd data loses its text, not the check


def test_a_check_works_out_only_the_descriptions_it_needs(client, db, me, monkeypatch):  # noqa: F811
    """Those it stores, and those of engineering jobs in India, for the pay they may state."""
    openings = [("Software Engineer", "Noida, India"), ("Chief Counsel", "Noida, India"), ("Sales Manager", "Noida, India"),
                ("Software Engineer, Maps", "Berlin, Germany"), ("Senior Director, Engineering", "Noida, India")]
    jobs = [{"id": i, "title": t, "absolute_url": f"https://job-boards.greenhouse.io/acme/jobs/{i}", "location": {"name": place},
             "content": f"&lt;p&gt;About {t}&lt;/p&gt;"} for i, (t, place) in enumerate(openings)]
    _mock(monkeypatch, lambda request: httpx.Response(200, json={"name": "Acme", "jobs": jobs}))
    made, real = [], base.html_to_text
    monkeypatch.setattr(base, "html_to_text", lambda html: made.append(html) or real(html))
    assert client.post("/api/jobs/refresh?wait=true", headers=me[0]).status_code == 200
    stored = db.scalars(select(JobPosting)).all()
    assert [(p.title, p.description) for p in stored] == [("Software Engineer", "About Software Engineer")]
    assert made == ["<p>About Software Engineer</p>", "<p>About Senior Director, Engineering</p>"]  # each once


def test_a_listing_with_only_a_few_words_still_gets_its_full_text():
    """MakeMyTrip's list carries a department and years, and the text on a page of its own, which was never fetched."""
    raw = S.RawPosting("site:makemytrip", "SDE", "MakeMyTrip", description="Technology\n2-5 years",
                       details=lambda: {"description": "Technology\n2-5 years\n\nBuild the booking flow."})
    read_descriptions([raw], lambda raw: (), 2, quiet)
    assert raw.description.endswith("Build the booking flow.")
