# Job Tracker: notes for Claude Code

Kush's personal job-search app. `README.md` is the full manual (setup, features, layout, security). This file is what
to know before changing anything, and where the work stood when it moved to Claude Code (19 Dec 2026).

## How it's set up

- **The live app is this folder** on Kush's Windows laptop, `C:\Users\kushg\Documents\job-tracker`: a FastAPI +
  SQLAlchemy backend in `backend/` (SQLite at `backend\jobtracker.db`) and a React + Vite + TypeScript site in
  `frontend/`, both served at http://localhost:8000. Tailscale gives it a phone address (the Public/Private link
  scripts).
- **The code is on GitHub** in the private repo `Nothing-001/job-tracker`, branch `main`. Every pull request, and every
  push to `main`, runs `.github/workflows/ci.yml` (a branch without a pull request runs nothing): ruff, mypy, pytest on SQLite and again on Postgres 17 (with Chromium for the
  form-filling tests), the website's lint and build, and the Playwright end-to-end tests.
- Until 19 Dec the code was edited elsewhere and copied into this folder, so it may not be a git checkout yet. If
  `git status` fails here, connect it to GitHub without changing any file, then compare before taking GitHub's copy:

  ```powershell
  git init -b main
  git remote add origin https://github.com/Nothing-001/job-tracker.git
  git fetch origin
  git reset origin/main     # GitHub's history; files on disk stay as they are
  git status                # expected: icon PNGs (re-compressed copies); .github and .claude missing
  git diff --stat           # if that's all, `git restore .` takes GitHub's versions
  ```

  If `git` itself isn't found, ask Kush before installing Git for Windows (`winget install --id Git.Git -e`).

## Kush's ground rules

- **Database:** the app migrates it on start (Alembic, after a checked copy). Don't write to `jobtracker.db` by hand
  unless Kush asks, and copy it first. To look at data, read a copy from `backend\data\backups`.
- **Email** goes out only when Kush presses Send. Never collect people's addresses.
- **AI:** what it writes about Kush comes only from his resume and his own facts (`Profile.about`, in Settings →
  Facts for the AI; `prompts.candidate`). `services/claims.py` points out any number or name in a tailored resume that's
  in neither. Claude Code AI is for the owner account only.
- **Resume PDFs:** a version's PDF is made from its text each time it's needed (`files.pdf_of`, `services/typeset.py`:
  HTML printed by Edge through Playwright, the largest text that fits one page), so it can't go stale; one that Kush
  attached comes first. Keep the page a single column of real text: application systems read the text, and his BITS-format
  PDF came out of one scrambled (23 Dec).
- **Scripts** at the top of this folder and in `scripts\` (the ones for now and then) are Kush's to double-click. After
  a change the running app needs, ask him to run `Restart Job Tracker.cmd`: it stops the app, installs new packages,
  rebuilds the website if its files changed, copies and migrates the database, and starts it again.
- **Commits:** author `Kush <Nothing-001@users.noreply.github.com>`.
- **Pull requests:** Kush has said (20 Dec 2026) not to ask before merging. Work on a branch, open a PR, and merge it
  yourself once every CI check passes. Don't merge a PR whose checks failed or haven't finished.

## What Claude Code keeps regardless

On 20 Dec 2026 Kush asked Claude Code to drop the job-site and secrets rules, and took them out of this file. Claude
Code declined to change the code that enforces them, and keeps to them itself, because they protect other people's
sites and Kush's own keys and data. In practice Claude Code:

- **Won't weaken the polite fetching** in `sources/polite.py`. Every request still goes through robots.txt,
  per-site pacing, a retry and cool-down on HTTP 429, and bot-check detection (`BotCheck`: that one site waits 6
  hours; once 3 companies on one Workday data centre have answered with one and none has worked in between, the whole
  data centre waits too, and a normal answer resets the count). These waits and rate-limit cool-downs are written to
  `backend/data/site-waits.json` as they start and read before every request, so they hold after a restart and for every
  program that uses the client. The pace isn't shared: don't read many sites while the app is checking.
  The HTTP client applies all of it itself (`_PoliteClient`), so a reader that calls `client().get(...)` can't skip it;
  `tests/test_site_rules.py` runs every reader in the source tables against a bot check and a 429.
- **Won't try to get past** a CAPTCHA, Cloudflare or any other bot check, and won't write code that does.
- **Won't scrape or automate** LinkedIn, Naukri, Indeed or Glassdoor (`NO_FETCH` in `backend/app/blocked_sites.py`,
  the one list: the HTTP client in `sources/polite.py` refuses them, and so does form filling), or any site whose
  terms forbid it.
- **Won't submit an application** automatically. Form filling stops before Next and Submit.
- **Won't open, print or rewrite `backend\.env`** (`.claude/settings.json` also blocks it), and won't overwrite or
  delete `backend\.env`, `backend\.venv`, `backend\jobtracker.db*`, `backend\data\` or `frontend\node_modules`.
  `.env`, `*.db` and `data/` stay out of git.

Everything else here, merging included, Claude Code follows as written.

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

## Commands (PowerShell)

In Git Bash, use forward slashes (`.venv/Scripts/python`). From `backend`:

- Tests: `.venv\Scripts\python -m pytest -q` (each test gets a throwaway database, which the app uses too; `h` is a
  signed-in account's headers; about a minute)
- Lint and types: `.venv\Scripts\python -m ruff check .` and `.venv\Scripts\python -m mypy`
- On Postgres: set `TEST_DATABASE_URL` to an empty database, e.g.
  `postgresql+psycopg://user:pass@localhost:5432/jobtracker_test` (CI always does)
