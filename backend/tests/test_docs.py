"""The README and .env.example against the code: their numbers, their defaults and the list of files. A review on 28 Dec 2026
found a count of employers that was six days old and ten files nobody had listed."""

import re
from pathlib import Path

import pytest

from app.config import Settings
from app.services.catalog import CATALOG

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text(encoding="utf-8")
EXAMPLE = (ROOT / "backend/.env.example").read_text(encoding="utf-8")
LAYOUT = README.split("\n## Project layout\n")[1].split("\n## ")[0]
NO_FEED = [c.name for c in CATALOG if not c.sources]
STAND_INS = {"JWT_SECRET", "DATABASE_URL", "CLAUDE_CODE_BIN"}  # shown with an example, not with the default


def test_the_readme_counts_employers_as_the_catalog_does():
    more, yc = (sum(c.group == group for c in CATALOG) for group in ("more", "yc"))
    for said in (f"A built-in list of {len(CATALOG)} employers", f"{len(CATALOG) - len(NO_FEED)} are read automatically",
                 f"The other {len(NO_FEED)} (", f"({more} of the {len(CATALOG)}, on", f"**Y Combinator startups** ({yc}, none ticked)"):
        assert said in README


@pytest.mark.parametrize("before", [r"The other \d+ \(", r'\(the "No public feed" group in Settings → Companies: '])
def test_companies_named_as_having_no_feed_have_none(before):
    names = re.split(r", | and so on|…", re.search(before + r"([^)]+)\)", README)[1])
    assert [n for n in names if n and not any(company.startswith(n) for company in NO_FEED)] == []


def test_defaults_are_the_apps():
    shown = re.findall(r"^(?:# )?([A-Z][A-Z_]+)=(.+)$", EXAMPLE, re.M) + re.findall(r"`([A-Z_]+)` \((?:default )?(\d+)\)", README)
    assert len(shown) > 40
    defaults = {name: Settings.model_fields[name.lower()].default for name, _ in shown}
    wrong = {name: value for name, value in shown if name not in STAND_INS and defaults[name] is not None
             and value.strip().lower() != str(defaults[name]).lower()}
    assert wrong == {}


def test_the_layout_lists_every_module_and_only_files_that_exist():
    app = ROOT / "backend/app"
    modules = [p for p in app.rglob("*.py") if not p.stem.startswith("__") and "migrations" not in p.parts]
    assert [p.relative_to(app).as_posix() for p in modules if not re.search(rf"\b{p.stem}\b", LAYOUT)] == []
    folders = (app, ROOT / "backend/tests", ROOT / "frontend/src", ROOT / "frontend/public", ROOT / ".claude/hooks")
    there = {p.name for folder in folders for p in folder.rglob("*.*")} | {p.name for p in (*ROOT.glob(".claude/*"), *ROOT.glob("backend/*.py"))}
    assert [name for name in re.findall(r"\b\w+\.(?:py|tsx?|mjs|js|json|css)\b", LAYOUT) if name not in there] == []
