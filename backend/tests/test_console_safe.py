"""The check tools print text from other people's sites, so one odd character must not end a run."""

import io
import sys

from app import check_sources
from app.services import sources as S
from app.services.fetching import SourceResult
from app.textutil import console_safe


def _windows_file_output(monkeypatch):
    """What a tool gets when its output goes to a file on Windows: cp1252, which has no zero-width space."""
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252", newline="\n", write_through=True)
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="\n", write_through=True))
    return raw


def test_without_the_helper_that_character_ends_the_run(monkeypatch):
    _windows_file_output(monkeypatch)
    try:
        print("Engineer\u200b")
    except UnicodeEncodeError:
        return
    raise AssertionError("cp1252 was expected to refuse a zero-width space")


def test_with_it_the_character_prints_as_a_question_mark_and_the_encoding_is_kept(monkeypatch):
    raw = _windows_file_output(monkeypatch)
    console_safe()
    print("Engineer\u200b \u2192 caf\u00e9")
    assert sys.stdout.encoding == "cp1252"
    assert raw.getvalue().decode("cp1252") == "Engineer? ? caf\u00e9\n"


def test_a_stream_that_cannot_be_reconfigured_is_left_alone(monkeypatch):
    monkeypatch.setattr(sys, "stdout", object())
    monkeypatch.setattr(sys, "stderr", object())
    console_safe()


def test_check_sources_survives_an_odd_character_in_a_job_title(monkeypatch):
    raw = _windows_file_output(monkeypatch)

    def fake_fetch_one(src, terms, resolved):
        res = SourceResult(src.token, src.label, None, ok=True, fetched=1)
        return res, [S.RawPosting(source=src.token, external_id="1", url="https://x.test/1", title="Fullstack\u200b Engineer",
                                  company="Acme", location="Noida, India", description=None, india_checked=True)]

    monkeypatch.setattr(check_sources, "fetch_one", fake_fetch_one)
    assert check_sources.main(["--source", "greenhouse:acme"]) == 0
    assert "Fullstack? Engineer" in raw.getvalue().decode("cp1252")
