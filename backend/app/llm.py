"""The AI the app asks: a main provider, then free backups.

`claude_code` (default) shells out to the Claude Code CLI in headless mode, so it uses whatever account
you're logged into with `claude`, with no API key. It's for running the app on your own machine, for yourself:
Anthropic's terms don't allow routing other people's requests through a Free/Pro/Max login, so the AI
endpoints only serve the owner account in this mode (see owner.py).

`anthropic_api` calls the Messages API with ANTHROPIC_API_KEY. Use it when other people use your deployment.

Free backups (Groq and Cloudflare Workers AI by default, OpenRouter if listed; each has its own free key in .env) take over in that order
when the main provider hits a usage limit or fails, and are the only AI other accounts get in `claude_code` mode.
A provider that hits a limit rests until its limit resets: Claude Code says when, Groq sends Retry-After, and one that
doesn't say is asked again within the hour.

Features call `LLM.ask` with the shape of the answer they want (ai_models.py) and get it back checked.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ValidationError

from .ai_models import _Out, schema
from .clock import retry_after
from .config import Settings, get_settings
from .errors import NoAnswer

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ how AI calls went (for alerts)
class Outcome(NamedTuple):
    at: float
    provider: str
    ok: bool
    limit: bool
    why: str


ALL_FAILED = "*"  # the provider name recorded when every provider failed
_outcomes: list[Outcome] = []
_outcomes_guard = threading.Lock()


def record_outcome(provider: str, ok: bool, limit: bool = False, why: str = "") -> None:
    with _outcomes_guard:
        _outcomes.append(Outcome(time.monotonic(), provider, ok, limit, why[:300]))
        del _outcomes[:-200]  # the recent ones are all anyone looks at


def outcomes_since(since: float) -> list[Outcome]:
    """AI call results since time.monotonic() was `since`, oldest first."""
    with _outcomes_guard:
        return [o for o in _outcomes if o.at >= since]


class LLMError(NoAnswer):
    pass


class LLMLimitError(LLMError):
    """The provider refused because a usage limit was reached; `until` (epoch seconds) is when to try it again."""

    def __init__(self, message: str, until: float):
        super().__init__(message)
        self.until = until


class LLMTooLargeError(LLMError):
    """The request is bigger than this provider takes (free tiers cap tokens per request); another one may take it."""


# Usage since the app started, per day and task: {"2026-12-08": {"match": {"calls", "in", "out", "secs"}}}.
# The server log has a line per request as well.
USAGE: dict[str, dict[str, dict[str, float]]] = {}
_usage_guard = threading.Lock()


def record_usage(task: str, model: str, tokens_in: int, tokens_out: int, secs: float) -> None:
    with _usage_guard:
        day = USAGE.setdefault(date.today().isoformat(), {})
        t = day.setdefault(task or "other", {"calls": 0, "in": 0, "out": 0, "secs": 0.0})
        t["calls"] += 1
        t["in"] += tokens_in
        t["out"] += tokens_out
        t["secs"] += secs
        for old in sorted(USAGE)[:-7]:  # a week is plenty
            USAGE.pop(old, None)
    log.info("AI %s (%s): %d tokens in, %d out, %.1fs", task or "request", model, tokens_in, tokens_out, secs)


def usage_today() -> str:
    """A one-line summary of today's AI use since the app started (the server log has every request)."""
    day = USAGE.get(date.today().isoformat()) or {}
    calls = sum(int(t["calls"]) for t in day.values())
    if not calls:
        return ""
    tokens = sum(int(t["in"]) + int(t["out"]) for t in day.values())
    parts = ", ".join(f"{task} {int(t['calls'])}" for task, t in sorted(day.items(), key=lambda kv: -kv[1]["calls"]))
    return f"Today: {calls} AI request{'' if calls == 1 else 's'}, about {max(1, round(tokens / 1000))}k tokens ({parts})."


# ------------------------------------------------------------------ the providers
class Reply(NamedTuple):
    out: dict | None  # None: it answered, but not with a JSON object
    tokens_in: int
    tokens_out: int
    model: str | None = None  # what the provider says it used


def _tokens(usage: dict | None, *names: str) -> int:
    """The sum of these counts in a provider's usage report; one it doesn't send counts as 0."""
    return sum(int((usage or {}).get(n) or 0) for n in names)


