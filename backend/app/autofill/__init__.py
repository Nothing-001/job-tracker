"""Fill job application forms in a real browser window, then hand over to you to review and submit.

planner.py decides what goes where (pure logic); runner.py drives the browser with Playwright. Nothing here ever
clicks a submit button.
"""

BLOCKED_HOSTS = ("linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "glassdoor.co.in")


def host_blocked(host: str | None) -> bool:
    h = (host or "").lower()
    return any(h == d or h.endswith("." + d) for d in BLOCKED_HOSTS)
