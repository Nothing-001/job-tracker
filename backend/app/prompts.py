"""Prompts and output schemas for the AI features.

The ground rule in every prompt: work only from what's in the candidate's resume. Rephrasing, reordering and
emphasis are fine; inventing skills, projects, employers or numbers is not. Gaps are reported back to the
user as gaps, never papered over.
"""

import re

from .services.fit import job_excerpt
from .services.pay import AI_FIELDS as PAY_FIELDS
from .services.pay import AI_RULES as PAY_RULES

TRUTH_RULES = """Hard rules:
- Use only facts present in the candidate's resume (and notes they gave). Never invent skills, tools, projects,
  employers, titles, dates, metrics or results.
- You may rephrase, reorder, tighten, and choose which true details to emphasise.
- If a number would strengthen a bullet but isn't in the resume, don't make one up: write a placeholder like
  [X%] and say so in your notes, so the candidate fills in the real figure.
- If the job asks for something the resume doesn't show, list it as a gap. Don't add it.
- Write in plain, specific language. No buzzword stuffing."""

BASE_SYSTEM = (
    "You are an experienced tech recruiter and hiring manager helping a candidate apply for software, data, "
    "ML and embedded roles, mostly in India. You are direct and specific.\n\n" + TRUTH_RULES
)


def _arr(items: dict | str) -> dict:
    return {"type": "array", "items": {"type": items} if isinstance(items, str) else items}


def _obj(props: dict, required: list[str] | None = None) -> dict:
    # additionalProperties:false keeps the schema valid for strict structured-output modes as well.
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


S = {"type": "string"}
I = {"type": "integer"}  # noqa: E741 - I for integer, beside S for string; 0-100; range is enforced when the output is validated (ai_models.py), not in the schema

REVIEW_SCHEMA = _obj(
    {
        "overall_score": I,
        "summary": S,
        "strengths": _arr("string"),
        "issues": _arr(
            _obj(
                {
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "section": S,
                    "problem": S,
                    "fix": S,
                }
            )
        ),
        "bullet_rewrites": _arr(_obj({"original": S, "rewritten": S, "why": S})),
        "missing_sections": _arr("string"),
        "ats_notes": _arr("string"),
    }
)

TAILOR_SCHEMA = _obj(
    {
        "tailored_resume": S,
        "match_score_before": I,
        "match_score_after": I,
        "matched_keywords": _arr("string"),
        "missing_keywords": _arr("string"),
        "changes": _arr(_obj({"section": S, "change": S, "reason": S})),
        "gaps": _arr("string"),
        "placeholders": _arr("string"),
    }
)

COVER_SCHEMA = _obj({"subject": S, "body": S})

ANSWER_SCHEMA = _obj({"answer": S, "notes": S})

PREP_SCHEMA = _obj(
    {
        "pitch": S,
        "focus_topics": _arr(
            _obj({"topic": S, "why": S, "priority": {"type": "string", "enum": ["high", "medium", "low"]}})
        ),
        "likely_questions": _arr(_obj({"round_type": S, "question": S, "what_they_look_for": S})),
        "project_deep_dive": _arr(_obj({"project": S, "question": S, "answer_hint": S})),
        "behavioral": _arr(_obj({"question": S, "story_hint": S})),
        "questions_to_ask": _arr("string"),
    }
)


def block(tag: str, text: str | None) -> str:
    name = tag.split(maxsplit=1)[0]  # "<job id=3>" closes as "</job>"
    return f"<{tag}>\n{(text or '').strip() or '(not provided)'}\n</{name}>"


# Explicit bands keep scores comparable whichever model answers (Claude, or gpt-oss on a free backup).
FIT_BANDS = (
    "Score bands: 90-100 meets every must-have requirement at the right level; 80-89 meets nearly all must-haves "
    "with one minor gap; 60-79 a relevant role with one or two real gaps; 40-59 partly relevant, several gaps or a "
    "different focus; 0-39 a poor fit (another field, more experience than the candidate's level, or most "
    "requirements missing). Use any number in a band, not only round ones. Judge only what the resume shows."
)
RESUME_BANDS = (
    "Score bands: 85-100 ready to send, at most small polish left; 70-84 solid, with a few fixes that would "
    "change outcomes; 50-69 real problems in impact, clarity or relevance; below 50 likely filtered out as it is."
)


def review_prompt(resume: str, target: str | None, jd: str | None) -> str:
    return "\n\n".join(
        [
            "Review this resume and tell the candidate how to improve it.",
            f"Target role type: {target or 'not specified'}",
            block("resume", resume),
            block("job_description", jd) if jd else "",
            "Score it 0-100 for shortlisting odds at a strong product company. " + RESUME_BANDS + " List the most important issues "
            "first, each with a concrete fix. Give up to 8 bullet rewrites, quoting the original bullet exactly. "
            "ats_notes covers formatting or parsing problems an applicant tracking system may have.",
        ]
    )