class Provider:
    """One AI service: whether it can be asked (`status`) and how (`_send`)."""

    name: str
    label: str

    def __init__(self, model: str | None, light_model: str | None, timeout_s: int):
        self.model, self.light_model, self.timeout_s = model, light_model, timeout_s

    def model_for(self, task: str, light: bool = False) -> str:
        return (self.light_model if light else None) or self.model or ""

    def slot(self, task: str) -> str:
        """What a limit on this kind of work is counted for. A free backup counts each of its models apart."""
        return self.name

    def status(self) -> tuple[bool, str]:
        raise NotImplementedError

    def _send(self, system: str, prompt: str, schema: dict, model: str, light: bool) -> Reply:
        raise NotImplementedError

    def complete_json(self, system: str, prompt: str, schema: dict, *, task: str = "", tier: str | None = None) -> dict:
        """An answer matching the schema. `task` names the request in the log; tier="light" asks for the small, fast
        model (reading job-alert digests, pulling a job out of a page), where it does as well as the bigger one for a
        fraction of the usage."""
        light = tier == "light"
        model = self.model_for(task, light)
        started = time.monotonic()
        reply = self._send(system, prompt, schema, model, light)
        record_usage(task, reply.model or f"{self.label} {model}".strip(), reply.tokens_in, reply.tokens_out, time.monotonic() - started)
        if reply.out is None:
            raise LLMError(f"{self.label} didn't answer with valid JSON.")
        return reply.out


