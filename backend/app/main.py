import asyncio
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from . import (
    models,  # noqa: F401  (registers tables on Base.metadata)
    webui,
)
from .config import DEV_SECRET, get_settings
from .db import engine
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
    ranking,
    resumes,
    settings,
)
from .scheduler import scheduler_loop
from .security import is_local

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    if s.jwt_secret == DEV_SECRET:
        log.warning("JWT_SECRET is the built-in development value. Set your own in backend/.env before sharing this app.")
    run_migrations(engine)  # bring the database up to date (a copy is made first when there's anything to apply)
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
# Compress anything over 1 KB (job lists, the website's script), which matters on the phone link. Added before the
# guard below, so it sees whole responses (and can leave small ones alone) while the guard still sets headers.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)

_UPLOAD_PATH = re.compile(r"^/api/resumes/\d+/pdf$")
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")

@app.middleware("http")
async def guard(request: Request, call_next):
    s = get_settings()
    if not is_local(request):
        # Through a public link: never with the built-in development secret (anyone could forge a sign-in with
        # it), and no API docs.
        if s.jwt_secret == DEV_SECRET:
            return JSONResponse(
                {"detail": "This Job Tracker still uses the built-in development secret, so it only answers on its own "
                           "computer. Set JWT_SECRET in backend/.env and restart it."},
                status_code=503,
            )
        if request.url.path.startswith(_DOCS_PATHS):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
    # Refuse oversized bodies before they're read (uploads get their own, larger limit).
    limit = s.max_upload_bytes + 200_000 if _UPLOAD_PATH.match(request.url.path) else s.max_body_bytes
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > limit:
        return JSONResponse({"detail": f"Request too large (limit {limit // 1_000_000} MB)."}, status_code=413)
    response = await call_next(request)
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        h.setdefault("Cache-Control", "no-store")
    elif request.url.path.startswith("/assets/") and response.status_code == 200:
        # Built files carry a hash of their content in the name, so a browser can keep them for good.
        h["Cache-Control"] = "public, max-age=31536000, immutable"
    return response



for r in (auth, settings, resumes, applications, analytics, ai, gmail, jobs, outreach, apply, calendar, notifications,
          ranking):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    return {"ok": True}


# Last, so every /api route above wins: the website itself, at every other address.
if _s.serve_frontend and (_dist := _s.frontend_dist_path):
    webui.mount(app, _dist)
