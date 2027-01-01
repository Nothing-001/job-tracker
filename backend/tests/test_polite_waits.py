"""A site that answered with a bot check, or rate-limited the app, is left alone by every program that reads job sites, and
across a restart: the waits are in one file (polite.WAITS_FILE)."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from app import check_sources
from app.services import sources as S
from app.services.sources import polite

BOARD = "boards-api.greenhouse.io"


def _restart():
    S.reset_politeness()  # what's in memory is gone; the file stays


@pytest.fixture()
def asked(monkeypatch) -> list[str]:
    """The sites that got a request (robots.txt included). Each answers with an empty job board."""
    hosts: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(200, json={"jobs": []})

    monkeypatch.setattr(polite, "transport", httpx.MockTransport(answer))
    return hosts


def test_a_bot_check_wait_outlasts_a_restart(asked):
    polite._bot_checked_by("jobs.example.com")
    _restart()
    assert polite.resting("jobs.example.com")
    with polite.client() as c, pytest.raises(S.BotCheck):
        c.get("https://jobs.example.com/openings")  # no check has to run first: the client looks for itself
    assert asked == []
    left = polite._bot_checked["jobs.example.com"] - time.time()
    assert 0.99 * polite.BOT_CHECK_WAIT < left <= polite.BOT_CHECK_WAIT  # the time left, not a fresh wait


def test_a_whole_data_centres_wait_and_a_rate_limit_cool_down_outlast_a_restart():
    for host in ("a", "b", "c"):
        polite._bot_checked_by(f"{host}.wd1.myworkdayjobs.com")
    polite._cool_down("slow.example.com", "120")
    _restart()
    assert polite.resting("d.wd1.myworkdayjobs.com")  # never asked: the data centre as a whole is resting
    assert polite.resting("slow.example.com")
    assert not polite.resting("other.example.com")


def test_a_robots_txt_that_is_asked_for_by_itself_waits_too(asked):
    """The app reads a site's robots.txt before anything else there, and looks at the waits first. A script that asked for the file
    itself got past them: on 1 Jan 2027 Workday had refused, and 150 more of its sites were asked."""
    for host in ("a", "b", "c"):
        polite._bot_checked_by(f"{host}.wd1.myworkdayjobs.com")
    polite._cool_down("slow.example.com", "120")
    with polite.client() as c:
        with pytest.raises(S.BotCheck):
            c.get("https://d.wd1.myworkdayjobs.com/robots.txt")
        with pytest.raises(S.SlowDown):
            c.get("https://slow.example.com/robots.txt")
        assert asked == []
        assert c.get("https://other.example.com/robots.txt").status_code == 200


def _while_waiting(monkeypatch, *events) -> list[float]:
    """Requests to one site are a second apart, and while one waits for its turn the next of these happens. Returns the waits."""
    happens, waits = iter(events), []

    def sleep(seconds: float) -> None:
        waits.append(round(seconds))
        next(happens, lambda: None)()

    monkeypatch.setattr(polite, "WORKDAY_INTERVAL", 1.0)
    monkeypatch.setattr(polite.time, "sleep", sleep)
    return waits


@pytest.mark.parametrize("refused", [["a"], ["b", "c", "d"]], ids=["the site itself", "its data centre"])
def test_a_request_in_the_queue_isnt_sent_once_the_site_has_refused(asked, monkeypatch, refused):
    """It had looked at the waits before it queued. On 1 Jan 2027 six Workday sites were asked again a second or two after a bot check."""
    def refuse() -> None:
        for company in refused:
            polite._bot_checked_by(f"{company}.wd1.myworkdayjobs.com")

    waits = _while_waiting(monkeypatch, refuse)
    with polite.client() as c, pytest.raises(S.BotCheck):
        c.get("https://a.wd1.myworkdayjobs.com/jobs")
    assert asked == ["a.wd1.myworkdayjobs.com"] and waits == [1]  # its robots.txt; the page would have been next


def test_a_robots_txt_in_the_queue_isnt_asked_for_either(asked, monkeypatch):
    waits = _while_waiting(monkeypatch, lambda: polite._bot_checked_by("b.wd1.myworkdayjobs.com"))
    polite._pace("a.wd1.myworkdayjobs.com")
    with pytest.raises(S.BotCheck):
        S.robots_rules("b.wd1.myworkdayjobs.com")
    assert asked == [] and waits == [1]


def test_a_request_in_the_queue_waits_longer_when_the_site_asks_to_slow_down(asked, monkeypatch):
    """Careers.qualcomm.com said it on 1 Jan 2027, and the next in the queue asked a second later."""
    waits = _while_waiting(monkeypatch, lambda: None, lambda: polite._hold("b.wd1.myworkdayjobs.com", 30))
    with polite.client() as c:
        assert c.get("https://a.wd1.myworkdayjobs.com/jobs").status_code == 200
        assert waits == [1]
        c.get("https://a.wd1.myworkdayjobs.com/more")
    assert waits == [1, 2, 30] and asked == ["a.wd1.myworkdayjobs.com"] * 3


def test_check_sources_leaves_alone_what_the_app_leaves_alone(asked, capsys):
    polite._bot_checked_by(BOARD)
    _restart()  # check_sources is a program of its own: it has only the file
    assert check_sources.main(["--source", "greenhouse:acme"]) == 1
    assert asked == [] and "bot check" in capsys.readouterr().out


def test_programs_running_side_by_side_share_their_waits(tmp_path):
    """The app and check_sources, each in a process of its own: neither has to start again to learn of the other's."""
    polite._bot_checked_by("refused-the-app.example.com")
    code = ("from app.services.sources import polite; print(polite.resting('refused-the-app.example.com'), polite.WAITS_FILE); "
            "polite._bot_checked_by('refused-the-tool.example.com')")
    tool = subprocess.run([sys.executable, "-c", code], env={**os.environ, "DATA_DIR": str(tmp_path)}, timeout=60,
                          cwd=Path(__file__).parents[1], capture_output=True, text=True, check=True)
    assert tool.stdout.strip() == f"True {polite.WAITS_FILE}"
    assert polite.resting("refused-the-tool.example.com") and polite.resting("refused-the-app.example.com")
    _restart()
    assert polite.resting("refused-the-app.example.com")  # the other program wrote the file last, and kept this one


