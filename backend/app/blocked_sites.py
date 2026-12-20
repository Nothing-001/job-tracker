"""Job sites the app never reads or automates: their terms forbid it, and most need a login.

This is the one list. The HTTP client every source uses refuses these hosts (sources/polite.py), and so do
imported links, platform detection, still-open lookups and form filling. Their jobs reach the app through their
job-alert emails (Gmail sync) instead.

It has no imports on purpose, so the form filler can use it without loading the job sources.
"""

NO_FETCH = ("linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "glassdoor.co.in")

BLOCKED_MESSAGE = (
    "That site doesn't allow automated reading (and usually needs a login). Copy the job description and paste it "
    "as text instead."
)


def blocked_host(host: str | None) -> bool:
    """True for a NO_FETCH site or any of its subdomains (www.linkedin.com, in.indeed.com)."""
    h = (host or "").lower().rstrip(".")
    return any(h == d or h.endswith("." + d) for d in NO_FETCH)