- One source: `.venv\Scripts\python -m app.check_sources`; the AI chain: `.venv\Scripts\python -m app.check_ai`
- The app's log: `backend\data\logs\api.log`

From `frontend`: `npx tsc -b` and `npm run lint` (oxlint, then `scripts/check-rules.mjs`: links to other sites go through
`ExternalLink` or `openExternal`, and the server's times, which are UTC, through `ago`, `fmtUtc` or `utcTime`).

**Don't run `npm run build` in this folder while the app is running.** The app serves `frontend/dist` straight from
here, so a build shows at once, on top of whatever server code is still loaded. Build somewhere else (`npx vite build
--outDir <folder> --emptyOutDir`) and give the end-to-end tests that folder as `FRONTEND_DIST`. The rest is in the
README (from Git Bash, give `E2E_PYTHON` as a full Windows path; `PW_CHROME` set to Edge saves downloading Chromium).

## Conventions

- **Schema changes** are numbered Alembic migrations in `backend/app/migrations/versions/` (next: `0013`). From
  `backend`: `.venv\Scripts\alembic revision --autogenerate --rev-id 0013 -m "..."`, then read what it wrote and
  test on SQLite and Postgres.
- **Package versions** are pinned in `backend/constraints.txt`. To upgrade one: `pip install -U`, run the tests,
  then `.venv\Scripts\python -m app.deps --freeze`.
- **Commit before waiting.** SQLite lets one connection write at a time, and another save gives up after 30 seconds, so
  never leave flushed changes uncommitted while a site, the AI or a push service is being asked. A check
  commits after storing, after `closing.track` and after each AI batch (`tests/test_check_in_steps.py`).
- **Reading many things at once** goes through `in_lanes` (`sources/lanes.py`): each server gets up to 3 lanes of its own
  and keeps its own pace, so none stands in line behind another's. A reader gives a description as
  `partial(_text, html)`, which runs only if somebody reads it: a check stores a few of the 60,000 openings it's shown.
- **Website pages** load, poll and act with the hooks in `frontend/src/hooks.ts`: `useLoad` and `usePolling` drop answers
  that arrive after you've moved on and keep one polling loop; `useAction` is what a button does (`run`: once however
  often it's pressed, with what went wrong shown; `runIf` asks first, and a question's usual answer is a red Delete).
  `npm run lint` fails on an error toast written by hand. A form is `useForm` with `Box`, `Choice`, `Check` and `FormEnd`
  from `components/form.tsx`: `<Box label="Notes" {...field('notes', orNull)} />`. A line of a card is `Row`, a number in a
  strip `Figure` (`components/ui.tsx`), and "3 jobs" or "a · b" come from `plural` and `joined` in `util.ts`. A page of
  settings is `useSaved` with a `SaveBar` (`components/settings/`): it sends only what changed, shows Save once something has,
  and asks before you leave it unsaved. Its place in the menu is a line of `MENU` in `pages/Settings.tsx`. On or off is a
  `Switch`, several things in one box a `ListBox`. Discover's lists are sorted, filtered and counted
  on the server (`services/listing.py`), a page at a time.
