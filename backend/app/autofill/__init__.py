"""Fill job application forms in a real browser window, then hand over to you to review and submit.

planner.py decides what goes where (pure logic); runner.py drives the browser with Playwright, step by step for forms
in steps. Nothing here ever clicks Next or Submit, or fills a sign-in page.
"""

BLOCKED_HOSTS = ("linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "glassdoor.co.in")


def host_blocked(host: str | None) -> bool:
    h = (host or "").lower()
    return any(h == d or h.endswith("." + d) for d in BLOCKED_HOSTS)
