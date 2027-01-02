# Job Tracker: notes for Claude Code

Kush's personal job-search app. `README.md` is the full manual (setup, features, layout, security). This file is what
every session needs before changing anything. It's read in full each time, so it stays under 200 lines (a test checks).

## How it's set up

- **The live app is this folder** on Kush's Windows laptop, `C:\Users\kushg\Documents\job-tracker`: a FastAPI +
  SQLAlchemy backend in `backend/` (SQLite at `backend\jobtracker.db`) and a React + Vite + TypeScript site in
  `frontend/`, both served at http://localhost:8000. Tailscale gives it a phone address (the Public/Private link
  scripts).
- **The code is on GitHub** in the private repo `Nothing-001/job-tracker`, branch `main`. Every pull request runs
  `.github/workflows/ci.yml` (a branch without one runs nothing): ruff, mypy, pytest on SQLite and again on Postgres 17 (with
  Chromium for the form-filling tests), the website's lint and build, and the Playwright end-to-end tests. On `main` they run
  only for files that haven't passed in a pull request (`main.yml`), because GitHub's free minutes ran out in December.

## Where the rest is

- **`.claude/rules/`** holds what only some work needs: `backend.md` (the server), `job-checks.md` (finding, sorting and
  closing jobs), `form-filling.md`, `ai.md` (reviews, pay, prompts, models) and `website.md`. Claude Code loads the ones that cover a file
  when you open it with Read, or with `cat` or `grep` alone. After `cd ... &&`, in a pipe or from a script it doesn't:
  a hook then names them once a session, and you read them yourself.
- **`docs/project-log.md`** is what was done and found, by date, and why some sites can't be read. Read it for the history.
- **Outside the repo (Claude Docs, Kush's account):** the user guide
  https://claude.ai/artifact/7iw7dZu6kLpugCvLnRuLPR and the course "Job Tracker engineering, from scratch"
  https://claude.ai/artifact/TxALaHKUy6fYX7b9ZmYvt7. Both were checked against the code on 28 Dec and are up to date with #116.
  "Harness engineering", https://claude.ai/artifact/7JvTDzNQE1qYta41QeEQin, is a page that explains the set-up below.
- **A new lesson goes where it can't be missed.** A command that must never run: `.claude/hooks/guard.mjs`, or a `deny`
  rule in `.claude/settings.json`. Something a program can check: a test or a lint rule. How one part works: the rule file
  for that part. What happened, with its numbers: the project log. Only what every session needs goes here.

## How a change is made

1. **In a worktree** made with the EnterWorktree tool (it goes in `.claude/worktrees/`), so that this folder stays on a
   finished version. Not in the scratchpad: Claude Code doesn't load these notes from there. A worktree has no `.venv`
   of its own: run Python with `C:\Users\kushg\Documents\job-tracker\backend\.venv\Scripts\python`.
2. **The quick checks run by themselves** after your last message (`.claude/hooks/check.mjs`): ruff, mypy, the structure
   tests, and the website's lint and types, for what changed. So don't run those by hand, and don't tell Kush they
   haven't run: he sees whether they passed. If one fails, you hear about it, once, and carry on.
3. **Before a pull request,** `node .claude/hooks/check.mjs --all` runs what CI runs, except Postgres: all the tests, the
   website's build in a folder of its own, and the browser tests. It takes about two minutes.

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
- **His settings and sources** are his to change: suggest, and ask first.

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
- **Won't scrape or automate** LinkedIn, Naukri, Indeed or Glassdoor (`NO_FETCH` in `backend/app/blocked_sites.py`), or any
  site whose terms forbid it (`HANDS_OFF`, in the same place). The HTTP client in `sources/polite.py` refuses both; form filling
  never opens the first, and opens the second for Kush without reading or pressing anything there.
- **Won't submit an application** automatically. Form filling stops before Next and Submit.
- **Won't open, print or rewrite `backend\.env`** (`.claude/settings.json` also blocks it), and won't overwrite or
  delete `backend\.env`, `backend\.venv`, `backend\jobtracker.db*`, `backend\data\` or `frontend\node_modules`.
  `.env`, `*.db` and `data/` stay out of git.

Everything else here, merging included, Claude Code follows as written.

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

**Don't run `npm run build` in this folder while the app is running** (a hook refuses it). The app serves `frontend/dist` straight from
here, so a build shows at once, on top of whatever server code is still loaded. Build somewhere else (`npx vite build
--outDir <folder> --emptyOutDir`) and give the end-to-end tests that folder as `FRONTEND_DIST`. The rest is in the
README (from Git Bash, give `E2E_PYTHON` as a full Windows path; `PW_CHROME` set to Edge saves downloading Chromium).

## Conventions

- **Functions and files stay short.** Ruff fails a function with over 40 statements or a complexity above 14
  (`pyproject.toml`), and oxlint a website file over 300 lines (`.oxlintrc.json`): split it, don't raise the limit.
  A page keeps what's loaded and which tab is open; its parts are in `components/<page>/`. When you split something,
  compare the old and the new on random input (or, for a page, its HTML): that's how the 23 Dec splits were checked.
- **The website's types follow the API.** A call is `get<Round[]>(address)`, or `post`, `put`, `patch` and `del`
  (`frontend/src/api/client.ts`). `tests/test_website_types.py` reads every one and compares the type it expects with what
  the address sends, so change both together.
- **Fix the cause, not the symptom.** The workarounds that had built up were removed on 23 Dec (long source names cut at 60
  characters, a framework error hidden in `main.py`, fallbacks for older Claude Code, older settings and older databases).
  One stays because its cause is in Python itself: `quiet_connection_resets` in `main.py`.
- **Tests come with every behaviour change.** Network calls in tests go through `httpx.MockTransport`.
- **Words on screen and in docs:** plain, specific, second person, short sentences.
