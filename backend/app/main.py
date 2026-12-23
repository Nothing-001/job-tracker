import asyncio
import logging
import re
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import (
    models,  # noqa: F401  (registers tables on Base.metadata)
    webui,
)
from .config import DEV_SECRET, get_settings
from .db import SessionLocal, engine
from .errors import Problem
from .migrate import run_migrations
from .routers import (
    ai,
    analytics,
    applications,
    apply,
    auth,
    calendar,
    gmail,
    jobs,
    notifications,
    outreach,
    overview,
    ranking,
    resumes,
    settings,
)
from .scheduler import scheduler_loop
from .security import is_local
from .services.outreach import recover_interrupted_sends

log = logging.getLogger("uvicorn.error")


def quiet_connection_resets(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """Windows' event loop reports a browser that hung up abruptly (a closed tab, a phone losing signal) as an
    "Exception in callback _ProactorBasePipeTransport._call_connection_lost()" traceback, WinError 10054. Nothing
    is wrong when that happens, so it isn't logged; every other problem goes to the usual handler."""
    exc = context.get("exception")
    if isinstance(exc, (ConnectionResetError, ConnectionAbortedError)) and "_call_connection_lost" in str(
            context.get("message", "")):
        return
    loop.default_exception_handler(context)


@asynccontextmanager
async def lifespan(_: FastAPI):
    asyncio.get_running_loop().set_exception_handler(quiet_connection_resets)
    s = get_settings()
    if s.jwt_secret == DEV_SECRET:
        log.warning("JWT_SECRET is the built-in development value. Set your own in backend/.env before sharing this app.")
    run_migrations(engine)  # bring the database up to date (a copy is made first when there's anything to apply)
    with SessionLocal() as db:
        if n := recover_interrupted_sends(db):
            log.warning("%d email(s) were being sent when the app last stopped; they're marked failed to check", n)
    stop = asyncio.Event()
    task = asyncio.create_task(scheduler_loop(stop)) if s.scheduler_enabled else None
    yield
    stop.set()
    if task:
        try:
            await asyncio.wait_for(task, timeout=5)
        except (TimeoutError, asyncio.CancelledError):
            task.cancel()


_s = get_settings()
app = FastAPI(
    title="Job Tracker API",
    version="0.2.0",
    lifespan=lifespan,
    docs_url="/docs" if _s.docs_enabled else None,
    redoc_url=None,
    openapi_url="/openapi.json" if _s.docs_enabled else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_s.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
# Compress anything over 1 KB (job lists, the website's script), which matters on the phone link.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)


@app.exception_handler(Problem)
def tell_the_problem(_: Request, problem: Problem) -> JSONResponse:
    """What a service refused to do, or couldn't, in the shape of every other error answer."""
    return JSONResponse({"detail": str(problem)}, status_code=problem.status)


_UPLOAD_PATH = re.compile(r"^/api/resumes/\d+/pdf$")
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


class Guard:
    """What every request passes on its way in, and what every answer carries on its way out."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                _set_headers(MutableHeaders(scope=message), scope["path"], message["status"])
            await send(message)

        await (_refusal(Request(scope)) or self.app)(scope, receive, with_headers)


def _refusal(request: Request) -> JSONResponse | None:
    s, path = get_settings(), request.url.path
    if not is_local(request):
        # Through a public link: never with the built-in development secret (anyone could forge a sign-in with
        # it), and no API docs.
        if s.jwt_secret == DEV_SECRET:
            return JSONResponse(
                {"detail": "This Job Tracker still uses the built-in development secret, so it only answers on its own "
                           "computer. Set JWT_SECRET in backend/.env and restart it."},
                status_code=503,
            )
        if path.startswith(_DOCS_PATHS):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
    # Oversized bodies are refused before they're read (uploads get their own, larger limit).
    limit = s.max_upload_bytes + 200_000 if _UPLOAD_PATH.match(path) else s.max_body_bytes
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > limit:
        return JSONResponse({"detail": f"Request too large (limit {limit // 1_000_000} MB)."}, status_code=413)
    return None


def _set_headers(h: MutableHeaders, path: str, status: int) -> None:
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if path.startswith("/api/"):
        h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        h.setdefault("Cache-Control", "no-store")
    elif path.startswith("/assets/") and status == 200:
        # Built files carry a hash of their content in the name, so a browser can keep them for good.
        h["Cache-Control"] = "public, max-age=31536000, immutable"


app.add_middleware(Guard)

for r in (auth, settings, resumes, applications, analytics, ai, gmail, jobs, outreach, apply, calendar, notifications,
          ranking, overview):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    return {"ok": True}


# Last, so every /api route above wins: the website itself, at every other address.
if _s.serve_frontend and (_dist := _s.frontend_dist_path):
    webui.mount(app, _dist)
