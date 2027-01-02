---
paths:
  - "backend/app/{ai_models,check_ai,config,llm,prompts}.py"
  - "backend/app/routers/ai.py"
  - "backend/app/services/{assistant,claims,email_sync,fit,mail,matching,pay,pay_estimates,campus,semantic}.py"
---

# What the AI does

- What the AI reads of a job (`fit.job_excerpt`, `prompts.MATCH_EXCERPT`): 3,200 characters, chosen line by line: the opening, the
  lines that ask for something with the heading above them, then what else fits, without boilerplate. Until 25 Dec it looked for
  known headings, and for 3 in 10 open jobs (4 in 10 of those at 50 or more) found none, so the AI saw only the opening: that's
  why two jobs for other graduation years had 83 and 86. When a review says the posting is "cut off", look here first. To check a
  change, have Claude score random long postings from the excerpt and from the whole text (24 on 25 Dec: 2.9 points apart, before
  6.3). Reviews from an opening are marked `ai_by = 'opening'` (migration 0011) and made again.
- What a review was made for (`JobPosting.ai_basis`, `matching.about_you`, migration 0012, #83): a fingerprint of his resumes,
  roles, places and level. A review with another one is made again, from 20 points under his minimum up. 15 that were at 50 or more
  before his December resume moved 13.6 points on 26 Dec. `resume_text_for` puts the newest resume first: until then the prompt's
  7,000 characters held all of the older one, and the newest lost its skills.
- Pay he'd accept (`Preferences.least_pay`, 6 lakhs by default, `matching.not_for_you`, #83): Kush doesn't trust estimates
  (26 Dec), so only pay with confidence "high" lowers a score (`pay.surely_at_most`): stated in the posting or typed by him, not
  called an estimate and not quoted from AmbitionBox, Glassdoor or Levels.fyi. Never let an estimate decide. Such a job scores 10 at most
  (`CAP_LOW_PAY`, #105: "rate jobs very harshly if job below that pay"), one with another reason 35.
- The other pay in Settings (`Preferences.min_pay`, any by default, #105) is where Discover's Min pay slider starts. It lowers no score, and it goes by
  estimates too, because nearly every pay is one: at 12 lakhs 79 of the 138 jobs on New went, 78 of them by an estimate, so Kush wanted the two apart. What
  Discover opens with is `listing.matches`: the menu and the Board count that, and a notification names what's new in it (`job-checks.md`), the pay first. So a check
  prices jobs without any pay before it makes an estimate again (`estimate_waiting`, #112): else the phone hears of a job whose pay nobody has looked at yet.
- Pay (`services/pay_estimates.py`, #79): every check keeps the rupee pay that engineering jobs in India state, also of jobs
  that don't fit the search (`stated_pay`, `postings.keep_stated_pay`), and an estimate is made beside the 8 figures most
  like the job, or beside what Kush typed himself (`pay.source` "you"). Asked in lakhs a year, 12 jobs a request. A free backup
  is also shown Claude's own estimates of the jobs most like it (`pay.by` says who made one); never show it another backup's,
  and never show Claude any: real figures only. To check a change, hide the stated pay
  of real jobs and compare (24 Dec, 68 jobs: 32% off from memory, 15–18% beside other companies' pay, 6% beside their own).
  Weekday, Glassdoor, LinkedIn and AmbitionBox forbid reading their salary pages by program.
- Campus pay (`services/campus.py`, #111): Kush gave a list of what companies paid on campus from 2019 to 2023. The app reads it from `data/users/1/campus-pay.csv`,
  company by company, never in git and without a student's name (the PDF had them: don't store them anywhere; a company with fewer than 3 offers is left out). It's shown only with that company's own jobs
  for somebody who starts out (`RealFigures.on_campus`), never among `RealFigures.all`, where it would draw every estimate up. An estimate is made again once when the list says something
  its note doesn't have yet (`unseen`), so the note must start with `CampusPay.said`. The caution about support jobs and mass recruiters stands beside each figure (`prompts._job`): said once for
  all, Claude minded it, but the free models put Accenture at campus level. Claude's estimates went from two thirds of campus pay to 85% of it. The backups land 17% from Claude's with the list and 18%
  without (20 jobs): they're shown Claude's estimates of the company's other jobs anyway, and the list helps where there are none (Microsoft: 40 to 64 lakhs, not 12 to 19).
  What a posting states is read once, when it's stored (`pay.parse_pay`). So a better rule needs a migration for the jobs stored before, and for the
  figures in `stated_pay`, which count beside them (0016: ads found through Google lose their dash, "5L7L a year", and only the 7 was read, #102).
  A figure for a place abroad isn't what a job in India pays (`_PayReader._whose`, `_ABROAD`, #115): Squarepoint's "$150,000 if located in New York" stood on a job in Bangalore.
  Its sentence counts, and the heading above it ("United States Salary Range"). Once an ad has named a place abroad, only rupees count, or what it says is for India. That goes for whatever
  can be done from India, "Remote" too, and `pay_of` says which that is. 30 of about 180 such ads with a foreign figure named a place on 2 Jan. A wording that's misread goes into `tests/test_pay.py` first; then run
  the old reader and the new one over every text there is, and read each difference.
  Pay that only a site says that lists the job (`pay.source` "listing") takes an estimate's place and names the site. It's in another listing of the job (#103,
  `same._take_over`) or in the salary field that such a site fills in itself (#108, `postings.pay_of`), which Google for Jobs passes on. It's never certain, because
  it can be a guess: Gartner's own posting said "competitive salary", and a blog ₹5.5 to 6.5 lakhs; jobleads.com had ₹6 to 9 lakhs for a campus hire at Qualcomm,
  whose text names none. If the posting's text bears the field out (`pay.bears_out`), it's the posting's. What the company states later, or Kush types, replaces it
  (`pay.comes_before`), and each listing's figure counts once among the real ones.
  It's no estimate either: "not certain" and "an estimate" are two questions (`pay.surely_at_most`, `pay.is_estimate`, #104).
  A job keeps its `Pay` as it is (`models.PayColumn`), and only `services/pay.py` knows what one means (#107): whether it's certain or an estimate, what takes its
  place, and its words, which the website shows as they come (`PayShown`). Before that, seven modules and the website each read it off `source` and `confidence`, and
  the count under the Min pay slider got it wrong (#104). So a new question about pay becomes a function there. An estimate always says that it's one.
- Review order (`matching.look_at_titles`, `review_candidates`, #79): the AI scores new jobs from their titles alone, 110 a
  request (`title_score`, never shown), and reviews take turns between that order and the keywords'. On 440 reviewed jobs the
  keyword score hardly agreed with the review (rank correlation 0.2, titles 0.55); of the first 40 waiting on 24 Dec, 15
  reached his minimum score instead of 12.
- AI (`llm.py`): the Claude Code CLI on this laptop (`claude -p`, Kush's login), then Groq, then Cloudflare Workers
  AI. **Kush wants results without Claude as close to Claude's as possible (24 Dec)**, so a change to a prompt or a model is
  measured on the backups too, against Claude's stored answers. Each backup has a model for judging jobs (`JUDGING`: Qwen 3.8)
  and one for the rest (gpt-oss-120b), with a free allowance each (Groq, per model: 100 requests and 200,000 tokens a day,
  7,000 to 8,000 a minute; Cloudflare: 10,000 Neurons, back at midnight UTC by its own account, but still refused at 09:03 UTC
  on 25 Dec, so it's asked again every hour). Measured on 72 jobs Claude had scored: Qwen 8.7 points away (rank
  correlation 0.85), gpt-oss 13.5 (0.69), Claude against itself 4.4. On the 36 jobs Qwen was chosen on it was 6.9 away, on 36
  others 10.4: **choose on one set, report another**, and ask Claude again where its stored score is older than the resume.
  Of 60 emails Qwen filed 50 as stored, gpt-oss 34, Claude again 52. Mail that a program wrote (`_CAMPUS_OPENING` in
  `services/mail.py`: placement openings from Superset) is read by rule: Claude had filed 12 of 22 where Discover never sees it.
  What didn't help: Claude's scores of the most similar jobs, asking for the reasons before the score
  (Qwen got too generous: 13.8), past scores as examples for the look at titles, a fixed correction, and a model on the laptop
  that learns from past reviews (0.55 on jobs picked by keywords, but 0.18 on ones picked at random: test on random ones).
  Cloudflare's DeepSeek, GLM-5.3 and Inkling need a paid plan. `ai_by` keeps who reviewed a job, so Claude looks again at a
  backup's (`matching._worth_more`: what a new review is worth beside the one a job has). What a backup writes about Kush goes through `claims.only_true`: Qwen
  quotes the claims his facts don't make and gives the text back without them, and the app refuses an answer that still has one
  it named (gpt-oss named six in a resume and gave it back unchanged, so it isn't the checker). In two resumes, a letter and an
  answer, Claude then found no invented duty left. Replacing only the quoted words in code broke sentences in letters.

- What a form still asks (`form_answers.write`, `prompts.form_prompt`, #97): one request for all of it, an answer and the words that back it
  for each, or nothing. What it says is checked in code (`form_answers._backed`). Of 66 questions about his work on 31 real forms (29 Dec),
  Claude answered 16, all true beside his resume and his facts, and left 45; the checks threw out 5. Long ones go into the form unread, so they were tried
  apart: of 19 from real forms and 19 usual ones ("Why should we hire you?"), 27 went in, each true, and 10 stayed his. Each is read a second time by a request of its own (`second_look_prompt`), after one of 40 came out garbled. That reader has to be told to
  let an incomplete answer pass, or it holds back good ones; try a change to its prompt on bad answers and good ones (it found six of six, three times). The backups' 16 had two that weren't true: of "a recent
  production issue" gpt-oss made his internship, with a feature that was "erratic", and Qwen let it pass. So theirs wait for him to read. To check a change, run real
  questions through both and read every text beside his resume. `test_the_ai_never_sees_where_you_live_or_what_you_are` covers this request, too.

## Moving to a newer Claude model

Anthropic's migration guides (platform.claude.com/docs/en/about-claude/models/migration-guide) decide what a request may
contain. Read the guide for the target model before changing a model id, then check `AnthropicAPILLM` in `llm.py`
against it. For the 5.x models (`current_generation` in `llm.py`) that means: no `temperature`, `top_p` or `top_k`;
no forced `tool_choice` (`auto`, with the prompt asking for the tool); no prefill; no thinking budget or disabling
(thinking is adaptive, `output_config.effort` sets how much: `low` for quick extraction); read content blocks by `type`
(a `thinking` block can come first); allow `max_tokens` for thinking; handle `stop_reason: "refusal"`; and don't ask the
model to write its reasoning in tags. Older ids keep the old request shape. `tests/test_api_model_rules.py` covers both.
The Claude Code route (`claude -p`) uses the aliases `sonnet` and `haiku`, which the installed CLI maps to a model by its
own version: update the CLI (`claude update`) to move it. Model names live in `config.py`, the README and
`backend/.env.example`.
