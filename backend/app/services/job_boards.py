"""The job boards that reach the app only through their job-alert emails, one row each: the site itself isn't read (its
rules forbid it, or it needs a login). A row gives its alerts a name, tells Gmail sync whose mail to look for, puts it in
the source registry with the reason, and in Set up job alerts.

They're in the order worth setting up their alerts in."""

from dataclasses import dataclass

_TERMS = "Its terms forbid automated collection, so the app doesn't read the site. "
_UNREAD = "No public API, and its terms couldn't be read. "


@dataclass(frozen=True)
class JobBoard:
    id: str  # jobs from its emails have the source "alert:<id>"
    name: str
    domains: tuple[str, ...]  # who its emails come from
    url: str | None = None  # where to switch its alerts on
    rules: str = "No public API."  # the site's own rules, for the registry
    why: str = "No public API. "  # why it isn't read, for the registry ("" when it isn't listed there)


JOB_BOARDS = (
    JobBoard("linkedin", "LinkedIn", ("linkedin.com",), "https://www.linkedin.com/jobs/",
             "No scraping or automation (User Agreement 8.2).",
             _TERMS + "Its job API is only for posting jobs, by approved partners. Jobs from its alerts are matched to the "
             "company's own careers site where possible. "),
    JobBoard("naukri", "Naukri", ("naukri.com",), "https://www.naukri.com/", "No robots or crawling (Info Edge terms).",
             _TERMS + "No public API. "),
    JobBoard("indeed", "Indeed", ("indeed.com",), "https://in.indeed.com/",
             "No scraping; its Publisher API closed to new users.", _TERMS + "No open API. "),
    JobBoard("glassdoor", "Glassdoor", ("glassdoor.com", "glassdoor.co.in"), "https://www.glassdoor.co.in/Job/index.htm",
             "No scraping; its API is closed.", _TERMS + "No open API. "),
    JobBoard("wellfound", "Wellfound (AngelList)", ("wellfound.com", "angel.co"), "https://wellfound.com/jobs",
             "Terms §III: no automated harvesting.",
             _TERMS + "Many of its startups also post on Greenhouse, Lever or Ashby, which the app reads. "),
    JobBoard("cutshort", "Cutshort", ("cutshort.io",), "https://cutshort.io/jobs",
             "Terms §7: no systematic or automated data collection. Its API is for approved customers.", _TERMS),
    JobBoard("instahyre", "Instahyre", ("instahyre.com",), "https://www.instahyre.com/",
             "Its terms page refuses automated readers (403).",
             "Jobs are shown to signed-in candidates, and its terms couldn't be confirmed to allow reading. "),
    JobBoard("foundit", "foundit (Monster)", ("foundit.in", "monsterindia.com"), "https://www.foundit.in/",
             "Refuses automated readers (403).", "Its site refuses the app (HTTP 403). "),
    JobBoard("hirist", "hirist", ("hirist.tech", "hirist.com"), "https://www.hirist.tech/",
             "Info Edge terms: no robots or crawling.", _TERMS),
    JobBoard("iimjobs", "iimjobs", ("iimjobs.com",), "https://www.iimjobs.com/", "Info Edge terms: no robots or crawling.", _TERMS),
    JobBoard("internshala", "Internshala", ("internshala.com",), "https://internshala.com/", why=_UNREAD),
    JobBoard("unstop", "Unstop", ("unstop.com", "dare2compete.com"), "https://unstop.com/jobs", why=_UNREAD),
    JobBoard("peerlist", "Peerlist", ("peerlist.io",), "https://peerlist.io/jobs",
             "Its terms page refuses automated readers (403).", _UNREAD),
    JobBoard("apna", "apna", ("apna.co",), "https://apna.co/"),
    JobBoard("shine", "Shine", ("shine.com",), "https://www.shine.com/", "Its terms forbid robots, scraping and deep links.", _TERMS),
    JobBoard("timesjobs", "TimesJobs", ("timesjobs.com",), "https://www.timesjobs.com/"),
    # Not job boards, but your placement cell and careers sites, whose own emails arrive the same way.
    JobBoard("superset", "Campus placement", ("joinsuperset.com",), why=""),
    JobBoard("amazon", "Amazon Jobs", ("amazon.jobs",), "https://www.amazon.jobs/", why=""),
    JobBoard("workday", "Company careers sites (Workday)", ("myworkday.com", "myworkdayjobs.com"), why=""),
    JobBoard("smartrecruiters", "Company careers sites (SmartRecruiters)", ("smartrecruiters.com",), why=""),
    JobBoard("eightfold", "Company careers sites (Eightfold, e.g. Microsoft)", ("eightfold.ai",), why=""),
)
