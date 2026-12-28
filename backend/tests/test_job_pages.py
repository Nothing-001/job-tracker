"""Whose page a link leads to, and which link on a page leads to the job itself. The pages are made up, in the wordings and
the traps of 73 real ones (28 Dec 2026): on those, 24 links to the company's own posting were found and none was wrong."""

import pytest

from app.blocked_sites import NO_FETCH, hands_off
from app.job_pages import (
    Link,
    is_a_posting,
    is_companys,
    likeness,
    posting_address,
    says_closed,
    takes_applications,
    way_to_posting,
)
from app.services.job_boards import JOB_BOARDS
from app.textutil import html_links

HERE = "https://jobsforfreshers.example/acme-software-engineer-2027/"
ACME = "https://careers.acme.com/en/job/ACME2016168/Software-Engineer-Freshers"


# ------------------------------------------------------------------ whose page it is
@pytest.mark.parametrize(("host", "company"), [
    ("careers.cisco.com", "Cisco"), ("jobs.sw.siemens.com", "Siemens"), ("careers.siemens-healthineers.com", "Siemens Healthineers"),
    ("hcltech.com", "HCL Technologies"), ("tcs.com", "Tata Consultancy Services"), ("careers.bankofamerica.com", "Bank of America"),
    ("orange.jobs", "Orange Business"), ("careers.idfcfirst.bank.in", "IDFC FIRST Bank"), ("exlservice.com", "EXL"),
    ("dhl.com", "DHL INFORMATION SERVICES (INDIA) LLP"), ("logicclutch.ai", "Logic Clutch"), ("metacareers.com", "Meta"),
    ("search.jobs.barclays", "Barclays"), ("apply.deshawindia.com", "D. E. Shaw India"), ("careers.acme.co.in", "Acme"),
])
def test_a_companys_own_site_is_known_by_its_name(host, company):
    assert is_companys(host, company)


@pytest.mark.parametrize(("host", "company"), [
    ("jobsforfreshers.example", "Cisco"), ("careers.idfcfirst.bank.in", "Bank of America"), ("careers.example.com", "Career Point"),
    ("testbook.com", "Test"), ("jobs.example.in", "Jobs India"), ("cisco.jobsforfreshers.example", None), ("", "Cisco"),
    # anybody can put a name before their own, or have a page on somebody's server
    ("cisco.jobsforfreshers.example", "Cisco"), ("cisco.jobs-for-you.co.in", "Cisco"), ("acme.github.io", "Acme"), ("acme.blogspot.com", "Acme"),
    ("freshersdunia.in", "Freshers Dunia"),  # a job blog, though Google names it as the employer
])
def test_another_site_is_not(host, company):
    assert not is_companys(host, company)


def test_hiring_platforms_take_applications_for_anyone():
    for url in ("https://acme.wd5.myworkdayjobs.com/x/job/y_R1", "https://boards.greenhouse.io/acme/jobs/1",
                "https://app.joinsuperset.com/join/#/signup/student?jp=02a9", "https://docs.google.com/forms/d/e/1FA/viewform"):
        assert takes_applications(url, "Whoever"), url
    for url in ("https://docs.google.com/document/d/1", "https://greenhouse.io.example.com/jobs/1", HERE):
        assert not takes_applications(url, "Whoever"), url


def test_every_job_board_is_on_one_of_the_two_lists():
    """A job board the app doesn't read is one that form filling leaves to you, too."""
    for board in JOB_BOARDS:
        for domain in board.domains if board.why else ():
            assert domain in NO_FETCH or hands_off(domain), domain
    assert hands_off("www.shine.com") and not hands_off("moonshine.com") and not hands_off("boards.greenhouse.io")


# ------------------------------------------------------------------ about this job
def test_likeness_sees_through_rewording():
    assert likeness("Software-Engineering-AMTS_JR356580", "Salesforce Software Engineering Job (AMTS) 2027 Batch Freshers", "Salesforce") == 1
    assert likeness("2027 Campus Hire_Associate Engineer_SW", "2027 Campus Hire - Associate Engineer (Software)", "Qualcomm") == 1
    assert likeness("Data Analyst", "Software Engineer") == 0
    assert likeness("Acme careers", "Acme Engineer", "Acme") == 0  # its name is in all of its links