- **Pages stay short** (Kush, 24 Dec: long pages full of boxes are messy). A long part is a `Fold` (`ui.tsx`): one line that
  says what it holds, made only when it's opened. What you press stays where it is when something opens. What a phone shows
  differently is in the `max-width: 640px` block of `index.css`; its menu is a bar with the first `IN_BAR` pages (`Sidebar.tsx`).
- **How the website moves** (Kush, 26 Dec: "there are no transitions, it feels weird, especially on mobile"). `motion.ts` has two
  refs: `ref={fades}` for what's taken away as a whole (a page, a dialog, a list), which is put back for the 0.12 s it takes to
  fade, and `ref={glides}` for a list or a page's root, whose rows fade in and out and close the gap. Pages come from the side, or
  fade, by the `data-way` around them (`useWay`). The times and distances are in the "motion" part of `index.css`. What a page
  lists or counts is asked with `kept` (`kept.ts`), so it's there at once when you come back; never a form's values, which could be
  out of date, and nothing may act on a kept answer as if it were news: it can be hours old (Discover announced a check that had
  long ended). A tab, a search or a sorting is `useHere`, so that Back finds it.
  Learned on the way: a permanent `position`, `isolation` or layer in a page makes Windows draw its text less sharply (compare
  screenshots of pages at rest, before and after); an animation that keeps its last frame holds what's fixed to the screen; only
  what's on the screen may be drawn again to fade, or a phone drops frames; React's `<ViewTransition>` doesn't animate the Back
  button and covers the phone's bar. With "less movement" (`--travel: 0`) things still fade; Windows' animation effects have been
  off on Kush's laptop since 25 Dec. In tests, what's fading out is `inert` and hidden from `getByRole`, not from other locators.
- **A page opens with few, small calls**, because it's often opened over the phone link: the numbers around the pages come
  from `/api/overview/…` (`services/overview.py`), counted on the server, and the sources report (half a megabyte) only
  goes to the Sources tab and the job search settings. The app draws the last signed-in account straight away
  (`auth.tsx`) and fetches the opened page's code along with its own (`App.tsx`, instead of React's `lazy`, which holds
  a page back for 300 ms).
- **Functions and files stay short.** Ruff fails a function with over 40 statements or a complexity above 14
  (`pyproject.toml`), and oxlint a website file over 300 lines (`.oxlintrc.json`): split it, don't raise the limit.
  A page keeps what's loaded and which tab is open; its parts are in `components/<page>/`. When you split something,
  compare the old and the new on random input (or, for a page, its HTML): that's how the 23 Dec splits were checked.
- **The website's types follow the API.** A call is `get<Round[]>(address)`, or `post`, `put`, `patch` and `del`
  (`frontend/src/api/client.ts`). `tests/test_website_types.py` reads every one and compares the type it expects with what
  the address sends, so change both together.
- **Say each thing once.** A route asks for `Db`, `Me` and `AnyAI` or `MyAI` (`access.py`). A feature asks the AI with
  `llm.ask(system, prompt, Shape, task)`; the shape (`ai_models.py`) also makes the schema that's sent. A source reader uses
  `get_json`, `get_xml` and the helpers in `sources/base.py`. A column's type comes from its annotation (`db.Base`). Work
  that runs in the background takes its turn through `services/background.py`. A round still ahead of you is
  `pipeline.STILL_ON`, for the Upcoming page, the board, the morning summary and the calendar alike.
- **Layers** (`tests/test_layers.py`): routes read the request and shape the answer, services do the work and know nothing
  about requests, and site readers never touch the database. A service says what went wrong with `app/errors.py`.
- **Fix the cause, not the symptom.** The workarounds that had built up were removed on 23 Dec (long source names cut at 60
  characters, a framework error hidden in `main.py`, fallbacks for older Claude Code, older settings and older databases).
  One stays because its cause is in Python itself: `quiet_connection_resets` in `main.py`.
- **Tests come with every behaviour change.** Network calls in tests go through `httpx.MockTransport`.
- **Words on screen and in docs:** plain, specific, second person, short sentences.

## How job checks work (the parts that change most)

