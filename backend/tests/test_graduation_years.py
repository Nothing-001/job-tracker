"""The years a job wants people to graduate in, read from its text. A job for other years than yours scores below your
minimum, so a year that means something else must not count."""

import pytest

from app.services import fit


@pytest.mark.parametrize(("text", "said"), [
    # from real descriptions
    ("This role is intended for 2026 and 2025 graduates only.", "2025\u20132026 graduates"),
    ("related field at time of application -Year of Graduation 2028 - Are enrolled", "2028 graduates"),
    ("Eligibility - 2026 pass outs", "2026 graduates"),
    ("candidates who graduated in 2026, have no active academic backlogs", "2026 graduates"),
    ("Qualifications\n2026 graduate in Bachelor's Degree in Computer Science", "2026 graduates"),
    ("This is a University position (Intern) , graduating in 2028 or 2029.", "2028\u20132029 graduates"),
    ("B.E. graduates from the 2026 batch specializing in Electrical", "2026 graduates"),
    ("Must have graduated within the past 12 months, or will be graduating by Spring 2027, with a Master\u2019s degree", "graduates up to 2027"),
    ("Senior Software Engineer (Batch 2027)", "2027 graduates"),
    ("2027 Campus Hire_Engineer_SW", "2027 graduates"),
    ("Software Developer, 2027 Leadership Development Program, ION Group, India", "2027 graduates"),
    ("2026 - 2027: University Hire - Software Engineer - Full time", "2026\u20132027 graduates"),
    # the second year in short: Bain's drive for 2027 stood as "for 2026 graduates" until 1 Jan 2027
    ("Only applicable for the UG Batch of 2026-27 .", "2026\u20132027 graduates"),
    ("Specialist Programmer & DSE Trainee, 2024\u201326 Batch | Up to \u20b921 LPA", "2024\u20132026 graduates"),
    ("obal top-tier business school) graduating in 2027/28", "2027\u20132028 graduates"),
    ("Eligibility: 2026 - 27 pass outs", "2026\u20132027 graduates"),
    # the usual ways to say it
    ("B.Tech / B.E. (2024, 2025 & 2026 batches)", "2024\u20132026 graduates"),
    ("Year of passing: 2025/2026", "2025\u20132026 graduates"),
    ("Only 2026 passouts can apply", "2026 graduates"),
    ("Class of 2026", "2026 graduates"),
    ("2026 University Graduate, Software", "2026 graduates"),
    ("Expected graduation date: May 2028 or later", "graduates from 2028"),
    ("graduating between December 2025 and June 2026", "2025\u20132026 graduates"),
    ("You graduated in 2025 or earlier", "graduates up to 2025"),
    ("graduates of 2026+", "graduates from 2026"),
    ("Software Engineer, University Hires 2027", "2027 graduates"),
    # another number behind the year isn't a second one
    ("Batch 2026 - 25,000 a month", "2026 graduates"),
    ("Batch 2026-30LPA", "2026 graduates"),
    # said twice, it's open to either
    ("For the 2025 batch.\nThe 2027 batch may apply for an internship.", "2025\u20132027 graduates"),
])
def test_the_graduation_years_a_job_asks_for(text, said):
    assert (years := fit.graduation_years(text)) and fit.graduates(*years) == said


@pytest.mark.parametrize("text", [
    "",
    # from real descriptions
    "Software Development Engineer 6 months Internship \u2013 2027 (In-Person)",
    "full-time (40 hours/week) for 24 - 26 consecutive weeks (six months) with start dates between July - December 2027",
    "software engineers with a Computer Science degree who are joining a top-tier MBA program in fall 2027",
    "Job Type: Trainee / Internship Job Posting Date: 2025-08-06",
    "Summer 2027 Intern - Software Engineer",
    "Software Engineer, PhD, Early Career, 2026",
    # others that name no graduates
    "Posted 10 Dec 2026 Graduate Engineer Trainee",
    "Posted in 2026\nGraduate Engineer Trainee",
    "Rated best in class in 2025. Batch processing at scale since 2024.",
    "Our revenue passed 2030 million",
    "By 2030: Development of new programs",
    "2025 and 2026 batches preferred",
    "Internship 2026-27",
])
def test_years_that_ask_for_no_graduates(text):
    assert fit.graduation_years(text) is None