def _json_object(text: str) -> dict | None:
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`").removeprefix("json").strip()
    for candidate in (t, t[t.find("{") : t.rfind("}") + 1] if "{" in t else ""):
        try:
            out = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(out, dict):
            return out
    return None


# `claude --version` takes a second or two and the scheduler asks before every sync, so a good answer is kept a while.
STATUS_TTL = 600.0
_status_cache: dict[str, tuple[float, tuple[bool, str]]] = {}


class ClaudeCodeLLM(Provider):
    name, label = "claude_code", "Claude Code"

    def __init__(self, binary: str, model: str | None, timeout_s: int, light_model: str | None = None):
        super().__init__(model, light_model, timeout_s)
        self.binary = binary

    def _path(self) -> str | None:
        # shutil.which resolves claude.exe / claude.cmd on Windows as well.
        return shutil.which(self.binary)

    def status(self) -> tuple[bool, str]:
        path = self._path()
        if not path:
            return False, (
                f"'{self.binary}' was not found on PATH. Install Claude Code, run `claude` once to log in, "
                "or set CLAUDE_CODE_BIN to its full path."
            )
        hit = _status_cache.get(path)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        try:
            out = subprocess.run(
                [path, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, f"Could not run Claude Code: {e}"
        result = (True, f"Claude Code {out.stdout.strip()} found. Your login is checked on the first AI request.")
        _status_cache[path] = (time.monotonic() + STATUS_TTL, result)
        return result

    def _command(self, path: str, schema: dict, system_file: str, model: str) -> list[str]:
        # Everything long or multi-line goes through a file or stdin, never argv: with an npm-installed
        # claude.cmd on Windows, arguments pass through cmd.exe, which cuts them off at a newline.
        cmd = [
            path,
            "-p",
            "Follow the system prompt. The full task and material are in stdin.",
            "--output-format", "json",
            "--json-schema", json.dumps(schema, separators=(",", ":")),
            "--system-prompt-file", system_file,
            "--tools", "",  # pure text generation: no file, shell or web access
            "--no-session-persistence", "--safe-mode", "--strict-mcp-config",
        ]
        return [*cmd, "--model", model] if model else cmd

    def _send(self, system: str, prompt: str, schema: dict, model: str, light: bool) -> Reply:
        path = self._path()
        if not path:
            raise LLMError("Claude Code CLI not found. Install it and log in with `claude`.")
        # Run from an empty temp dir so no project CLAUDE.md, hooks or MCP config get picked up.
        with tempfile.TemporaryDirectory(prefix="jobtracker-llm-", ignore_cleanup_errors=True) as cwd:
            system_file = os.path.join(cwd, "system-prompt.txt")
            with open(system_file, "w", encoding="utf-8") as f:
                f.write(system)
            try:
                run = subprocess.run(
                    self._command(path, schema, system_file, model), input=prompt, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=self.timeout_s, cwd=cwd, check=False,
                )
            except subprocess.TimeoutExpired:
                raise LLMError(f"Claude Code took longer than {self.timeout_s}s (LLM_TIMEOUT_S).") from None
            except OSError as e:
                raise LLMError(f"Could not start Claude Code: {e}") from e
        return self._parse(run)

    @staticmethod
    def _parse(run: subprocess.CompletedProcess) -> Reply:
        try:
            data = json.loads(run.stdout)
            wrong = str(data.get("result")) if data.get("is_error") else ""  # a failed run can still exit 0
        except json.JSONDecodeError:
            data, wrong = {}, (run.stderr or run.stdout or f"no output (exit {run.returncode})").strip()
        if is_limit_message(wrong):
            raise LLMLimitError(f"Claude Code: {wrong[:300]}", claude_limit_until(wrong))
        if "unknown option" in wrong:
            raise LLMError(f"Your Claude Code is too old for this feature ({wrong[:300]}). Run `claude update`.")
        if wrong:
            raise LLMError(f"Claude Code failed: {wrong[:500]}")
        out, usage = data.get("structured_output"), data.get("usage")
        return Reply(out if isinstance(out, dict) else None,
                     _tokens(usage, "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"),
                     _tokens(usage, "output_tokens"), ", ".join(data.get("modelUsage") or {}))


class AnthropicAPILLM(Provider):
    name, label = "anthropic_api", "Anthropic API"
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str | None, model: str, timeout_s: int, light_model: str | None = None):
        super().__init__(model, light_model, timeout_s)
        self.api_key = api_key

    def status(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "ANTHROPIC_API_KEY is not set."
        return True, f"Anthropic API ({self.model})"

    def _send(self, system: str, prompt: str, schema: dict, model: str, light: bool) -> Reply:
        if not self.api_key:
            raise LLMError("ANTHROPIC_API_KEY is not set.")
        body: dict = {
            "model": model,
            "max_tokens": 16000,  # a tailored LaTeX resume plus notes can run to several thousand tokens; thinking counts too
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "tools": [{"name": "respond", "description": "Return the result.", "input_schema": schema}],
        }
        if current_generation(model):
            # The 5.x models answer 400 to temperature and to a forced tool choice, and think adaptively: effort says how
            # much (quick extraction low, matching and writing at the default), and the prompt says to use the tool.
            body["tool_choice"] = {"type": "auto"}
            body["output_config"] = {"effort": "low" if light else "medium"}
            body["system"] = system + "\n\nReturn your answer by calling the respond tool, and only that."
        else:
            body["temperature"] = 0  # the same question gets the same answer, run after run
            body["tool_choice"] = {"type": "tool", "name": "respond"}  # a reliable way to get schema-shaped JSON back
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        try:
            r = httpx.post(self.URL, json=body, headers=headers, timeout=self.timeout_s)
        except httpx.HTTPError as e:
            raise LLMError(f"Anthropic API request failed: {e}") from e
        if r.status_code != 200:
            raise LLMError(f"Anthropic API error {r.status_code}: {r.text[:300]}")
        data = r.json()
        if data.get("stop_reason") == "max_tokens":
            raise LLMError("The AI response was cut off (too long). Try a shorter resume or job description.")
        if data.get("stop_reason") == "refusal":
            raise LLMError("The AI declined this request.")
        blocks: dict[str, list[dict]] = {}
        for b in data.get("content", []):  # a thinking block can come first
            blocks.setdefault(b.get("type"), []).append(b)
        called = blocks.get("tool_use")
        out = called[0].get("input") if called else _json_object(blocks["text"][-1]["text"]) if "text" in blocks else None
        usage = data.get("usage")
        return Reply(out, _tokens(usage, "input_tokens", "cache_read_input_tokens"), _tokens(usage, "output_tokens"), model)


_CURRENT_MODEL = re.compile(r"^claude-(?:sonnet|opus|haiku|fable|mythos)-[5-9](?:-\d+)?$")


def current_generation(model: str) -> bool:
    """Whether `model` is a 5.x or later Claude (claude-sonnet-5-6, claude-haiku-5-5): the ones whose API rules differ
    (docs: platform.claude.com/docs/en/models/sonnet-5-6/migration-guide). Older ids keep the old request shape."""
    return bool(_CURRENT_MODEL.match((model or "").strip().lower()))


# --------------------------------------------------------------------------------------------- limits and backups

_LIMIT_WORDS = ("usage limit", "weekly limit", "hit your limit", "limit reached", "session limit", "5-hour limit",
                "rate limit", "out of extra usage")
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_RESETS_AT = re.compile(
    r"resets?\s+(?:at\s+)?(?:(?P<mon>[A-Za-z]{3})[a-z]*\s+(?P<day>\d{1,2}),?\s+(?:at\s+)?)?"
    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm)\b(?:\s*\((?P<tz>[A-Za-z_]+(?:/[A-Za-z_]+)+)\))?",
    re.I,
)


def is_limit_message(text: str) -> bool:
    t = (text or "").lower()
    return any(w in t for w in _LIMIT_WORDS) or ("limit" in t and "reset" in t)


def claude_limit_until(text: str, now: datetime | None = None) -> float:
    """When a Claude Code usage limit lifts, from its message ("You've hit your weekly limit · resets 4:30am
    (Asia/Kolkata)", "... resets Dec 13, 4:30am", or the older "usage limit reached|<epoch>"); an hour if unsaid."""
    if m := re.search(r"limit reached\|(\d{9,11})", text or ""):
        return float(m.group(1))
    m = _RESETS_AT.search(text or "")
    if not m:
        return time.time() + 3600
    try:
        zone = ZoneInfo(m["tz"]) if m["tz"] else None
    except Exception:  # noqa: BLE001 - an unknown zone name: use this computer's
        zone = None
    now = (now or datetime.now(UTC)).astimezone(zone)
    hour, minute = int(m["h"]) % 12 + (12 if m["ap"].lower() == "pm" else 0), int(m["m"] or 0)
    at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if m["mon"] and m["mon"].lower()[:3] in _MONTHS:
        month = _MONTHS.index(m["mon"].lower()[:3]) + 1
        try:
            at = at.replace(year=now.year + (month < now.month), month=month, day=int(m["day"]))
        except ValueError:
            return time.time() + 3600
    elif at <= now:
        at += timedelta(days=1)
    return at.timestamp() + 60  # a minute's grace


# Providers resting after a limit, and until when. Kept in memory; after a restart one call finds out again.
_resting: dict[str, float] = {}


def resting(name: str) -> float | None:
    until = _resting.get(name, 0.0)
    return until if until > time.time() else None


def clock(ts: float) -> str:
    """'4:31 am', or '13 Dec, 4:31 am' when it isn't today (this computer's time)."""
    dt = datetime.fromtimestamp(ts)
    hm = f"{dt.hour % 12 or 12}:{dt.minute:02d} {'am' if dt.hour < 12 else 'pm'}"
    return hm if dt.date() == date.today() else f"{dt.day} {dt.strftime('%b')}, {hm}"


JSON_ONLY = (
    "\n\nReply with a single JSON object and nothing else (no prose, no code fences). It must match this JSON "
    "Schema: {schema}"
)


def _retry_after(r: httpx.Response) -> float | None:
    """Seconds until the provider takes requests again: Retry-After, OpenRouter's reset time, or 'try again in 1m2s'."""
    if (wait := retry_after(r.headers.get("retry-after"))) is not None:
        return wait
    if reset := retry_after(r.headers.get("x-ratelimit-reset")):  # a moment, in seconds or milliseconds
        return max(0.0, (reset / 1000 if reset > 1e11 else reset) - time.time())
    if m := re.search(r"try again in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", r.text or ""):
        hours, minutes, secs = (float(x) if x else 0.0 for x in m.groups())
        if hours or minutes or secs:
            return hours * 3600 + minutes * 60 + secs
    return None


def _error_text(r: httpx.Response) -> str:
    """What went wrong, in the provider's words, for the log and the screen: without the number of your account there, which Groq puts in."""
    try:
        err = r.json().get("error")
        msg = str((err.get("message") if isinstance(err, dict) else err) or r.text)
    except ValueError:
        msg = r.text or ""
    return re.sub(r"(?: in organization)? `?\borg_\w+`?", "", msg)[:300]


# Judging: jobs, emails, and whether a text keeps to your facts. A free model that writes well can still judge badly, so the
# backups have one for each.
JUDGING = frozenset({"match", "compare", "titles", "pay", "email", "check"})


class OpenAICompatLLM(Provider):
    """A free OpenAI-compatible chat API used as a backup: Groq, OpenRouter or Cloudflare Workers AI."""

    def __init__(self, name: str, label: str, url: str, api_key: str | None, model: str, light_model: str | None,
                 timeout_s: int, *, judge_model: str | None = None, token_budget: int | None = None, extra: dict | None = None,
                 fixed: dict | None = None, headers: dict | None = None):
        super().__init__(model, light_model, timeout_s)
        self.name, self.label, self.url, self.api_key = name, label, url, api_key
        self.judge_model = judge_model
        self.token_budget = token_budget  # tokens one request may use (in + out); Groq's free tier allows 8,000 a minute
        self.extra = extra or {}  # optional options, dropped if a model rejects them
        self.fixed = fixed or {}  # always sent (OpenRouter's "never route to providers that train on prompts")
        self.headers = headers or {}

    def model_for(self, task: str, light: bool = False) -> str:
        return (self.judge_model if task in JUDGING else None) or super().model_for(task, light)

    def slot(self, task: str) -> str:
        return f"{self.name} {self.model_for(task)}"

    def status(self) -> tuple[bool, str]:
        return True, f"{self.label} ({self.model})"  # only the ones with a key are made (`backups`)

    def _send(self, system: str, prompt: str, schema: dict, model: str, light: bool) -> Reply:
        system += JSON_ONLY.format(schema=json.dumps(schema, separators=(",", ":")))
        data = self._post(self._request(model, system, prompt))
        try:
            content = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise LLMError(f"{self.label} sent an answer in an unexpected shape.") from None
        usage = data.get("usage")
        return Reply(_json_object(content), _tokens(usage, "prompt_tokens"), _tokens(usage, "completion_tokens"))

    def _request(self, model: str, system: str, prompt: str) -> dict:
        max_out = 4096
        if self.token_budget:
            room = self.token_budget - (len(system) + len(prompt)) // 3 - 300
            if room < 800:
                raise LLMTooLargeError(f"{self.label}: this request is too big for its free tier.")
            max_out = min(max_out, room)
        return {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "max_tokens": max_out,
            "temperature": 0,  # the same question gets the same answer, run after run
            **_brief(self.name, model),
            **self.extra,
            **self.fixed,
        }

    def _post(self, body: dict) -> dict:
        """The provider's answer. A short limit is waited out and options the model doesn't take are left off (once);
        any other refusal is raised as the error that tells the chain what to do next."""
        headers = {"Authorization": f"Bearer {self.api_key}", **self.headers}
        waited = 0.0
        while True:
            try:
                r = httpx.post(self.url, json=body, headers=headers, timeout=self.timeout_s)
            except httpx.HTTPError as e:
                raise LLMError(f"{self.label} request failed: {e}") from e
            kind = _refusal(r)
            if kind is None:
                try:
                    return r.json()
                except ValueError:
                    raise LLMError(f"{self.label} sent an answer in an unexpected shape.") from None
            wait = _retry_after(r) if kind == "limit" else None
            optional = [k for k in ("response_format", *_brief(self.name, body["model"]), *self.extra) if k in body]
            if wait is not None and wait <= 20 and waited + wait <= 45:  # a per-minute limit
                time.sleep(wait + 0.5)
                waited += wait
            elif kind == "options" and optional:
                for k in optional:  # some models take none of them; the prompt still asks for JSON
                    del body[k]
            else:
                raise self._refused(kind, r)

    def _refused(self, kind: str, r: httpx.Response) -> LLMError:
        why = _error_text(r)
        if kind == "limit":
            wait = _retry_after(r)
            if wait is None:
                # A guess, so a short one: Cloudflare says a day's allowance is back at midnight UTC, and on 25 Dec 2026 still
                # refused nine hours later. A refused request costs nothing.
                wait = 3600 if re.search(r"\bday\b|\bdaily\b", r.text, re.I) else 600
            return LLMLimitError(f"{self.label}: limit reached ({why})", time.time() + wait)
        if kind == "down":
            return LLMLimitError(f"{self.label} is having trouble ({r.status_code})", time.time() + 120)
        if kind == "size":
            return LLMTooLargeError(f"{self.label}: request too large ({why})")
        if kind == "policy":
            return LLMError(f"{self.label}: no free model that keeps prompts out of training is available right now.")
        if kind == "key":
            return LLMError(f"{self.label} refused the key ({r.status_code}): check it in backend/.env.")
        return LLMError(f"{self.label} error {r.status_code}: {why}")


def _brief(provider: str, model: str) -> dict:
    """The option that keeps a model from thinking at length before it answers: that would use up a day's free allowance in a
    few requests."""
    if "gpt-oss" in model:
        return {"reasoning_effort": "low"}
    if "qwen" in model and provider == "cloudflare":  # on Groq it doesn't unless asked
        return {"chat_template_kwargs": {"enable_thinking": False}}
    return {}


def _refusal(r: httpx.Response) -> str | None:
    """What kind of "no" this is, or None for an answer. Only a refusal's words are read: an answer about a job may
    well say "context length" or "too large" itself."""
    if r.status_code == 200:
        return None
    text = (r.text or "").lower()

    def says(*words: str) -> bool:
        return any(w in text for w in words)

    if r.status_code == 429:
        return "size" if says("request too large") else "limit"  # it will never fit, however long it waits
    if says("data policy", "data_collection"):
        return "policy"
    if r.status_code == 413 or says("too large", "context length", "maximum context"):
        return "size"
    if r.status_code == 400 and says("response_format", "json_object", "reasoning", "unsupported", "not supported",
                                     "unrecognized", "unknown parameter"):
        return "options"
    if r.status_code in (401, 403):
        return "key"
    return "down" if r.status_code >= 500 else "other"


OWNER_ONLY = {"claude_code"}  # a personal Claude login serves its owner only (Anthropic's terms)
MAIN_PROVIDERS = {"claude_code", "anthropic_api"}  # no small per-request caps, unlike the free backups
PATIENCE = 90  # seconds that work in the background waits for a limit to end, per request


class LLM:
    """The main provider, then the free backups in order, skipping any that's resting after a limit."""

    def __init__(self, members: list, part: bool = False, patient: bool = False):
        self.members = members
        self.part = part  # some are left out on purpose, so these failing doesn't mean the AI as a whole did
        self.patient = patient  # nobody is waiting for the answer (in_background)

    @property
    def name(self) -> str:
        return self.members[0].name

    def for_owner(self, owner: bool) -> LLM | None:
        """The providers one account's data may go to: everyone but the owner skips a personal Claude login."""
        members = [m for m in self.members if owner or m.name not in OWNER_ONLY]
        return LLM(members) if members else None

    def without_backups(self) -> LLM | None:
        """Claude alone, for what it's asked in another way than the free backups are. None while it can't be asked."""
        members = [m for m in self._ready() if m.name in MAIN_PROVIDERS]
        return LLM(members, part=True, patient=self.patient) if members else None

    def in_background(self) -> LLM:
        """The same, for work nobody is waiting for: when none can answer but one is back within PATIENCE seconds, it waits
        instead of giving up. Free plans count tokens by the minute, so without Claude a check meets this all the time."""
        return LLM(self.members, self.part, patient=True)

    def _ready(self, task: str = "") -> list:
        return [m for m in self.members if not resting(m.slot(task)) and m.status()[0]]

    def batches[T](self, items: list[T], usual: int, small: int) -> Iterator[list[T]]:
        """`items`, a request's worth at a time: `small` ones while a free backup will most likely answer (free tiers
        cap tokens per request). Sized as they're taken: if Claude hits its limit partway through, the rest get small."""
        while items:
            ready = self._ready()
            size = usual if ready and ready[0].name in MAIN_PROVIDERS else small
            yield items[:size]
            items = items[size:]

    def status(self) -> tuple[bool, str]:
        ready: list[str] = []
        waiting: list[str] = []
        broken: list[str] = []
        for m in self.members:
            ok, detail = m.status()
            writing, judging = resting(m.slot("")), resting(m.slot("match"))  # two models, for a backup
            if not ok:
                broken.append(detail)
                continue
            if not (writing and judging):
                ready.append(m.label if ready else detail)
            if writing or judging:
                part = "" if writing and judging else ", for writing" if writing else ", for judging jobs and emails"
                until = min(t for t in (writing, judging) if t)
                waiting.append(f"{m.label} resting until {clock(until)} (limit reached{part})")
        if not ready:
            return False, "; ".join(broken + waiting)
        more = [f"backups: {', '.join(ready[1:])}"] if len(ready) > 1 else []
        return True, " · ".join([ready[0], *more, *(["; ".join(waiting)] if waiting else [])])

    def ask[T: BaseModel](self, system: str, prompt: str, shape: type[T], task: str, tier: str | None = None) -> T:
        """The first good answer, as a `shape`. A provider that hits a limit rests, and one that fails or leaves out what
        the answer needs is passed over. LLMError says why when none could answer."""
        waited = 0.0
        while True:
            try:
                return self._ask_each(system, prompt, shape, task, tier)
            except LLMError:
                wait = 1 + min((until - time.time() for m in self.members if (until := resting(m.slot(task)))), default=math.inf)
                if not self.patient or waited + wait > PATIENCE:
                    raise
                time.sleep(wait)
                waited += wait

    def _ask_each[T: BaseModel](self, system: str, prompt: str, shape: type[T], task: str, tier: str | None) -> T:
        errors: list[str] = []
        limited = False
        for m in self._ready(task):
            try:
                out = shape.model_validate(m.complete_json(system, prompt, schema(shape), task=task, tier=tier))
            except LLMLimitError as e:
                _resting[m.slot(task)] = e.until
                limited, why = True, str(e)
                log.warning("AI: %s hit a limit, so it rests until %s. %s", m.label, clock(e.until), e)
            except LLMError as e:
                limited, why = False, str(e)
                log.warning("AI: %s failed (%s)", m.label, e)
            except ValidationError as e:
                missing = ", ".join(".".join(str(p) for p in err["loc"]) for err in e.errors()[:3])
                limited, why = False, f"{m.label} gave an incomplete answer ({missing}). Please try again."
                log.warning("AI: %s", why)
            else:
                record_outcome(m.name, True)
                if isinstance(out, _Out):
                    out._by = m.name
                return out
            record_outcome(m.name, False, limit=limited, why=why)
            errors.append(why)
        if not errors:
            raise LLMError(f"No AI provider is available right now: {self.status()[1]}")
        if not self.part and not (limited and len(self.members) == 1):  # a lone provider at its limit is normal, not a fault
            record_outcome(ALL_FAILED, False, why="; ".join(errors))
        raise LLMError("; ".join(errors)[:700])


def backups(s: Settings) -> list[OpenAICompatLLM]:
    """The free backups that have keys, in the order AI_BACKUPS lists them."""
    made = {
        "groq": lambda: OpenAICompatLLM(
            "groq", "Groq", "https://api.groq.com/openai/v1/chat/completions", s.groq_api_key, s.groq_model,
            s.groq_light_model, s.llm_timeout_s, judge_model=s.groq_judge_model, token_budget=7800,
        ),
        "openrouter": lambda: OpenAICompatLLM(
            "openrouter", "OpenRouter", "https://openrouter.ai/api/v1/chat/completions", s.openrouter_api_key,
            s.openrouter_model, s.openrouter_light_model, s.llm_timeout_s,
            extra={"reasoning": {"effort": "low"}}, fixed={"provider": {"data_collection": "deny"}},
            headers={"X-Title": "Job Tracker"},
        ),
        "cloudflare": lambda: OpenAICompatLLM(
            "cloudflare", "Cloudflare Workers AI",
            f"https://api.cloudflare.com/client/v4/accounts/{s.cloudflare_account_id}/ai/v1/chat/completions",
            s.cloudflare_api_token if s.cloudflare_account_id else None, s.cloudflare_model, s.cloudflare_light_model,
            s.llm_timeout_s, judge_model=s.cloudflare_judge_model,
        ),
    }
    wanted = dict.fromkeys(n.strip().lower() for n in (s.ai_backups or "").split(","))
    return [llm for n in wanted if n in made and (llm := made[n]()).api_key]


def get_llm() -> LLM:
    s = get_settings()
    main: Provider
    if s.llm_provider == "anthropic_api":
        main = AnthropicAPILLM(s.anthropic_api_key, s.anthropic_model, s.llm_timeout_s, s.anthropic_light_model)
    else:
        main = ClaudeCodeLLM(s.claude_code_bin, s.claude_code_model, s.llm_timeout_s, s.claude_code_light_model)
    return LLM([main, *backups(s)])
