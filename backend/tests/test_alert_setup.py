"""The guided job-alert setup: which sites it lists, and that it only opens pages and remembers what you finish."""

from urllib.parse import urlparse

from app import alert_setup as A
from app.services import catalog
from app.services.source_labels import ALERT_PLATFORMS


def test_every_job_board_with_a_page_and_every_unreadable_company_is_listed_once():
    got = A.sites()
    ids = [s.id for s in got]
    assert len(ids) == len(set(ids))
    boards = {s.id for s in got if s.kind == "board"}
    assert boards == {f"board:{pid}" for pid, _, _, url in ALERT_PLATFORMS if url}
    companies = {s.id for s in got if s.kind == "company"}
    unreadable = {f"company:{c.id}" for c in catalog.CATALOG if not c.sources}
    assert companies <= unreadable
    assert {"company:sap", "company:meta", "company:flipkart"} <= companies
    assert not any(c.sources for c in catalog.CATALOG if f"company:{c.id}" in companies)  # none the app reads itself


def test_job_boards_come_first_in_the_order_that_matters_and_every_site_has_steps_and_a_web_address():
    got = A.sites()
    assert [s.id for s in got[:4]] == ["board:linkedin", "board:naukri", "board:indeed", "board:glassdoor"]
    kinds = [s.kind for s in got]
    assert kinds == sorted(kinds, key=lambda k: k != "board")  # all boards before any company
    for s in got:
        assert urlparse(s.url).scheme in ("http", "https") and urlparse(s.url).netloc, s.id
        assert len(s.steps) >= 2 and s.steps[-1] == A.FINISH, s.id


def test_a_company_with_no_careers_link_opens_a_google_search_for_it():
    porter = next(s for s in A.sites() if s.id == "company:porter")
    assert porter.url.startswith("https://www.google.com/search?q=Porter")
    assert "no careers link" in porter.steps[0]


def _go(monkeypatch, tmp_path, answers, redo=False):
    monkeypatch.setattr(A, "progress_file", lambda: tmp_path / "alert-setup.json")
    said, opened, replies = [], [], iter(answers)
    marked = A.run(redo=redo, ask=lambda _prompt: next(replies), show=said.append, open_page=opened.append)
    return marked, opened, said


def test_it_opens_a_page_and_remembers_what_you_mark_done(monkeypatch, tmp_path):
    # LinkedIn: open, done. Naukri: open, skip for now. Indeed: skipped before opening. Glassdoor: stop.
    marked, opened, said = _go(monkeypatch, tmp_path, ["", "d", "", "s", "s", "q"])
    assert marked == 1
    assert opened == ["https://www.linkedin.com/jobs/", "https://www.naukri.com/"]  # only what you asked to open
    assert A.load_done() == {"board:linkedin"}
    assert any("Set alert" in line for line in said)  # LinkedIn's steps were shown


def test_the_next_run_starts_after_what_is_done_and_all_starts_again(monkeypatch, tmp_path):
    _go(monkeypatch, tmp_path, ["", "d", "q"])
    _marked, opened, _ = _go(monkeypatch, tmp_path, ["", "s", "q"])
    assert opened == ["https://www.naukri.com/"]  # LinkedIn is done, so Naukri is first now
    _marked, opened, _ = _go(monkeypatch, tmp_path, ["", "s", "q"], redo=True)
    assert opened == ["https://www.linkedin.com/jobs/"]


def test_a_broken_or_missing_progress_file_just_starts_over(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "progress_file", lambda: tmp_path / "alert-setup.json")
    assert A.load_done() == set()
    (tmp_path / "alert-setup.json").write_text("not json", encoding="utf-8")
    assert A.load_done() == set()
