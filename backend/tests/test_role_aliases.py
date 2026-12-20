"""A role you list also matches the other names jobs use for it ("SDE 1" for "software engineer")."""

import pytest

from app.models import JobPosting
from app.services import matching
from app.services.matching import ROLE_ALIASES, keyword_scores, role_token_sets
from app.textutil import tokens
from app.user_settings import Preferences

DESCRIPTION = "Build services in Python and Go, run them on Kubernetes, own latency, storage and on-call."


def _score(title: str, roles: list[str]) -> float:
    p = JobPosting(title=title, company="Acme", description=DESCRIPTION, location="Noida", url="https://x/1")
    keyword_scores("Python", Preferences(roles=roles, locations=["Noida"]), [p])
    return p.keyword_score


def test_aliases_add_word_sets_next_to_the_role_as_written():
    sets = role_token_sets(["Software  Engineer"])
    assert set(tokens("software engineer")) in sets
    assert set(tokens("sde")) in sets and set(tokens("software development engineer")) in sets
    assert role_token_sets(["quantum chef"]) == [set(tokens("quantum chef"))]  # no aliases: just itself


@pytest.mark.parametrize(("title", "role"), [
    ("SDE 1", "software engineer"),
    ("Software Developer", "software engineer"),
    ("SWE Intern", "software engineer"),
    ("LLM Engineer", "ai engineer"),
    ("Firmware Engineer", "embedded software engineer"),
    ("ML Engineer", "machine learning engineer"),
])
def test_a_title_in_other_words_gets_the_role_bonus(monkeypatch, title, role):
    with_aliases = _score(title, [role])
    monkeypatch.setattr(matching, "ROLE_ALIASES", {})
    without = _score(title, [role])
    assert with_aliases == pytest.approx(without + 15), title


def test_a_different_role_gets_no_bonus_from_an_alias(monkeypatch):
    with_aliases = _score("SDE 1", ["data scientist"])
    monkeypatch.setattr(matching, "ROLE_ALIASES", {})
    assert _score("SDE 1", ["data scientist"]) == with_aliases


def test_every_alias_is_written_in_lower_case_words():
    for role, aliases in ROLE_ALIASES.items():
        assert role == " ".join(role.lower().split())
        assert all(a == " ".join(a.lower().split()) and tokens(a) for a in aliases), role
