"""A browser hanging up mid-request is normal, so it shouldn't fill api.log with tracebacks; real errors still should."""

import asyncio
import logging

import pytest

from app.main import app, quiet_connection_resets


@pytest.mark.parametrize(("method", "path"), [("GET", "/api/health"), ("GET", "/api/jobs"), ("POST", "/api/auth/register")])
def test_a_browser_that_left_causes_no_error(client, caplog, method, path):
    scope = {"type": "http", "method": method, "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"",
             "headers": [(b"content-type", b"application/json")], "scheme": "http", "http_version": "1.1",
             "client": ("127.0.0.1", 50123), "server": ("127.0.0.1", 8000)}
    sent = []

    async def gone() -> dict:
        return {"type": "http.disconnect"}

    async def send(message) -> None:
        sent.append(message)

    with caplog.at_level(logging.WARNING):
        client.portal.call(app, scope, gone, send)
    assert not caplog.records and sent[0]["type"] == "http.response.start"  # answered, though nobody reads it


def test_refusals_carry_the_security_headers_too(client):
    r = client.post("/api/auth/register", content=b"x" * 2_100_000, headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.headers["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in r.headers["content-security-policy"]


class _Loop:
    def __init__(self):
        self.reported: list[dict] = []

    def default_exception_handler(self, context):
        self.reported.append(context)


def test_windows_connection_resets_are_dropped_and_nothing_else():
    loop = _Loop()
    hung_up = {"message": "Exception in callback _ProactorBasePipeTransport._call_connection_lost()",
               "exception": ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")}
    aborted = {**hung_up, "exception": ConnectionAbortedError(10053, "aborted")}
    elsewhere = {"message": "Exception in callback some_other_callback()", "exception": ConnectionResetError()}
    real = {"message": "Task exception was never retrieved", "exception": ValueError("boom")}
    for context in (hung_up, aborted, elsewhere, real):
        quiet_connection_resets(loop, context)  # type: ignore[arg-type]
    assert loop.reported == [elsewhere, real]


def test_the_app_installs_the_filter_on_start(client):
    # The client fixture starts the app (its lifespan) in a portal thread; check that loop's handler.
    handler = client.portal.call(lambda: asyncio.get_running_loop().get_exception_handler())
    assert handler is quiet_connection_resets
