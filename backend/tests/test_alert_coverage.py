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
