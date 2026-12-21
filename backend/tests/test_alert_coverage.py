"""The Sources tab says which job-alert emails have come in, so it's clear which sites still need an alert switched on."""

from .conftest import connect_gmail, gmail_message, register
from .test_efficiency import LINKEDIN_ALERT


def test_sources_tab_shows_which_alerts_have_arrived(client, google):
    h = register(client)
    before = {a["id"]: a for a in client.get("/api/jobs/sources", headers=h).json()["alerts"]}
    assert before["linkedin"]["emails"] == 0 and before["linkedin"]["last_email"] is None and before["naukri"]["jobs"] == 0

    acct = connect_gmail(client, h, google)
    google.messages["alert"] = gmail_message(
        "alert", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "30 new jobs for software engineer in Noida", "Jobs",
        html=LINKEDIN_ALERT,
    )
    client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h)

    after = {a["id"]: a for a in client.get("/api/jobs/sources", headers=h).json()["alerts"]}
    assert after["linkedin"]["emails"] == 1 and after["linkedin"]["jobs"] == 2 and after["linkedin"]["last_email"]
    assert after["naukri"]["emails"] == 0 and after["naukri"]["jobs"] == 0  # no Naukri alert yet


def test_new_employers_are_flagged_for_sixty_days():
    from datetime import date

    from app.services import catalog

    amex = catalog.BY_ID["amex"]
    assert amex.added == "2026-12-21"
    assert catalog.is_new(amex, date(2026, 12, 22)) and catalog.is_new(amex, date(2027, 2, 18))
    assert not catalog.is_new(amex, date(2027, 2, 19))  # 60 days on
    assert not catalog.is_new(catalog.BY_ID["microsoft"], date(2026, 12, 22))  # never marked


def test_sources_list_says_which_employers_are_new(client, monkeypatch):
    from datetime import date as real_date

    from app.services import catalog

    class FixedDate(real_date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 30)

    monkeypatch.setattr(catalog, "date", FixedDate)
    h = register(client)
    companies = {c["id"]: c for c in client.get("/api/jobs/sources", headers=h).json()["companies"]}
    assert companies["amex"]["new"] is True and companies["microsoft"]["new"] is False
