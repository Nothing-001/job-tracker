"""Job sites the app never reads or automates: their terms forbid it, and most need a login.

NO_FETCH and HANDS_OFF are the only lists. The HTTP client every source uses refuses both (sources/polite.py), and so do
imported links, platform detection and still-open lookups. Their jobs reach the app through their job-alert emails (Gmail
sync) or through Google instead.

Form filling treats the two differently. It never opens a NO_FETCH site: they can restrict the account of somebody who
uses such tools. It does open the page of a HANDS_OFF site for you, but reads, fills and presses nothing there: you press
Apply, and it goes on once you've reached the company's own site.

It has no imports on purpose, so the form filler can use it without loading the job sources.
"""

NO_FETCH = ("linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "glassdoor.co.in")

# Job boards (job_boards.py) and sites that list other companies' jobs, whose terms forbid automated tools or couldn't be
# read. What each says is in docs/project-log.md, 28 Dec 2026.
HANDS_OFF = (
    "shine.com", "timesjobs.com", "wellfound.com", "angel.co", "cutshort.io", "instahyre.com", "foundit.in", "monsterindia.com",
    "hirist.tech", "hirist.com", "iimjobs.com", "internshala.com", "unstop.com", "dare2compete.com", "peerlist.io", "apna.co",
    "joblaggayi.in", "iitjobs.com", "xyntara.in", "goodprofile.in", "hiredoor.in", "gravityer.com", "olibr.com",
    "aanasolutions.net", "joinsaarthi.com", "wantjob.in", "mailermen.com", "nexisgrow.com",
)

# The other way round: job blogs whose terms were read that day and don't forbid it. A check reads their pages by itself, a few at a
# time (services/originals.py). Any other page that only lists a job is read when you open the job. Not myinternships.in: its Apply
# buttons lead to the companies' general careers pages.
MAY_READ = (
    "freshershunt.in", "freshersdunia.in", "freshersbridge.in", "talentd.in", "yohire.in", "careergemfreshers.org", "fresheroffcampus.com",
    "thejobcompany.co.in", "careersat.tech",
)

BLOCKED_MESSAGE = (
    "That site doesn't allow automated reading (and usually needs a login). Copy the job description and paste it "
    "as text instead."
)


def _on(host: str | None, sites: tuple[str, ...]) -> bool:
    h = (host or "").lower().rstrip(".")
    return any(h == d or h.endswith("." + d) for d in sites)


def blocked_host(host: str | None) -> bool:
    """True for a NO_FETCH site or any of its subdomains (www.linkedin.com, in.indeed.com)."""
    return _on(host, NO_FETCH)


def hands_off(host: str | None) -> bool:
    """True for a HANDS_OFF site: form filling opens its page and leaves it to you."""
    return _on(host, HANDS_OFF)


def never_read(host: str | None) -> bool:
    """True for a site on either list: the app doesn't read its pages."""
    return blocked_host(host) or hands_off(host)


def may_read(host: str | None) -> bool:
    """True for a job blog that a check may read by itself."""
    return _on(host, MAY_READ)