def tailor_prompt(resume: str, jd: str, company: str, role: str) -> str:
    return "\n\n".join(
        [
            f"Tailor this resume for the {role} role at {company}.",
            block("resume", resume),
            block("job_description", jd),
            "Return the full tailored resume in tailored_resume, in exactly the same format as the input. If it "
            "is LaTeX, keep the preamble, macros and structure intact and change only the text inside them, so "
            "it still compiles. Keep it to the same length (one page if the original is one page).\n"
            "Reorder and reword bullets and the skills list so the most relevant true experience comes first, "
            "and use the job's terminology where the resume already supports it.\n"
            "match_score_before/after: how well the resume matches the job, 0-100. " + FIT_BANDS + " missing_keywords: important "
            "job terms the resume can't honestly claim. gaps: requirements the candidate should address in "
            "prep or a cover letter. placeholders: every [X] placeholder you introduced.",
        ]
    )


def cover_prompt(resume: str, jd: str | None, company: str, role: str, tone: str, max_words: int, name: str) -> str:
    return "\n\n".join(
        [
            f"Write a cover letter / application email from {name} for the {role} role at {company}.",
            f"Tone: {tone}. At most {max_words} words in the body. No generic openers like 'I am writing to "
            "express my interest'. Pick the two or three most relevant true achievements and connect them to "
            "what the job needs.",
            block("resume", resume),
            block("job_description", jd),
        ]
    )


def answer_prompt(resume: str, jd: str | None, company: str, role: str, question: str, max_words: int) -> str:
    return "\n\n".join(
        [
            f"Draft the candidate's answer to this application screening question for {role} at {company}. "
            f"At most {max_words} words, first person, specific. Put anything the candidate must check or fill "
            "in into notes.",
            block("question", question),
            block("resume", resume),
            block("job_description", jd),
        ]
    )


def prep_prompt(
    resume: str, jd: str | None, company: str, role: str, role_type: str, weak_topics: list[str], past_questions: str
) -> str:
    return "\n\n".join(
        [
            f"Build an interview prep sheet for {role} ({role_type}) at {company}.",
            block("resume", resume),
            block("job_description", jd),
            block("topics_the_candidate_struggled_with_in_past_interviews", ", ".join(weak_topics)),
            block("questions_asked_in_earlier_rounds_for_this_application", past_questions),
            "pitch: a 60-second 'tell me about yourself' built from the resume. focus_topics: what to revise, "
            "weighting the job's needs and the candidate's past weak spots. likely_questions: 10-15 across the "
            "round types this company is likely to run. project_deep_dive: hard follow-up questions on the "
            "projects on this resume, with hints drawn only from the resume. behavioral: 5 questions with which "
            "resume experience to use. questions_to_ask: 4 good questions for the interviewer.",
        ]
    )


# ======================================================================= email sync
EMAIL_CATEGORIES = [
    "application_received", "oa_invite", "interview_invite", "rejection", "offer", "job_alert", "recruiter", "other",
]

EMAIL_SYSTEM = (
    "You sort a job seeker's emails. You extract facts that are explicitly in each email; when something isn't "
    "stated (company, role, date, link) you return an empty string rather than guessing."
)

EMAIL_SCHEMA = _obj(
    {
        "emails": _arr(
            _obj(
                {
                    "id": S,
                    "category": {"type": "string", "enum": EMAIL_CATEGORIES},
                    "company": S,
                    "role": S,
                    "event_time": S,
                    "deadline": S,
                    "link": S,
                    "summary": S,
                }
            )
        ),
        "postings": _arr(_obj({"email_id": S, "title": S, "company": S, "location": S, "url": S})),
    }
)


def email_prompt(emails: list[dict], today: str) -> str:
    parts = [
        f"Today is {today}. Classify each email below.",
        "Categories: application_received (confirmation that an application was submitted/received, or the "
        "employer asking for something to keep a submitted application going, such as more information, "
        "documents or a form: say what is needed and by when in the summary, and put the link in link), "
        "oa_invite (online assessment / coding test invitation or reminder), interview_invite (interview "
        "scheduling or invitation), rejection, offer, job_alert (a digest of job openings from a job board), "
        "recruiter (a person reaching out about a role), other (anything else, including newsletters).",
        "company: the hiring company, not the ATS or job board (Greenhouse, Lever, Workday, HackerRank and LinkedIn "
        "are platforms, not employers). event_time: interview date-time if stated (ISO 8601, local time as written). "
        "deadline: assessment deadline if stated (ISO 8601). link: the assessment or scheduling link if present. "
        "summary: one short sentence.",
        "For job_alert emails, also list every distinct job in `postings` with the email_id, title, company, "
        "location and its link.",
    ]
    for e in emails:
        parts.append(
            block(
                f"email id={e['id']}",
                f"From: {e['from']}\nDate: {e['date']}\nSubject: {e['subject']}\n\n{e['body']}\n\nLinks:\n"
                + "\n".join(e.get("links", [])[:25]),
            )
        )
    return "\n\n".join(parts)


