"""A browser hanging up mid-request is normal, so it shouldn't fill api.log with tracebacks; real errors still should."""

import asyncio
import logging

import pytest
from starlette.requests import Request

from app.main import guard, quiet_connection_resets


def _request(path: str = "/api/jobs") -> Request:
    return Request({"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "root_path": "",
                    "query_string": b"", "headers": [], "scheme": "http", "http_version": "1.1",
                    "client": ("127.0.0.1", 50123), "server": ("127.0.0.1", 8000)})


def test_a_browser_that_left_is_a_note_not_an_error(caplog):
    async def gone(_request):
        raise RuntimeError("No response returned.")  # what Starlette raises when the client hung up first

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        response = asyncio.run(guard(_request(), gone))
    assert response.status_code == 499
    assert "The browser left before GET /api/jobs was answered" in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_other_errors_still_surface():
    async def broken(_request):
        raise RuntimeError("something else went wrong")

    with pytest.raises(RuntimeError, match="something else"):
        asyncio.run(guard(_request(), broken))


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