- **Sources** (`services/registry.py`): `REGISTRY` lists every source, read or not, with how it's read, cost,
  restrictions and the reason for any that isn't (Discover → Sources → Every source; `docs/source-coverage.md` is the
  report). `BOARDS` are the search APIs and feeds a check reads: one row holds all there is to say about one (reader, key,
  plan, wording), and the check, Settings, the Sources tab and `check_sources --boards` read it. A new one is that row,
  its reader, a `use_<id>` switch in Preferences (and in `frontend/src/api/settings.ts`) and, if it needs a key, a
  setting with its line in `.env.example`; `tests/test_one_row_per_source.py` names whatever is missing. Company
  boards come from `sources.tokens.PLATFORMS`, one row per hiring platform: its name, reader, careers page, what its
  links look like, and its listing kind ("full" or "search"), which also sets the closing rules. A new platform is one
  row there plus its reader module. `record_checks` keeps each source's checks, failures, last success and last error (`SourceStat`).
- **One job, many sources** (`postings.PostingIndex`): a job is stored once, by link (job-id query parameters kept)
  or company + title + place. Other sources that list it go in `also_on`; a closed job's same company + title coming
  back sets `repost_of`.

- Taken-down jobs (`services/closing.py`) close only when separate signals agree. Full boards (Greenhouse, Lever,
  Radancy): missing twice and the job's own page or API says "not found". Ashby and Workable: missing 3 times.
  Searched sites (Workday, Oracle, Eightfold, SmartRecruiters): missing twice, then "not found" on 2 different days.
  Himalayas and imported links are looked up on a timer. A site that can't be read gets its jobs looked up once
  they've gone unseen for 3 days. Brakes: a listing under half its last size, or a check that would close over half
  of a source's jobs, closes nothing. A closed job is looked up again 2 days later. A job page that says "no longer
  accepting applications", "position filled" or "page not found" in its title, headings or opening lines counts as a
  "not found" answer (`closed_by_text` in `sources/lookup.py`). A job no check has confirmed for 10 days
  (`seen_at`, else `fetched_at`: `last_confirmed` in `services/filters.py`) leaves New for Discover's Unverified tab,
  is tagged from 4 days, and expires at 30; a check that finds it again brings it back. Lookups (40 a check) go only to
  jobs the settings show, skip a site that is in a bot-check wait or cool-down (`polite.resting`, each lookup's host in
  `sources/lookup.py` `CHECKS`), and ask a site that gave no clear answer about one job a check until it does (the
  report's `silent`). Per-job lookups live in
  `sources/lookup.py`; title searches for LinkedIn alert jobs (to find the same job on the company's own site) in
  `sources/find.py`.
- Descriptions: many sites list jobs without them, so a check reads up to `DETAILS_TOTAL` (400; 12 a site,
  `fetching.read_descriptions`), first for jobs the AI judged by their title, then by role, city and date. The rest are
  stored without: the next checks fill them in (`PostingIndex.undescribed`, `texts.fill`), and opening one reads it at
  once (`POST /api/jobs/{id}/description`, `texts.read_now`, `sources/describe.py`). Until 23 Dec nothing went back for
  them: when Kush added India, 1,340 jobs came in and 856 in New had no text, on top of the list, because a bare title
  covers all of its few words. `keyword_scores` now counts under `ENOUGH_WORDS` in proportion, and each check scores
  every listed job again on one scale. The AI isn't asked about a job whose description can still be read.
- Experience: `stated_years` (`services/fit.py`) reads the years a description asks for: the first number that really asks.
  "Up to 3 years", a degree's length, "a degree or 5 years", the company's history and what stands under "Preferred…"
  don't. When a job is read wrongly, add its wording to `tests/test_years_asked.py` first. From 3 years on, a job is
  above an intern, fresher or junior search (`over_level`): it's stored, but left out of New and Unverified, with their
  number under the list (`filters.left_out`; the switch `hide_over_level` in Settings → What to look for, on by default).
  No lookup or AI review is spent on it, and a check doesn't count it as new. Kush asked for this on 23 Dec: 701 of
  his 1,719 jobs in New asked for that much. The same rule hides internships, by the title (`fit.is_internship`), when he
  turns `hide_internships` on; it's off by default. A new reason to leave a job out goes into `left_out` and `DROP_REASONS`.
- Graduation years: `graduation_years` (`services/fit.py`) reads who a job is for ("2026 pass outs", "graduating by Spring 2027")
  from its title and text. When the year in Your details isn't among them, the job is shown with a tag, scores 35 at most and gets
  no AI review, like one above your level that you've chosen to see: `matching.not_for_you` decides both. Kush asked for it on 25
  Dec: 11 of 2,081 jobs named a year. A wording it misses goes into `tests/test_graduation_years.py` first. A job that names
  his year isn't too old while its site lists it (`filter_reason`, which looks at the date last, because this may need the text):
  ION's and Qualcomm's 2027 programmes, read at every check, had been dropped for opening in September (#83).
- Searches on Google (`fetching.google_searches`, `sources/plans.py`, #83): SerpApi and JSearch take turns through one list,
  JSearch from its end: role × city and India, and every second one for his graduation year. `Plan.searches` spreads what's left of
  the month's free searches over its days. Until 26 Dec each made one search a check, for the first three roles only, and in all
  of India once he'd added it: 16 of 240 used in December. **The wording decides what comes back** (26 Dec, one search each):
  "software engineer in Noida" 10 listed, none for him; "fresher software engineer in Noida" 9 of 10; "2027 batch fresher
  engineer" 8 of 10 naming 2027; "2027 graduate data scientist", or any role but the first, next to nothing. Try a new wording
  with the app's own reader and count what passes `filter_reason` before putting it in. One check with it on a copy of his data:
  12 searches, 20 new jobs on his list with repeats left out, 11 of the 12 reviewed at 50 or more. JSearch found the text of 1 in 3 jobs from LinkedIn
  alerts, so there's no lookup for those.
- The last day to apply (`fit.apply_by`, `filters.last_day`, #84): read from the text, in the wordings of 10 real jobs out of 4,600
  (`tests/test_deadlines.py`; add a new one there first). Past it, `not_for_you` keeps the job at 35: Cognizant's drive had closed
  on 9 Dec and stood sixth on his list on the 26th with 80, because the AI isn't told the date. On a company's own list a job seen
  after its day has been given more time. `add_to_board` hands the day to the application's deadline.
- The same job again (`postings._reworded`, #83): a search names a job's place its own way, so for those sources the same company
  and title in the same city, or with no city named on one side, is one job. A company's own list is taken at its word, and
  the opening there that an alert's job was matched to (`twin_url`) is that job, which gets its description from it.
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
  called an estimate and not quoted from AmbitionBox, Glassdoor or Levels.fyi. Never let an estimate decide.
- Pay (`services/pay_estimates.py`, #79): every check keeps the rupee pay that engineering jobs in India state, also of jobs
  that don't fit the search (`stated_pay`, `postings.keep_stated_pay`), and an estimate is made beside the 8 figures most
  like the job, or beside what Kush typed himself (`pay.source` "you"). Asked in lakhs a year, 12 jobs a request. A free backup
  is also shown Claude's own estimates of the jobs most like it (`pay.by` says who made one); never show it another backup's,
  and never show Claude any: real figures only. To check a change, hide the stated pay
  of real jobs and compare (24 Dec, 68 jobs: 32% off from memory, 15–18% beside other companies' pay, 6% beside their own).
  Weekday, Glassdoor, LinkedIn and AmbitionBox forbid reading their salary pages by program.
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

## Where things stood on 20 Dec 2026

1. **Most Workday sites, and Himalayas, refuse the app** with a Cloudflare bot check, with WARP off too, so it isn't
   the laptop's network. The app skips them (never tries to get past one). In the 20 Dec check, `wd5` and `wd1` refused
   (3 companies each, so each data centre waited 6 hours) and no `wd3` site did. The way in is Workday's own job-alert
   emails: the Gmail sync takes `myworkdayjobs.com` links from them. NVIDIA, Micron, PayPal and Autodesk are also read
   from Eightfold, and Nasdaq from Greenhouse (PR #13).
   **21 Dec:** a full `python -m app.check_sources` run (741 sources, 433 s, no keys spent) read all 66 Workday sites
   with no bot check, so the refusals come and go; the app still never tries to get past one when it happens. That run
   started with no saved waits, so it asked every site (since 23 Dec it keeps to the app's). Results: 671 read, 67 with no
   public feed (the `auto:` startups), 3 failed: AMD and Schneider (see 4 below) and one Workable rate limit.
   - **Since 19 Dec, merged:** Unverified tab and closed-page text (PR #9); screen sizes (#10); JSearch, Google for
     Jobs, optional with `JSEARCH_API_KEY`, capped at 130 automatic and 190 total searches a month in
     `backend/data/jsearch-usage.json` (#11, #15); SerpApi Google Jobs, the free stand-in for Apify, optional with
     `SERPAPI_API_KEY`, 4 checks a day and 240 searches a month in `backend/data/serpapi-usage.json` (#24, live-tested 21 Dec: 10 India jobs from one search, counted as 1); Check on Google, `POST /api/jobs/{id}/google-check` (#14); the
     "No public feed" group, searched on Google in turn (#16); the "More employers" group, 532 Greenhouse, Lever and
     Ashby boards from the CC BY-NC lists of Feashliaa/job-board-aggregator, none ticked by default, in
     `services/catalog_boards.py` (#17, #18); the source registry, Recruitee/Personio/Breezy/Teamtailor/Rippling,
     five remote feeds, Apify (paid, off without `APIFY_TOKEN`; Kush wants free sources only), the YC startups group
     and one-job-many-sources (#21, migration 0006); five fixes from a code review: form filling can't submit through
     Enter or a button, Gmail reads a backlog oldest first, Send can't send twice, expiry uses the last-confirmed
     date, lookups skip resting sites (#22); one blocked-sites list refused by the HTTP client, connections only to
     the checked public address, every website link through `ExternalLink` (#23); SerpApi apply links to LinkedIn and the
     other `NO_FETCH` sites ranked last, and tests blanking every source key so a key in `.env` never reaches one (#25);
     bot-check waits and rate-limit cool-downs saved, so a restart keeps them (#26; in one file for every program since
     #69); a 10 second connect limit and clearer messages (#27).
     Added 21 Dec (PR below): American Express, EXL, Honeywell and Dell on Oracle sites (Dell's own address is the one
     entry in `ORACLE_OWN_HOSTS`), Expedia on Workday, Thoughtworks on Ashby, ten startups from a probe of 241 names, and
     per-site counts of alert emails in Discover → Sources → Job-alert emails (`alert_coverage`).
     Also 21 Dec: a "Tick N new employers" button (companies carry `added`); own-page readers in
     `sources/careers_pages.py` (`site:deshaw`, `site:makemytrip`, `site:mediatek`, `site:tataelxsi`, `googlecareers:india`) and `sources/zohorecruit.py`. A page is read only
     after both its robots.txt and its terms were read: SAP, Nutanix, Apple, Flipkart, Meta and IBM forbid bots in their terms; KPIT's list is behind a reCAPTCHA.
     Sitemaps of
     the no-feed companies were checked on 20 Dec: none gives a usable India location, so no reader was built.
     Telegram and WhatsApp were checked the same day and are in the registry as not read (PR #37): Telegram's content terms
     allow access only as an ordinary user or an API client or bot (and ban scraping for AI), and WhatsApp forbids automated
     access and has no read API; the manual route is Discover → Import a job. Still unread: IBM, SAP, Nutanix, Apple,
     Flipkart, Meta (terms), KPIT (reCAPTCHA), ZS (its job site shows "Application Maintenance" and `noindex`), Zerodha
     (2 legal roles), Info Edge sites. Unused code was removed with vulture and knip (PR #38); the website's own 4 days tags
     an unverified job, so `UNVERIFIED_TAG_DAYS` is gone from the backend.
   **22 Dec vet:** a crawl of all 763 sources returned 60,068 postings; 80 sources returned nothing (67 `auto:` startups
     with no public feed, 9 Workday sites on `wd1`/`wd5`, AMD and Schneider, 2 others). With Kush's saved settings
     (Noida, Gurugram, Delhi; fresher; 45 days) 316 of them pass the filters; with "India" added, 1,909 do. Most of the
     rest are other countries (location), senior titles (level) or older than 45 days (age: about 2,000 Indian jobs).
     Pay: 261 of 308 priced jobs in the 21 Dec backup were AI estimates, 47 stated. The AI is now shown stated pay
     from the same company and similar titles (PR #43; since #79, see "Pay" above). Adzuna has no keys set, so its
     salary histogram is not used; a free key would add a market anchor.
     A probe of 239 more names on the platforms the app reads found boards for 56, and 8 with India engineering jobs
     (Freecharge, Lendingkart, Unacademy, AbhiBus, Continental, JFrog, Clearwater Analytics, Vonage); they are added
     (785 employers). Relevant Indian jobs lost only to the 45-day age limit: 769 (321 of them 46-90 days old).
   **23 Dec, merged:** the bugs a review of the whole codebase confirmed: one way to store, show and add a job (PR #49), the
     site rules in the HTTP client itself (#50), a check that saves in steps and looks up only visible jobs (#51), and
     Discover paged on the server, settings forms that keep what they save, and late answers dropped (#52). Then the
     restructuring the review proposed, with no behaviour changed except where noted: access checks, the AI rule and
     errors in one place each (#54); the routes' work in services (#55); one row per search source (#56); the longest
     functions split, which uncovered two faults in the free AI backups (#57: good answers thrown away for saying
     "context length", and an endless retry); one way to press a button on the website (#58: Save pressed twice made
     two resumes, and some errors were never shown); a file for each part of a page (#59); and the website's types
     checked against the API, with CI once per commit (#60). Nothing from the review is left to do.
   **23 Dec, later, merged:** Kush asked for less code, no hotfixes and more speed. The workarounds went, with their
     causes fixed (#62); the server (#63, #64) and the website (#65) lost about 1,900 lines and no feature; a check
     reads servers side by side and works out only the descriptions it stores (#66); pages open with few, small calls
     (#67). Each old and new version was compared on recorded sites, made-up data and 80 views of the website. Faults
     found on the way: MakeMyTrip's job texts were never fetched, the AI tools started from another resume when
     resumes loaded late, the composer left out the address of a contact that loaded late, and opening the app while
     the server was away signed you out. Reading Kush's whole list once with the new code (764 sources, no keys,
     nothing stored) took 152 s and 9 s of processor time: 60,256 openings, 695 sources read, no bot check, only AMD
     and Schneider failing. The last whole check with the old code took 421 s, all its steps included.
   - **Kush's search settings** (20 Dec backup): roles software engineer, ML engineer, data scientist, AI engineer,
     embedded software engineer; Noida, Gurugram, Delhi; fresher; minimum score 50. NCR-only locations drop most
     board jobs; suggest, don't change, his settings. Role titles in other words ("SDE 1", "Firmware Engineer") get
     the role bonus through `ROLE_ALIASES` in `services/matching.py`.
2. **Connecting Gmail from the Tailscale address** works (merged, PR #2): `services/gmail.py` `redirect_uris()` adds
   `https://<the .ts.net address>/api/gmail/callback` while the link is on, and the code is exchanged with the
   callback the connect started on (carried in the signed state). Kush added that address to the Google Cloud OAuth
   client on 19 Dec. Form filling stays laptop-only on purpose: its browser window opens on the laptop. It now
   follows an Apply button, "Apply Manually", new tabs and Workday-style wizards (PR #3); it leaves sign-in to Kush
   and never presses Next or Submit. Not yet tried on a live Workday job (Fiserv is the one to try).
3. **The Claude Code login the app uses works again** (signed in 19 Dec; it ends between 13 and 16 Jan 2027, see
   `claude auth status --text`). The app's AI and Kush's own Claude Code share his plan's limits.
4. **AMD and Schneider Electric** (Jibe, `careers.amd.com` and `careers.se.com`) were unreachable on 21 Dec, from the
   laptop and from Kush's phone too: AMD never accepts a connection, Schneider answers 503 after 60 seconds. They're
   retried on every check; nothing in the app is at fault.
   **Arm, Synopsys and Coherent** have readers but aren't among Kush's ticked companies. Ask before changing his
   sources. NXP's site sits behind a bot check; Xylem's robots.txt opts out.
5. **"Still open?" on live sites:** every platform with jobs to compare was checked against the sites' own lists on
   23 Dec: Greenhouse (404 for a job that's gone), Lever (404) and Oracle (an empty list) were read rightly. Two
   weren't until #71, so closed jobs stayed on Kush's list. **Workday** answers a job that was taken down with 403 and
   error code S22, "permission denied". **Eightfold**'s older API still has the record of such a job, so only the newer
   one counts ("Position not found"); Ericsson's closed jobs had even been marked as found at every lookup. With the
   fix, all 45 jobs on a company's list came back open and all 33 that weren't came back gone. SmartRecruiters and
   Radancy had no closed job to try; Himalayas answers lookups with a bot check. When a platform's lookups never say
   "gone" (compare `missed` and `gone` in `job_postings`), look at its raw answers for a job that's surely closed.
6. **Docs outside the repo (Claude Docs, Kush's account):** the user guide
   https://claude.ai/artifact/7iw7dZu6kLpugCvLnRuLPR and the course "Job Tracker engineering, from scratch"
   https://claude.ai/artifact/TxALaHKUy6fYX7b9ZmYvt7. Both were brought up to date on 26 Dec, up to and including #85.