@pytest.mark.parametrize(("url", "one_job"), [
    (ACME, True), ("https://jobs.lever.co/acme/21fbe701-e71b-4f45-b865-a497a62a6482", True),
    ("https://acme.com/careers/jobdetails?id=AIOC-S01664837_en", True), ("https://acme.com/careers/software-engineer-freshers", True),
    ("https://acme.com/jobs/162", True), ("https://docs.google.com/forms/d/e/1FAIpQLSe9Ly_QYddiN0pcu4eclbnG/viewform", True),
    ("https://www.acme.com/in-en/careers/", False), ("https://www.acme.com", False), ("https://acme.com/2026/results", False),
    ("https://about.acme.com/en/jobs/careers_privacy_statement_20814.pdf", False), ("https://app.joinsuperset.com/company/acme/", False),
])
def test_an_address_of_one_job_and_one_of_a_list(url, one_job):
    assert is_a_posting(url, "Software Engineer (Freshers)", "Acme") is one_job


def test_the_postings_own_address_leaves_out_the_form_and_the_tracking():
    workday = "https://acme.wd1.myworkdayjobs.com/acme/job/Noida/Engineer_R99"
    assert posting_address(f"{workday}/apply?utm_campaign=google_jobs_apply&utm_source=x") == workday
    assert posting_address("https://jobs.lever.co/acme/21fbe701/apply?lever-source=blog") == "https://jobs.lever.co/acme/21fbe701"
    superset = "https://app.joinsuperset.com/join/#/signup/student?jp=02a94f8a"
    assert posting_address(superset) == superset
    assert posting_address("https://acme.com/job?id=7&utm_source=x#apply") == "https://acme.com/job?id=7"


# ------------------------------------------------------------------ the link to the job itself
def find(*links, company="Acme", role="Software Engineer (Freshers)"):
    return way_to_posting([Link(*x) if isinstance(x, tuple) else Link(x) for x in links], HERE, company, role)


def test_the_companys_own_posting_is_found_among_everything_else():
    assert find("https://jobsforfreshers.example/other-job/", ("https://t.me/freshers", "Join our channel"), ("https://acme.com", "Acme"),
                ("https://www.amazon.in/bestsellers/123456", "Best sellers"), (ACME, "official Acme careers listing"),
                ("https://www.linkedin.com/jobs/view/4495473496", "Apply")) == ACME


def test_a_link_that_only_says_click_here_is_told_by_the_words_before_it():
    odd = "https://acme.wd5.myworkdayjobs.com/ext/job/XMLNAME-Grad_R-2511149"
    assert find((odd, "Click here", "Apply Link:")) == odd
    assert find((odd, "Photo credit", "")) is None


@pytest.mark.parametrize("links", [
    # two jobs of the company, and nothing says which one this is
    [("https://acme.wd5.myworkdayjobs.com/x/job/Intern_R-1111", "Apply Now"), ("https://acme.wd5.myworkdayjobs.com/x/job/Intern_R-2222", "Apply Now")],
    # an advert, dressed as the way to apply
    [("https://ads.example/jobs?q=Software+Engineer&id=99887766", "Apply on Ads.example")],
    # other companies' jobs, listed beside this one
    [("https://boards.greenhouse.io/globex/jobs/8242597", "Data Analyst"), ("https://initech.keka.com/careers/jobdetails/174899", "HR Intern")],
    # only the way to the careers home page
    [("https://www.acme.com/in-en/careers/", "Visit Careers Portal")],
    # a site the app never opens
    [("https://in.linkedin.com/jobs/view/software-engineer-at-acme-4440743864", "Apply")],
])
def test_no_link_is_better_than_the_wrong_one(links):
    assert find(*links) is None


def test_the_one_that_names_the_job_wins_over_its_neighbours():
    assert find(("https://boards.greenhouse.io/globex/jobs/8242597/data-analyst", "Apply"), (ACME, "Apply"),
                ("https://careers.acme.com/en/job/ACME55555/Payroll-Manager", "Apply")) == ACME


def test_the_words_somebody_searched_for_are_not_the_jobs_title():
    found = find(("https://jobs.acme.com/job/163545/?keyword=software+engineer+freshers", "Apply Link 2"), ("https://jobs.acme.com/job/162", "Apply Link 1"))
    assert found is None  # two different jobs


# ------------------------------------------------------------------ closed
@pytest.mark.parametrize("words", [
    "Sorry, the job you're looking for is not available", "The page you are looking for doesn't exist.", "Sorry, this job has expired",
    "No longer accepting applications", "This position has been filled",
])
def test_a_page_that_says_the_job_is_closed(words):
    assert says_closed("Software Engineer | Acme", words)
    assert not says_closed("Software Engineer | Acme", "We build firmware. " * 100 + words)  # far down, it's about something else


def test_the_words_of_a_link_run_on():
    """The way to a posting was measured with them read like this. In an alert email a link has lines (mail.alert_postings_rules)."""
    assert html_links('<a href="https://a.example/"><h2>Freshers\n portal</h2><p>Apply</p></a>') == [("https://a.example/", "Freshers portalApply", "")]
