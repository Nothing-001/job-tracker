"""A site that answered with a bot check, or rate-limited the app, stays left alone across a restart of the app."""

import time

import pytest

from app.services import sources as S
from app.services.sources import polite

from .conftest import register
from .test_discovery import _prefs, _refresh, boards  # noqa: F401  (the boards fixture)


def _restart():
    S.reset_politeness()  # the app's clocks and in-memory waits start again


def test_a_bot_check_wait_outlasts_a_restart():
    _restart()
    polite._bot_checked_by("jobs.example.com")
    saved = S.wait_snapshot()
    _restart()
    assert not S.polite.resting("jobs.example.com")
    S.load_waits(saved)
    assert S.polite.resting("jobs.example.com")
    with pytest.raises(S.BotCheck):
        polite._check_cooldown("jobs.example.com")
    left = polite._bot_checked["jobs.example.com"] - time.monotonic()
    assert 0.99 * polite.BOT_CHECK_WAIT < left <= polite.BOT_CHECK_WAIT  # the time left, not a fresh wait


def test_a_whole_data_centres_wait_and_a_rate_limit_cool_down_outlast_a_restart():
    _restart()
    for host in ("a", "b", "c"):
        polite._bot_checked_by(f"{host}.wd1.myworkdayjobs.com")
    polite._cool_down("slow.example.com", "120")
    saved = S.wait_snapshot()
    _restart()
    S.load_waits(saved)
    assert S.polite.resting("d.wd1.myworkdayjobs.com")  # never asked: the data centre as a whole is resting
    assert S.polite.resting("slow.example.com")
    assert not S.polite.resting("other.example.com")


def test_a_wait_that_ran_out_while_the_app_was_off_is_not_put_back():
    _restart()
    S.load_waits({"bot_checked": {"old.example.com": time.time() - 5}, "cooldown": {"gone.example.com": 0}})
    assert not S.polite.resting("old.example.com") and not S.polite.resting("gone.example.com")


def test_loading_never_shortens_a_wait_and_never_trusts_a_longer_one_than_the_app_sets():
    _restart()
    polite._bot_checked_by("jobs.example.com")
    S.load_waits({"bot_checked": {"jobs.example.com": time.time() + 60}})  # a shorter saved wait
    assert polite._bot_checked["jobs.example.com"] - time.monotonic() > 0.99 * polite.BOT_CHECK_WAIT
    S.load_waits({"bot_checked": {"far.example.com": time.time() + 10 * 86400}})  # a tampered or buggy file
    assert polite._bot_checked["far.example.com"] - time.monotonic() <= polite.BOT_CHECK_WAIT


@pytest.mark.parametrize("junk", [None, "x", [], {"bot_checked": "x"}, {"bot_checked": {"h": "soon", 3: 1e18}},
                                  {"cooldown": {"h.example.com": True}}, {"nope": {"h.example.com": 9e18}}])
def test_malformed_saved_waits_are_ignored(junk):
    _restart()
    S.load_waits(junk)
    assert not S.polite.resting("h.example.com")


def test_a_check_saves_the_waits_and_the_next_check_after_a_restart_keeps_to_them(client, boards):  # noqa: F811
    h = register(client)
    _prefs(client, h)
    polite._bot_checked_by("careers.example.com")
    _refresh(client, h)
    _restart()
    assert not S.polite.resting("careers.example.com")
    from app.ratelimit import limiter
    limiter.reset()
    _refresh(client, h)  # loads what the first check saved
    assert S.polite.resting("careers.example.com")
