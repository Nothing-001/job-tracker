"""The two rules every request the sources make obeys, wherever the request comes from:

* The sites in app/blocked_sites.py (LinkedIn, Naukri, Indeed, Glassdoor) are never fetched. The list is in one place
  and the HTTP client's own hook refuses them, so a new reader or lookup can't forget the check.
* Connections go only to public internet addresses, and to the very address that was checked (no DNS rebinding).
"""

import http.server
import threading

import httpcore
import httpx
import pytest

from app import blocked_sites
from app.blocked_sites import blocked_host
from app.models import JobPosting
from app.services import closing
from app.services import sources as S
from app.services.sources import polite
from app.services.sources.safe import safe_get


def test_blocked_host_covers_subdomains_and_nothing_else():
    for host in ("linkedin.com", "www.linkedin.com", "IN.INDEED.COM", "naukri.com.", "www.glassdoor.co.in"):
        assert blocked_host(host), host
    for host in ("notlinkedin.com", "linkedin.com.example.org", "boards.greenhouse.io", "", None):
        assert not blocked_host(host), host


def test_the_client_itself_refuses_a_blocked_site(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(polite, "transport", httpx.MockTransport(lambda r: seen.append(str(r.url)) or httpx.Response(200)))
    with polite.client() as c, pytest.raises(S.BlockedSite):
        c.get("https://in.indeed.com/viewjob?jk=1")
    assert seen == []  # not even its robots.txt was asked for


def test_every_check_reads_the_one_list(monkeypatch):
    """Adding a site to blocked_sites.NO_FETCH is enough: the client, imported links, platform detection and
    still-open lookups all refuse it."""
    monkeypatch.setattr(blocked_sites, "NO_FETCH", (*blocked_sites.NO_FETCH, "jobs.example.org"))
    monkeypatch.setattr(polite, "transport", httpx.MockTransport(lambda r: httpx.Response(200)))
    url = "https://careers.jobs.example.org/job/1"

    with polite.client() as c, pytest.raises(S.BlockedSite):
        c.get(url)
    with pytest.raises(S.BlockedSite):
        polite.check_host(url)
    with pytest.raises(ValueError, match="can't be read automatically"):
        S.parse_source(url)
    assert closing.where_to_ask(JobPosting(source="manual", url=url)) is None


def test_public_only_connects_to_the_address_it_checked(monkeypatch):
    asked: list[str] = []

    class Inner:
        def connect_tcp(self, host, port, **kw):
            asked.append(host)
            raise httpcore.ConnectError("stop here")

    backend = polite._PublicOnly()
    backend._inner = Inner()  # type: ignore[assignment]
    monkeypatch.setattr(polite, "_resolve", lambda host: ["93.184.216.34", "93.184.216.35"])
    with pytest.raises(httpcore.ConnectError):
        backend.connect_tcp("jobs.example.com", 443)
    assert asked == ["93.184.216.34", "93.184.216.35"]  # the checked addresses, never the name again

    asked.clear()
    monkeypatch.setattr(polite, "_resolve", lambda host: ["93.184.216.34", "10.0.0.7"])
    with pytest.raises(S.DiscoveryError, match="private network"):
        backend.connect_tcp("jobs.example.com", 443)
    assert asked == []


class _Server:
    """A real HTTP server on 127.0.0.1 that counts what reaches it."""

    def __init__(self):
        hits = self.hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append((self.path, self.headers.get("Host")))
                body = b"<html><body><h1>Secret admin page</h1></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def local_server():
    s = _Server()
    yield s
    s.close()


def test_a_rebinding_name_cannot_reach_this_computer(monkeypatch, local_server):
    """The name answers a public address to the check and 127.0.0.1 afterwards (as localhost really does): nothing
    reaches the local server."""
    monkeypatch.setattr(polite, "transport", None)  # the real transport
    answers = iter([["93.184.216.34"]])
    monkeypatch.setattr(polite, "_resolve", lambda host: next(answers, ["127.0.0.1"]))
    with pytest.raises(S.DiscoveryError, match="private network"):
        safe_get(f"http://localhost:{local_server.port}/admin", ("html",))  # the OS resolves this to 127.0.0.1
    assert local_server.hits == []


def test_the_public_transport_sends_the_name_and_reaches_the_checked_address(monkeypatch, local_server):
    """With the address check stubbed to approve 127.0.0.1, a request goes through end to end: it connects to the
    checked address and still sends the site's name in the Host header."""
    monkeypatch.setattr(polite, "transport", None)
    monkeypatch.setattr(polite, "_public_addresses", lambda host: ["127.0.0.1"])
    url, body, _ = safe_get(f"http://jobs.example.test:{local_server.port}/careers/1", ("html",))
    assert b"Secret admin page" in body
    assert ("/careers/1", f"jobs.example.test:{local_server.port}") in local_server.hits


def test_a_timeout_on_one_address_moves_on_to_the_next(monkeypatch):
    """Like the operating system's own connect: a dead first address (often IPv6 on a network without it) is skipped."""
    asked: list[str] = []
    stream = object()

    class Inner:
        def connect_tcp(self, host, port, **kw):
            asked.append(host)
            if host == "2001:db8::1":
                raise httpcore.ConnectTimeout("timed out")
            return stream

    backend = polite._PublicOnly()
    backend._inner = Inner()  # type: ignore[assignment]
    monkeypatch.setattr(polite, "_public_addresses", lambda host: ["2001:db8::1", "93.184.216.34"])
    assert backend.connect_tcp("jobs.example.com", 443) is stream
    assert asked == ["2001:db8::1", "93.184.216.34"]


def test_connecting_gives_up_after_the_connect_limit_not_the_full_wait():
    """A dead site costs a few seconds, not a minute: the connect limit is short and the answer limit stays long."""
    with polite.client() as c:
        assert c.timeout.connect == polite.CONNECT_TIMEOUT < 15
        assert c.timeout.read == polite.READ_TIMEOUT >= 25
