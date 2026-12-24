from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-secret-change-me-in-production-0123456789"


class Settings(BaseSettings):
    # utf-8-sig: a .env saved by an editor that adds a byte-order mark still reads its first line correctly.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8-sig", extra="ignore")

    # ---------- core ----------
    # SQLite works out of the box; a postgresql+psycopg:// URL works too.
    database_url: str = "sqlite:///./jobtracker.db"
    jwt_secret: str = DEV_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 24 * 7
    # Comma-separated list of allowed frontend origins (the dev server; the built website is same-origin).
    cors_origins: str = "http://localhost:5173"
    # Where the browser lands after connecting Gmail when the page that started it didn't say (the app normally
    # returns you to the address you connected from).
    frontend_url: str = "http://localhost:8000"
    # The API also serves the built website (frontend/dist), so the whole app is one program on port 8000.
    serve_frontend: bool = True
    frontend_dist: str = ""  # a different build folder; empty = frontend/dist next to the backend
    # Uploaded PDFs, autofill payloads and the autofill browser profile live here.
    data_dir: str = "./data"
    # A copy of the database goes to data/backups this often, and the newest BACKUP_KEEP copies are kept
    # (0 turns automatic backups off).
    backup_hours: int = 24
    backup_keep: int = 7
    # The newest copy is also put here, so one lives off the laptop. "auto" = a "Job Tracker backups" folder in
    # your OneDrive folder, when Windows has one; a path = that folder; empty = no second copy.
    backup_mirror_dir: str = "auto"
    # Interactive API docs at /docs, on this computer only (never through a public link). Turn off for a shared
    # deployment.
    docs_enabled: bool = True
    # New accounts after the first one. Off by default: with a public link anyone can reach the sign-up page, and
    # this Job Tracker has one owner. Turn on for a deployment other people use.
    allow_registration: bool = False
    # The account that "owns" this installation: AI over a personal Claude Code login, LaTeX compiling and
    # form autofill run only for it. Defaults to the first account created.
    owner_email: str | None = Field(default=None, validation_alias=AliasChoices("owner_email", "claude_code_owner_email"))

    # ---------- security ----------
    login_attempts_per_minute: int = 10
    ai_requests_per_hour: int = 60
    max_body_bytes: int = 2_000_000
    max_upload_bytes: int = 5_000_000

    # ---------- AI ----------
    # "claude_code" uses your local Claude Code login; "anthropic_api" uses ANTHROPIC_API_KEY.
    llm_provider: str = "claude_code"
    claude_code_bin: str = "claude"
    claude_code_model: str | None = "sonnet"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5-6"
    # The small, fast model for quick extraction work (reading job-alert digests, pulling a job out of a page). Matching
    # jobs to your resume, pay estimates, email sorting and everything you ask for yourself use the model above. Leave
    # empty to use the main model for everything.
    claude_code_light_model: str | None = "haiku"
    anthropic_light_model: str | None = "claude-haiku-5-5"
    llm_timeout_s: int = 300
    # Free AI backups, tried in this order when the main provider hits a usage limit or fails, and the only AI that
    # accounts other than the owner's get in claude_code mode. Each needs its own free key; ones without are skipped.
    # Groq and Cloudflare run the same two models, so answers stay consistent between them: one for judging jobs (reviews,
    # titles, pay), whose scores came closest to Claude's (24 Dec 2026), and one for everything else. OpenRouter's free
    # models change week to week, so it's only used when listed here.
    ai_backups: str = "groq,cloudflare"
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"
    groq_judge_model: str = "qwen/qwen3.8-27b"
    groq_light_model: str | None = None  # None: the same model
    openrouter_api_key: str | None = None
    # OpenRouter's free list changes often; its router picks one, and only providers that don't train on prompts.
    openrouter_model: str = "openrouter/free"
    openrouter_light_model: str | None = None
    cloudflare_account_id: str | None = None
    cloudflare_api_token: str | None = None
    cloudflare_model: str = "@cf/openai/gpt-oss-120b"
    cloudflare_judge_model: str = "@cf/qwen/qwen3.8-27b"
    cloudflare_light_model: str | None = None

    # ---------- Gmail ----------
    # Gmail tokens are encrypted with a key derived from this, or from jwt_secret when it isn't set.
    token_encryption_key: str | None = None
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:8000/api/gmail/callback"
    # How far back the first sync of a newly connected inbox looks.
    gmail_initial_days: int = 45

    # ---------- notifications ----------
    # A contact address push services (Google, Apple, Mozilla) require with each notification: the app's home page.
    push_contact: str = "https://nothing-001.github.io/job-tracker-site/"

    # ---------- job discovery ----------
    adzuna_app_id: str | None = None
    adzuna_app_key: str | None = None
    jooble_api_key: str | None = None  # free key, per country: in.jooble.org/api/about
    jooble_host: str = "jooble.org"
    jsearch_api_key: str | None = None  # openwebninja.com/api/jsearch; the free plan is 200 searches a month, kept track of in data/jsearch-usage.json
    serpapi_api_key: str | None = None  # serpapi.com; the free plan is 250 searches a month, kept track of in data/serpapi-usage.json
    # Apify's "Career Site Job Listing API" actor (fantastic-jobs): jobs from companies' own hiring systems, paid per
    # job. Off without a token; at most apify_monthly_jobs a month, kept track of in data/apify-usage.json.
    apify_token: str | None = None
    apify_monthly_jobs: int = 350  # $4.20 at $0.012 a job, plus about $0.30 in run fees: inside Apify's $5 free credit
    discovery_workers: int = 16  # sources read side by side during a check, at most 3 from one server

    # ---------- background jobs ----------
    scheduler_enabled: bool = True
    gmail_sync_minutes: int = 15
    discovery_hours: int = 12

    # ---------- outreach ----------
    outreach_daily_limit: int = 20

    # ---------- apply assistant ----------
    autofill_enabled: bool = True
    # "msedge" or "chrome" uses a browser already installed; empty uses Playwright's own Chromium
    # (python -m playwright install chromium). Defaults to Edge on Windows.
    autofill_browser_channel: str | None = None
    autofill_headless: bool = False
    # Command used to turn LaTeX into PDF, e.g. "tectonic". Empty = auto-detect tectonic/xelatex/pdflatex.
    latex_compiler: str | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def frontend_dist_path(self) -> Path | None:
        """The built website, if there is one to serve."""
        p = Path(self.frontend_dist).resolve() if self.frontend_dist else Path(__file__).resolve().parents[2] / "frontend" / "dist"
        return p if (p / "index.html").is_file() else None

    @property
    def gmail_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
