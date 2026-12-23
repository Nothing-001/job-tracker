"""A search API or feed is one row in registry.BOARDS, and everything else about it comes from that row. What can't
come from it (its switch, its key's setting, the example file, the tests' blank keys) is checked here, so a new row
that forgets one fails with its name."""

from pathlib import Path

import pytest

from app import check_sources
from app.config import Settings, get_settings
from app.services.fetching import PlannedSource, SourceResult, plan_sources
from app.services.registry import BOARDS, GROUPS, REGISTRY
from app.services.source_labels import source_label
from app.user_settings import Preferences

from .conftest import SOURCE_KEYS

KEYED = [b for b in BOARDS if b.keys]


def test_every_source_has_a_switch_and_every_switch_a_source():
    switches = {name.removeprefix("use_") for name in Preferences.model_fields if name.startswith("use_")}
    assert switches == {b.id for b in BOARDS}


def test_every_key_is_a_setting_you_can_look_up():
    example = (Path(__file__).parents[1] / ".env.example").read_text("utf-8")
    for b in KEYED:
        for key in b.keys:
            assert key in Settings.model_fields, f"{b.id}: config.py has no {key}"
            assert f"# {key.upper()}=" in example, f"{b.id}: .env.example doesn't mention {key.upper()}"
            assert key.upper() in b.key_from, f"{b.id}: key_from doesn't say where {key.upper()} goes"


def test_a_real_key_can_never_reach_a_test():
    assert set(SOURCE_KEYS) == {key.upper() for b in KEYED for key in b.keys}


def test_each_row_says_what_the_registry_and_the_job_list_show():
    entries = {e.id: e for e in REGISTRY}
    assert len(entries) == len(REGISTRY)  # nothing is listed twice
    for b in BOARDS:
        assert entries[b.id].method == b.method and entries[b.id].cost == b.cost and b.group in GROUPS
        assert source_label(b.id) == (b.on_jobs or b.name, b.credit)
        assert b.about and (b.key_from or not b.keys)


def test_settings_shows_every_source_that_needs_a_key(client, h, settings):
    def shown():
        return {b["id"]: b for b in client.get("/api/jobs/sources", headers=h).json()["boards"]}

    assert {b.id for b in KEYED} == {i for i, b in shown().items() if not b["configured"]} >= {"apify", "adzuna", "serpapi"}
    assert all(b["key_from"] for b in shown().values() if not b["configured"])  # how to get one
    settings(serpapi_api_key="k", adzuna_app_id="only half of it")
    assert shown()["serpapi"]["configured"] and not shown()["adzuna"]["configured"]
    assert "k" not in [v for b in shown().values() for v in b.values()]


def test_the_sources_tab_shows_every_source_with_its_switch(client, h):
    client.put("/api/settings/preferences", json={"use_hn": False}, headers=h)
    boards = {b["id"]: b for b in client.get("/api/jobs/sources", headers=h).json()["boards"]}
    assert list(boards) == [b.id for b in BOARDS]
    assert boards["hn"]["enabled"] is False and boards["jobicy"]["enabled"] is True
    assert boards["jobicy"]["in_use"] and not boards["hn"]["in_use"] and not boards["serpapi"]["in_use"]  # one without its key
    client.put("/api/settings/preferences", json={"remote_ok": False}, headers=h)
    boards = {b["id"]: b for b in client.get("/api/jobs/sources", headers=h).json()["boards"]}
    assert boards["jobicy"]["enabled"] and not boards["jobicy"]["in_use"]  # it lists remote jobs only
    assert boards["jobicy"]["name"] == "Jobicy (remote jobs)" and boards["jobicy"]["remote_only"]
    assert boards["apify"]["configured"] is False and "APIFY_TOKEN" in boards["apify"]["key_from"]


@pytest.mark.parametrize("with_keys", [False, True])
def test_check_sources_tries_every_source_that_costs_nothing(monkeypatch, settings, capsys, with_keys):
    """It used to have its own list, which was missing five of them."""
    asked: list[str] = []

    def read(src: PlannedSource, terms, resolved):
        asked.append(src.token)
        return SourceResult(src.token, src.label, None, ok=True), []

    monkeypatch.setattr(check_sources, "fetch_one", read)
    settings(**{key: "x" if with_keys else None for b in KEYED for key in b.keys})
    assert check_sources.main(["--boards", "--company", "no-such-company"]) == 0
    assert set(asked) == {b.id for b in BOARDS if not b.paid and (with_keys or not b.keys)}
    said = capsys.readouterr().out
    assert "Apify: company careers sites: " in said  # skipped, with the reason


def test_a_source_is_read_when_its_switch_and_key_are_there(settings):
    settings(**{key: "x" for b in KEYED for key in b.keys})
    for b in BOARDS:
        on, off = Preferences(remote_ok=True, companies=[]), Preferences(remote_ok=True, companies=[], **{f"use_{b.id}": False})
        assert b.id in {p.token for p in plan_sources(on)} and b.id not in {p.token for p in plan_sources(off)}
        assert b.planned(Preferences(remote_ok=False), get_settings()) is not b.remote_only
