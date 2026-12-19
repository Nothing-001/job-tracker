# Job Tracker: notes for Claude Code

Kush's personal job-search app. `README.md` is the full manual (setup, features, layout, security). This file is what
to know before changing anything, and where the work stood when it moved to Claude Code (19 Dec 2026).

## How it's set up

- **The live app is this folder** on Kush's Windows laptop, `C:\Users\kushg\Documents\job-tracker`: a FastAPI +
  SQLAlchemy backend in `backend/` (SQLite at `backend\jobtracker.db`) and a React + Vite + TypeScript site in
  `frontend/`, both served at http://localhost:8000. Tailscale gives it a phone address (the Public/Private link
  scripts).
- **The code is on GitHub** in the private repo `Nothing-001/job-tracker`, branch `main`. Every push runs
  `.github/workflows/ci.yml`: ruff, mypy, pytest on SQLite and again on Postgres 17 (with Chromium for the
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

- **Secrets:** never open, print or rewrite `backend\.env`. Never overwrite or delete `backend\.env`,
  `backend\.venv`, `backend\jobtracker.db*`, `backend\data\` or `frontend\node_modules`. `.env`, `*.db` and `data/`
  never go to git (`.gitignore` covers them). `.claude/settings.json` stops Claude Code's file tools from reading or
  editing any `.env`.
- **Database:** the app migrates it on start (Alembic, after a checked copy). Don't write to `jobtracker.db` by hand
  unless Kush asks, and copy it first. To look at data, read a copy from `backend\data\backups`.
- **Job sites:** respect robots.txt and each site's terms. No LinkedIn, Naukri, Indeed or Glassdoor scraping or
  automation (`NO_FETCH` in `backend/app/services/sources/base.py`). Never try to get past a CAPTCHA, Cloudflare or
  any other bot check. Never submit an application automatically.
- **Email** goes out only when Kush presses Send. Never collect people's addresses.
- **AI:** screening answers come only from the saved profile. Claude Code AI is for the owner account only.
- **Scripts** in this folder (`Restart Job Tracker.cmd` and the rest) are Kush's to double-click. After a change the
  running app needs, ask him to run `Restart Job Tracker.cmd`: it stops the app, installs new packages, rebuilds the
  website if its files changed, copies and migrates the database, and starts it again.
- **Commits:** author `Kush <Nothing-001@users.noreply.github.com>`.

## Commands (PowerShell)

In Git Bash, use forward slashes (`.venv/Scripts/python`). From `backend`:

- Tests: `.venv\Scripts\python -m pytest -q` (each test gets a throwaway database; about a minute)
- Lint and types: `.venv\Scripts\python -m ruff check .` and `.venv\Scripts\python -m mypy`
- On Postgres: set `TEST_DATABASE_URL` to an empty database, e.g.
  `postgresql+psycopg://user:pass@localhost:5432/jobtracker_test` (CI always does)
- One source: `.venv\Scripts\python -m app.check_sources`; the AI chain: `.venv\Scripts\python -m app.check_ai`
- The app's log: `backend\data\logs\api.log`

From `frontend`: `npm run lint`, `npx tsc -b`, `npm run build`. End-to-end tests: see README.

## Conventions

- **Schema changes** are numbered Alembic migrations in `backend/app/migrations/versions/` (next: `0006`). From
  `backend`: `.venv\Scripts\alembic revision --autogenerate --rev-id 0006 -m "..."`, then read what it wrote and
  test on SQLite and Postgres.
- **Package versions** are pinned in `backend/constraints.txt`. To upgrade one: `pip install -U`, run the tests,
  then `.venv\Scripts\python -m app.deps --freeze`.
- **Tests come with every behaviour change.** Network calls in tests go through `httpx.MockTransport`.
- **Words on screen and in docs:** plain, specific, second person, short sentences.

## How job checks work (the parts that change most)

- A check (`services/discovery.py`) reads every selected source through `services/sources/`, one reader per hiring
  platform. Every request goes through `sources/polite.py`: robots.txt, per-site pacing, a retry and cool-down on
  HTTP 429, and bot-check detection (`BotCheck`: that one site waits 6 hours, and it doesn't pause the other
  companies on its Workday servers).
- Taken-down jobs (`services/closing.py`) close only when separate signals agree. Full boards (Greenhouse, Lever,
  Radancy): missing twice and the job's own page or API says "not found". Ashby and Workable: missing 3 times.
  Searched sites (Workday, Oracle, Eightfold, SmartRecruiters): missing twice, then "not found" on 2 different days.
  Himalayas and imported links are looked up on a timer. A site that can't be read gets its jobs looked up once
  they've gone unseen for 3 days. Brakes: a listing under half its last size, or a check that would close over half
  of a source's jobs, closes nothing. A closed job is looked up again 2 days later. Per-job lookups live in
  `sources/lookup.py`; title searches for LinkedIn alert jobs (to find the same job on the company's own site) in
  `sources/find.py`.
- AI (`llm.py`): the Claude Code CLI on this laptop (`claude -p`, Kush's login), then Groq, then Cloudflare Workers
  AI.

## Where things stood on 19 Dec 2026

1. **Most Workday sites, and Himalayas, refuse the app.** Since 8 Dec most checks have failed on most of the 66
   Workday sites (often 50 to 60 of them). Between 12 and 19 Dec `api.log` has 236 "answered with a bot check" lines
   from 58 sites, and 11 real rate limits. That's a Cloudflare challenge, so the app rightly skips it. A challenge
   page gave the laptop's address as 104.28.217.150, a Cloudflare address, which suggests Cloudflare WARP. Next
   step: Kush runs a check with WARP off. If Workday reads then, keep WARP off during checks. If not, use Workday's
   own job-alert emails: the Gmail sync already takes `myworkdayjobs.com` job links from alert emails.
2. **Connecting a Gmail account works only at http://localhost:8000.** Google sends the browser back only to the
   registered `GOOGLE_REDIRECT_URI` (`http://localhost:8000/api/gmail/callback`), so `Settings.tsx` refuses
   elsewhere. Syncing inboxes that are already connected works from any address. To allow connecting over the
   public link: register `https://<the .ts.net address>/api/gmail/callback` in Google Cloud, then pick the redirect
   address from the origin the connect started on (`services/gmail.py` `auth_url` and `exchange_code`,
   `routers/gmail.py`, the check in `Settings.tsx`). Form filling stays laptop-only on purpose: its browser window
   opens on the laptop.
3. **The Claude Code login the app uses has expired** (`api.log`: "this login reached its time limit"). Running
   `claude auth login` fixes both Claude Code and the app's AI; `claude auth status --text` shows when a login ends.
   The AI falls back to Groq and Cloudflare meanwhile. The app's AI and Kush's own Claude Code use share his plan's
   limits.
4. **Arm, Synopsys and Coherent** have readers but aren't among Kush's ticked companies. Ask before changing his
   sources. NXP's site sits behind a bot check; Xylem's robots.txt opts out.
5. **Not yet checked on live sites:** "Still open?" for each platform. On 12 Dec, Greenhouse's per-job endpoint
   answered 404 for Elastic job 8462274, which the board was still listing. Confirm Greenhouse's 404 behaviour
   before trusting a lone "not found" there.
6. **Docs outside the repo (Claude Docs, Kush's account):** the user guide
   https://claude.ai/artifact/7iw7dZu6kLpugCvLnRuLPR and the course "Job Tracker engineering, from scratch"
   https://claude.ai/artifact/TxALaHKUy6fYX7b9ZmYvt7. Both describe the app as of 12 Dec.
