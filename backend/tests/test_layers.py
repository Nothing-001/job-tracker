"""Which part of the app may use which. The services know nothing about requests, so the scheduler, the command-line
tools and the tests can use them as they are, and no route reaches into another. Read from the files' imports, so a new
file is covered as soon as it exists."""

import ast
from pathlib import Path

APP = Path(__file__).parents[1] / "app"
# The web side: the server itself and what only routes use. Everything else stays free of FastAPI.
WEB = {"app.main", "app.webui", "app.access", "app.security", "app.ratelimit",
       "app.check_restore"}  # it opens the restored copy's pages with a test client


def _name(path: Path) -> str:
    parts = path.relative_to(APP.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _imports(path: Path) -> set[str]:
    """Every module a file imports, wherever in the file, by its full name: `from .ai import use_ai` in a route is
    app.routers.ai (and app.routers.ai.use_ai, since the name imported can be a module itself)."""
    package = path.relative_to(APP.parent).parts[:-1]
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else ()
            module = ".".join([*base, *([node.module] if node.module else [])])
            out |= {module} | {f"{module}.{a.name}" for a in node.names}
    return out


MODULES = {_name(p): _imports(p) for p in APP.rglob("*.py") if "migrations" not in p.parts}


def _using(prefix: str, among) -> dict[str, list[str]]:
    """The modules (of `among`) that import something under `prefix`, with what they import."""
    found = {m: sorted(i for i in MODULES[m] if i == prefix or i.startswith(prefix + ".")) for m in among}
    return {m: used for m, used in found.items() if used}


def test_the_files_were_read():
    assert len(MODULES) > 90 and "app.access" in MODULES["app.routers.jobs"]
    assert "app.services.gmail" in MODULES["app.routers.gmail"]  # from ..services import gmail


def test_no_route_reaches_into_another():
    routes = [m for m in MODULES if m.startswith("app.routers.")]
    assert len(routes) >= 13
    assert _using("app.routers", routes) == {}


def test_only_the_server_uses_the_routes():
    assert set(_using("app.routers", MODULES)) == {"app.main"}


def test_the_services_know_nothing_about_requests():
    inside = [m for m in MODULES if m not in WEB and not m.startswith("app.routers")]
    assert _using("fastapi", inside) == {} and _using("starlette", inside) == {}
    # What only the web side may use is off limits to them too, or they'd depend on requests through the back door.
    for web in WEB:
        assert _using(web, [m for m in inside if m.startswith("app.services")]) == {}


def test_the_site_readers_never_touch_the_database():
    readers = [m for m in MODULES if m.startswith("app.services.sources")]
    assert len(readers) > 15
    for off_limits in ("sqlalchemy", "app.db", "app.models"):
        assert _using(off_limits, readers) == {}


def test_the_routes_leave_the_work_to_the_services():
    """A route reads the request and shapes the answer. Asking the AI and starting programs happen in a service, where
    they can be used, and tested, without a request."""
    routes = [m for m in MODULES if m.startswith("app.routers.")]
    for work in ("app.prompts", "app.ai_models", "subprocess", "smtplib"):
        assert _using(work, routes) == {}