# ======================================================================= discovery
MATCH_SCHEMA = _obj(
    {
        "jobs": _arr(
            _obj({"id": S, "score": I, "summary": S, "reasons": _arr("string"), "gaps": _arr("string"), **PAY_FIELDS})
        )
    }
)
PAY_SCHEMA = _obj(dict(PAY_FIELDS))


def reference_text(lines: list[str] | None) -> str:
    """Pay that other postings state, for the AI to calibrate against (services/pay_reference.py)."""
    if not lines:
        return ""
    return "\nPay stated in other postings (real figures, for comparison):\n" + "\n".join(f"- {x}" for x in lines)


def pay_prompt(job: dict, level: str) -> str:
    years = job.get("years")
    header = f"{job['title']} at {job['company']} ({job.get('location') or 'location not stated'})"
    if years is not None:
        header += f"\nStated experience: {years}+ years"
    return "\n\n".join(
        [
            "Fill in the pay fields for this job. " + PAY_RULES,
            block("candidate_level", level),
            block("job", header + reference_text(job.get("reference")) + "\n\n" + (job.get("description") or "")[:2500]),
        ]
    )


def compact(text: str | None) -> str:
    """The same words with less padding: runs of spaces and blank lines (common in text taken from PDFs) cost tokens
    but tell the AI nothing."""
    t = re.sub(r"[ \t\u00a0]+", " ", text or "")
    t = re.sub(r" ?\n ?", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


# How much of each job the matcher reads: the opening, then the requirements section (fit.job_excerpt).
MATCH_EXCERPT, MATCH_EXCERPT_HEAD = 3200, 1200


def match_prompt(resume: str, preferences: str, jobs: list[dict]) -> str:
    parts = [
        "Rate how well each job fits this candidate, 0-100, considering skills, seniority (the candidate's level "
        "is in the preferences), location and role type. " + FIT_BANDS + " 80+ means worth applying today. A job "
        "that asks for more years of experience than the candidate's level scores below 40, with the experience it "
        "asks for as a gap. reasons: up to 3 concrete matches. gaps: up to 3 requirements the resume doesn't show. "
        "summary: one sentence. " + PAY_RULES,
        block("candidate_preferences", preferences),
        block("resume", compact(resume)[:7000]),
    ]
    for j in jobs:
        years = j.get("years")
        header = f"{j['title']} at {j['company']} ({j.get('location') or 'location not stated'})"
        if years is not None:
            header += f"\nStated experience: {years}+ years"
        header += reference_text(j.get("reference"))
        excerpt = job_excerpt(compact(j.get("description")), MATCH_EXCERPT, MATCH_EXCERPT_HEAD)
        parts.append(block(f"job id={j['id']}", f"{header}\n\n{excerpt}"))
    return "\n\n".join(parts)


JD_SCHEMA = _obj({"title": S, "company": S, "location": S, "description": S})


def jd_prompt(page_text: str, url: str | None) -> str:
    return "\n\n".join(
        [
            "Extract the job posting from this page. description: the full job description (responsibilities, "
            "requirements, nice-to-haves), cleaned of navigation and boilerplate, at most ~6000 characters. Use "
            "empty strings for anything not on the page.",
            f"Page URL: {url or '(pasted text)'}",
            block("page", page_text[:20000]),
        ]
    )


# ======================================================================= outreach
OUTREACH_SCHEMA = _obj({"subject": S, "body": S})

OUTREACH_KINDS = {
    "follow_up": "a polite follow-up on an application that hasn't had a response",
    "thank_you": "a short thank-you after an interview",
    "referral_request": "a request for a referral to someone who works at the company",
    "reply": "a reply to the email quoted below",
    "custom": "an email as described in the instructions",
}


def outreach_prompt(kind: str, sender: dict, ctx: dict, instructions: str | None) -> str:
    return "\n\n".join(
        [
            f"Write {OUTREACH_KINDS.get(kind, OUTREACH_KINDS['custom'])}, from {sender.get('name')} to "
            f"{ctx.get('to_name') or 'the recipient'}.",
            "Under 150 words, plain text, no subject-line clichés, no flattery, no made-up facts. Sign off with the "
            "sender's name. If something the email needs isn't known (e.g. the interviewer's name), use [brackets] "
            "so the sender fills it in.",
            block("sender", "\n".join(f"{k}: {v}" for k, v in sender.items() if v)),
            block("context", "\n".join(f"{k}: {v}" for k, v in ctx.items() if v)),
            block("extra_instructions", instructions or ""),
        ]
    )