def test_a_wait_that_ran_out_while_the_app_was_off_is_over():
    polite.WAITS_FILE.write_text(json.dumps({"bot_checked": {"old.example.com": time.time() - 5}, "cooldown": {"gone.example.com": 0}}))
    assert not polite.resting("old.example.com") and not polite.resting("gone.example.com")
    polite._bot_checked_by("new.example.com")
    assert list(json.loads(polite.WAITS_FILE.read_text())["bot_checked"]) == ["new.example.com"]  # and is dropped from the file


def test_the_file_never_shortens_a_wait_and_is_never_trusted_with_a_longer_one_than_the_app_sets():
    polite._bot_checked_by("jobs.example.com")
    polite.WAITS_FILE.write_text(json.dumps({"bot_checked": {
        "jobs.example.com": time.time() + 60, "far.example.com": time.time() + 10 * 86400}}))
    assert polite.resting("jobs.example.com") and polite.resting("far.example.com")
    assert polite._bot_checked["jobs.example.com"] - time.time() > 0.99 * polite.BOT_CHECK_WAIT
    assert polite._bot_checked["far.example.com"] - time.time() <= polite.BOT_CHECK_WAIT


@pytest.mark.parametrize("junk", ["", "null", "[]", '{"bot_che', '{"bot_checked": "x"}', '{"bot_checked": {"h.example.com": "soon"}}',
                                  '{"cooldown": {"h.example.com": null}}', '{"nope": {"h.example.com": 9e18}}'])
def test_a_damaged_file_is_ignored_and_then_replaced(junk):
    polite.WAITS_FILE.write_text(junk)
    assert not polite.resting("h.example.com")
    polite._bot_checked_by("h.example.com")
    _restart()
    assert polite.resting("h.example.com")


def test_a_wait_still_holds_when_it_cant_be_saved(monkeypatch, tmp_path):
    monkeypatch.setattr(polite, "WAITS_FILE", tmp_path / "no-such-folder" / "site-waits.json")
    polite._cool_down("slow.example.com")
    assert polite.resting("slow.example.com")
