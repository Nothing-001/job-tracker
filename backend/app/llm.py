"""LLM providers.

`claude_code` (default) shells out to the Claude Code CLI in headless mode, so it uses whatever account
you're logged into with `claude`, with no API key. It's for running the app on your own machine, for yourself:
Anthropic's terms don't allow routing other people's requests through a Free/Pro/Max login, so the AI
endpoints only serve the owner account in this mode (see owner.py).

`anthropic_api` calls the Messages API with ANTHROPIC_API_KEY. Use it when other people use your deployment.

Free backups (Groq and Cloudflare Workers AI by default, OpenRouter if listed; each has its own free key in .env) take over in that order
when the main provider hits a usage limit or fails, and are the only AI other accounts get in `claude_code` mode.
A provider that hits a limit rests until its limit resets (Claude Code says when; the APIs send Retry-After).

Every call asks for JSON matching a schema, so callers get a dict back.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ValidationError

from .config import get_settings
from .errors import NoAnswer

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ how AI calls went (for alerts)
class Outcome:
    __slots__ = ("at", "provider", "ok", "limit", "why")

    def __init__(self, provider: str, ok: bool, limit: bool = False, why: str = ""):
        self.at, self.provider, self.ok, self.limit, self.why = time.monotonic(), provider, ok, limit, why


ALL_FAILED = "*"  # the provider name recorded when every provider failed
_outcomes: list[Outcome] = []
_outcomes_guard = threading.Lock()


def record_outcome(provider: str, ok: bool, limit: bool = False, why: str = "") -> None:
    with _outcomes_guard:
        _outcomes.append(Outcome(provider, ok, limit, why[:300]))
        del _outcomes[:-200]  # the recent ones are all anyone looks at


def outcomes_since(since: float) -> list[Outcome]:
    """AI call results since time.monotonic() was `since`, oldest first."""
    with _outcomes_guard:
        return [o for o in _outcomes if o.at >= since]


class LLMError(RuntimeError):
    pass


class LLMLimitError(LLMError):
    """The provider refused because a usage limit was reached; `until` (epoch seconds) is when to try it again."""

    def __init__(self, message: str, until: float):
        super().__init__(message)
        self.until = until


class LLMTooLargeError(LLMError):
    """The request is bigger than this provider takes (free tiers cap tokens per request); another one may take it."""


class LLM(Protocol):
    @property
    def name(self) -> str: ...

    def status(self) -> tuple[bool, str]: ...

    # task names the request in the log; tier="light" asks for the small, fast model (reading job-alert digests,
    # pulling a job out of a page, pay estimates), where it does as well as the bigger one for a fraction of the usage.
    def complete_json(self, system: str, prompt: str, schema: dict, *, task: str = "", tier: str | None = None) -> dict: ...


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


# Flags that make the headless run lean and isolated but aren't essential. If an older Claude Code
# rejects one as an unknown option, it's dropped for the rest of the process and the call is retried.
OPTIONAL_FLAGS = ("--safe-mode", "--strict-mcp-config")
_unsupported: set[str] = set()
_rejected_models: set[str] = set()  # light models this Claude Code turned down; the default model is used instead
# `claude --version` takes a second or two and the scheduler asks before every sync, so a good answer is kept a while.
STATUS_TTL = 600.0
_status_cache: dict[str, tuple[float, tuple[bool, str]]] = {}


class ClaudeCodeLLM:
    name = "claude_code"
    label = "Claude Code"

    def __init__(self, binary: str, model: str | None, timeout_s: int, light_model: str | None = None):
        self.binary = binary
        self.model = model
        self.timeout_s = timeout_s
        self.light_model = light_model

    def _model_for(self, tier: str | None) -> str | None:
        if tier == "light" and self.light_model and self.light_model not in _rejected_models:
            return self.light_model
        return self.model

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

    def _command(self, path: str, schema: dict, system_file: str, model: str | None = None) -> list[str]:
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
            "--no-session-persistence",
        ]
        cmd += [f for f in OPTIONAL_FLAGS if f not in _unsupported]
        model = model or self.model
        if model:
            cmd += ["--model", model]
        return cmd

    def complete_json(self, system: str, prompt: str, schema: dict, *, task: str = "", tier: str | None = None) -> dict:
        path = self._path()
        if not path:
            raise LLMError("Claude Code CLI not found. Install it and log in with `claude`.")
        model = self._model_for(tier)
        started = time.monotonic()
        # Run from an empty temp dir so no project CLAUDE.md, hooks or MCP config get picked up.
        with tempfile.TemporaryDirectory(prefix="jobtracker-llm-", ignore_cleanup_errors=True) as cwd:
            system_file = os.path.join(cwd, "system-prompt.txt")
            with open(system_file, "w", encoding="utf-8") as f:
                f.write(system)
            for _ in range(len(OPTIONAL_FLAGS) + 2):
                proc = self._run(self._command(path, schema, system_file, model), prompt, cwd)
                if self._drop_unknown_optional_flag(proc.stderr):
                    continue
                if model and model != self.model and self._model_turned_down(proc):
                    # An older Claude Code (or a plan) without the light model: use the usual one from now on.
                    log.warning("Claude Code turned down the model '%s'; using the default model instead.", model)
                    _rejected_models.add(model)
                    model = self.model
                    continue
                break
        out, usage = self._parse(proc)
        record_usage(task, usage.get("model") or model or "default", usage.get("in", 0), usage.get("out", 0),
                     time.monotonic() - started)
        return out

    @staticmethod
    def _model_turned_down(proc: subprocess.CompletedProcess) -> bool:
        text = f"{proc.stderr or ''}\n{proc.stdout or ''}".lower()
        failed = proc.returncode != 0 or '"is_error":true' in text.replace(" ", "")
        return failed and "model" in text and any(
            w in text for w in ("not found", "invalid", "unknown", "not available", "not supported", "does not exist")
        )

    def _run(self, cmd: list[str], prompt: str, cwd: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_s,
                cwd=cwd,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise LLMError(f"Claude Code took longer than {self.timeout_s}s (LLM_TIMEOUT_S).") from None
        except OSError as e:
            raise LLMError(f"Could not start Claude Code: {e}") from e

    @staticmethod
    def _drop_unknown_optional_flag(stderr: str) -> bool:
        for flag in OPTIONAL_FLAGS:
            if flag not in _unsupported and f"unknown option '{flag}'" in (stderr or ""):
                _unsupported.add(flag)
                return True
        return False

    @staticmethod
    def _parse(proc: subprocess.CompletedProcess) -> tuple[dict, dict]:
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError:
            err = (proc.stderr or proc.stdout or "no output").strip()[:500]
            if is_limit_message(err):
                raise LLMLimitError(f"Claude Code: {err[:300]}", claude_limit_until(err)) from None
            if "unknown option" in err:
                raise LLMError(f"Your Claude Code is too old for this feature ({err}). Run `claude update`.") from None
            raise LLMError(f"Claude Code failed (exit {proc.returncode}): {err}") from None
        # A failed run can still exit 0, so check is_error explicitly.
        if data.get("is_error"):
            result = str(data.get("result"))
            if is_limit_message(result):
                raise LLMLimitError(f"Claude Code: {result[:300]}", claude_limit_until(result))
            raise LLMError(f"Claude Code error: {result[:500]}")
        out = data.get("structured_output")
        if not isinstance(out, dict):
            raise LLMError(
                f"Claude Code returned no structured output ({data.get('subtype', 'unknown')}); please try again."
            )
        return out, _claude_code_usage(data)


def _claude_code_usage(data: dict) -> dict:
    """Tokens and model from Claude Code's JSON result (fields it doesn't send count as 0)."""
    raw_usage = data.get("usage")
    u: dict = raw_usage if isinstance(raw_usage, dict) else {}

    def n(key: str) -> int:
        try:
            return int(u.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    raw_models = data.get("modelUsage")
    models: dict = raw_models if isinstance(raw_models, dict) else {}
    tokens_in = n("input_tokens") + n("cache_read_input_tokens") + n("cache_creation_input_tokens")
    return {"in": tokens_in, "out": n("output_tokens"), "model": ", ".join(models) or None}


class AnthropicAPILLM:
    name = "anthropic_api"
    label = "Anthropic API"
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str | None, model: str, timeout_s: int, light_model: str | None = None):
        self.api_key = api_key
        self.model = model
        self.timeout_s = timeout_s
        self.light_model = light_model

    def status(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "ANTHROPIC_API_KEY is not set."
        return True, f"Anthropic API ({self.model})"

    def complete_json(self, system: str, prompt: str, schema: dict, *, task: str = "", tier: str | None = None) -> dict:
        if not self.api_key:
            raise LLMError("ANTHROPIC_API_KEY is not set.")
        model = (self.light_model if tier == "light" else None) or self.model
        started = time.monotonic()
        tool = {"name": "respond", "description": "Return the result.", "input_schema": schema}
        body: dict = {
            "model": model,
            "max_tokens": 16000,  # a tailored LaTeX resume plus notes can run to several thousand tokens; thinking counts too
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "tools": [tool],
        }
        if current_generation(model):
            # The 5.x models answer 400 to temperature and to a forced tool choice, and think adaptively: effort says how
            # much (quick extraction low, matching and writing at the default), and the prompt says to use the tool.
            body["tool_choice"] = {"type": "auto"}
            body["output_config"] = {"effort": "low" if tier == "light" else "medium"}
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
        stop = data.get("stop_reason")
        if stop == "max_tokens":
            raise LLMError("The AI response was cut off (too long). Try a shorter resume or job description.")
        if stop == "refusal":
            raise LLMError("The AI declined this request.")
        u = data.get("usage") or {}
        record_usage(task, model, int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0),
                     int(u.get("output_tokens") or 0), time.monotonic() - started)
        blocks = [b for b in data.get("content", []) if isinstance(b, dict)]  # a thinking block can come first
        for block in blocks:
            if block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
                return block["input"]
        for block in reversed(blocks):  # answered in text instead of calling the tool
            if block.get("type") == "text":
                try:
                    out = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", (block.get("text") or "").strip()))
                except ValueError:
                    break
                if isinstance(out, dict):
                    return out
        raise LLMError("Anthropic API returned no structured output.")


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


# Providers resting after a limit: name -> (until, why). Kept in memory; after a restart one call finds out again.
_resting: dict[str, tuple[float, str]] = {}
_rest_guard = threading.Lock()


def resting(name: str) -> tuple[float, str] | None:
    with _rest_guard:
        r = _resting.get(name)
        if r and r[0] <= time.time():
            _resting.pop(name, None)
            return None
        return r


def rest(name: str, until: float, why: str) -> None:
    with _rest_guard:
        _resting[name] = (until, why)


def clock(ts: float) -> str:
    """'4:31 am', or '13 Dec, 4:31 am' when it isn't today (this computer's time)."""
    dt = datetime.fromtimestamp(ts)
    hm = f"{dt.hour % 12 or 12}:{dt.minute:02d} {'am' if dt.hour < 12 else 'pm'}"
    return hm if dt.date() == date.today() else f"{dt.day} {dt.strftime('%b')}, {hm}"


JSON_ONLY = (
    "\n\nReply with a single JSON object and nothing else (no prose, no code fences). It must match this JSON "
    "Schema: {schema}"
)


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


def _retry_after(r: httpx.Response) -> float | None:
    """Seconds until the provider takes requests again: Retry-After, OpenRouter's reset time, or 'try again in 1m2s'."""
    h = r.headers
    try:
        if h.get("retry-after"):
            return max(0.0, float(h["retry-after"]))
        if h.get("x-ratelimit-reset"):
            reset = float(h["x-ratelimit-reset"])
            return max(0.0, (reset / 1000 if reset > 1e11 else reset) - time.time())
    except ValueError:
        pass
    if m := re.search(r"try again in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", r.text or ""):
        hours, minutes, secs = (float(x) if x else 0.0 for x in m.groups())
        if hours or minutes or secs:
            return hours * 3600 + minutes * 60 + secs
    return None


def _error_text(r: httpx.Response) -> str:
    try:
        err = r.json().get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg or r.text)[:300]
    except ValueError:
        return (r.text or "")[:300]


def _next_utc_midnight() -> float:
    now = datetime.now(UTC)
    return (now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).timestamp() + 60


class OpenAICompatLLM:
    """A free OpenAI-compatible chat API used as a backup: Groq, OpenRouter or Cloudflare Workers AI."""

    def __init__(self, name: str, label: str, url: str, api_key: str | None, model: str, light_model: str | None,
                 timeout_s: int, *, token_budget: int | None = None, extra: dict | None = None,
                 fixed: dict | None = None, headers: dict | None = None):
        self.name, self.label, self.url = name, label, url
        self.api_key, self.model, self.light_model = api_key, model, light_model
        self.timeout_s = timeout_s
        self.token_budget = token_budget  # tokens one request may use (in + out); Groq's free tier allows 8,000 a minute
        self.extra = extra or {}  # optional options, dropped if a model rejects them
        self.fixed = fixed or {}  # always sent (OpenRouter's "never route to providers that train on prompts")
        self.headers = headers or {}

    def status(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, f"{self.label}: no key"
        return True, f"{self.label} ({self.model})"

    def complete_json(self, system: str, prompt: str, schema: dict, *, task: str = "", tier: str | None = None) -> dict:
        if not self.api_key:
            raise LLMError(f"{self.label} has no API key.")
        model = (self.light_model if tier == "light" else None) or self.model
        started = time.monotonic()
        data = self._send(self._request(model, system + JSON_ONLY.format(schema=json.dumps(schema, separators=(",", ":"))), prompt))
        try:
            content = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise LLMError(f"{self.label} sent an answer in an unexpected shape.") from None
        out = _json_object(content)
        if out is None:
            raise LLMError(f"{self.label} didn't answer with valid JSON.")
        u = data.get("usage") or {}
        record_usage(task, f"{self.label} {model}", int(u.get("prompt_tokens") or 0),
                     int(u.get("completion_tokens") or 0), time.monotonic() - started)
        return out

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
            **self.extra,
            **self.fixed,
        }

    def _send(self, body: dict) -> dict:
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
            optional = [k for k in ("response_format", *self.extra) if k in body]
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
            wait, text = _retry_after(r), r.text.lower()
            if wait is None and ("day" in text or "daily" in text):
                until = _next_utc_midnight()
            else:
                until = time.time() + (600 if wait is None else wait)
            return LLMLimitError(f"{self.label}: limit reached ({why})", until)
        if kind == "down":
            return LLMLimitError(f"{self.label} is having trouble ({r.status_code})", time.time() + 120)
        if kind == "size":
            return LLMTooLargeError(f"{self.label}: request too large ({why})")
        if kind == "policy":
            return LLMError(f"{self.label}: no free model that keeps prompts out of training is available right now.")
        if kind == "key":
            return LLMError(f"{self.label} refused the key ({r.status_code}): check it in backend/.env.")
        return LLMError(f"{self.label} error {r.status_code}: {why}")


def _refusal(r: httpx.Response) -> str | None:
    """What kind of "no" this is, or None for an answer. Only a refusal's words are read: an answer about a job may
    well say "context length" or "too large" itself."""
    if r.status_code == 200:
        return None
    text = (r.text or "").lower()

    def says(*words: str) -> bool:
        return any(w in text for w in words)

    if r.status_code == 429:
        return "limit"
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


class LLMChain:
    """The main provider, then the free backups in order, skipping any that's resting after a limit."""

    def __init__(self, members: list):
        self.members = members

    @property
    def name(self) -> str:
        return self.members[0].name

    def for_owner(self, owner: bool) -> LLMChain | None:
        """The providers one account's data may go to: everyone but the owner skips a personal Claude login."""
        members = [m for m in self.members if owner or m.name not in OWNER_ONLY]
        return LLMChain(members) if members else None

    def _ready(self) -> list:
        return [m for m in self.members if m.status()[0] and not resting(m.name)]

    @property
    def small_requests(self) -> bool:
        """True when a free backup will most likely answer, so callers send smaller batches (free tiers cap tokens
        per request)."""
        ready = self._ready()
        return not ready or ready[0].name not in MAIN_PROVIDERS

    def status(self) -> tuple[bool, str]:
        ready: list[str] = []
        notes: list[str] = []
        for m in self.members:
            ok, detail = m.status()
            r = resting(m.name)
            if ok and r:
                notes.append(f"{m.label} resting until {clock(r[0])} (limit reached)")
            elif ok:
                ready.append(detail if not ready else m.label)
        if not ready:
            return False, "; ".join(notes) or "No AI provider is set up."
        text = ready[0] + (f" · backups: {', '.join(ready[1:])}" if len(ready) > 1 else "")
        return True, text + (f" · {'; '.join(notes)}" if notes else "")

    def complete_json(self, system: str, prompt: str, schema: dict, *, task: str = "", tier: str | None = None,
                      check: Callable[[dict], object] | None = None) -> dict:
        errors: list[str] = []
        for m in self.members:
            if resting(m.name) or not m.status()[0]:
                continue
            try:
                out = m.complete_json(system, prompt, schema, task=task, tier=tier)
            except LLMLimitError as e:
                rest(m.name, e.until, str(e))
                record_outcome(m.name, False, limit=True, why=str(e))
                log.warning("AI: %s hit a limit, so it rests until %s and the next provider answers. %s",
                            m.label, clock(e.until), e)
                errors.append(str(e))
                continue
            except LLMError as e:
                record_outcome(m.name, False, why=str(e))
                log.warning("AI: %s failed (%s); trying the next provider.", m.label, e)
                errors.append(str(e))
                continue
            if check is not None:
                try:
                    check(out)
                except Exception:  # noqa: BLE001 - a malformed answer: let the next provider try
                    record_outcome(m.name, False, why="an incomplete answer")
                    log.warning("AI: %s gave an incomplete answer; trying the next provider.", m.label)
                    errors.append(f"{m.label} gave an incomplete answer")
                    continue
            record_outcome(m.name, True)
            return out
        if not errors:
            raise LLMError("No AI provider is available right now: " + (self.status()[1] or "none is set up."))
        record_outcome(ALL_FAILED, False, why="; ".join(errors))
        raise LLMError("; ".join(errors)[:700])


def complete_checked(llm: LLM, system: str, prompt: str, schema: dict, check: Callable[[dict], object],
                     **kw) -> dict:
    """complete_json, where with backups an answer that `check` rejects goes to the next provider instead of failing."""
    if isinstance(llm, LLMChain):
        return llm.complete_json(system, prompt, schema, check=check, **kw)
    try:
        out = llm.complete_json(system, prompt, schema, **kw)
    except LLMError as e:
        limit = isinstance(e, LLMLimitError)
        record_outcome(llm.name, False, limit=limit, why=str(e))
        if not limit:
            record_outcome(ALL_FAILED, False, why=str(e))
        raise
    record_outcome(llm.name, True)
    return out


def ask(llm: LLM, system: str, prompt: str, schema: dict, model: type[BaseModel]) -> dict:
    """An answer you're waiting for, in the shape of `model`. When the AI can't give one, NoAnswer says why."""
    try:
        raw = complete_checked(llm, system, prompt, schema, model.model_validate,
                               task=model.__name__.removesuffix("Out").lower())
    except LLMError as e:
        raise NoAnswer(str(e)) from e
    try:
        return model.model_validate(raw).model_dump()
    except ValidationError as e:
        where = ", ".join(".".join(str(p) for p in err["loc"]) for err in e.errors()[:3])
        raise NoAnswer(f"The AI returned an incomplete response ({where}). Please try again.") from e


def backups(s) -> list[OpenAICompatLLM]:
    """The free backups that have keys, in the order AI_BACKUPS lists them."""
    made = {
        "groq": lambda: OpenAICompatLLM(
            "groq", "Groq", "https://api.groq.com/openai/v1/chat/completions", s.groq_api_key, s.groq_model,
            s.groq_light_model or None, s.llm_timeout_s, token_budget=7800, extra={"reasoning_effort": "low"},
        ) if s.groq_api_key else None,
        "openrouter": lambda: OpenAICompatLLM(
            "openrouter", "OpenRouter", "https://openrouter.ai/api/v1/chat/completions", s.openrouter_api_key,
            s.openrouter_model, s.openrouter_light_model or None, s.llm_timeout_s,
            extra={"reasoning": {"effort": "low"}}, fixed={"provider": {"data_collection": "deny"}},
            headers={"X-Title": "Job Tracker"},
        ) if s.openrouter_api_key else None,
        "cloudflare": lambda: OpenAICompatLLM(
            "cloudflare", "Cloudflare Workers AI",
            f"https://api.cloudflare.com/client/v4/accounts/{s.cloudflare_account_id}/ai/v1/chat/completions",
            s.cloudflare_api_token, s.cloudflare_model, s.cloudflare_light_model or None, s.llm_timeout_s,
            extra={"reasoning_effort": "low"},
        ) if s.cloudflare_api_token and s.cloudflare_account_id else None,
    }
    out: list[OpenAICompatLLM] = []
    for name in (n.strip().lower() for n in (s.ai_backups or "").split(",")):
        llm = made.get(name, lambda: None)()
        if llm is not None and all(o.name != llm.name for o in out):
            out.append(llm)
    return out


def get_llm() -> LLM:
    s = get_settings()
    main: AnthropicAPILLM | ClaudeCodeLLM
    if s.llm_provider == "anthropic_api":
        main = AnthropicAPILLM(s.anthropic_api_key, s.anthropic_model, s.llm_timeout_s, s.anthropic_light_model or None)
    else:
        main = ClaudeCodeLLM(s.claude_code_bin, s.claude_code_model, s.llm_timeout_s, s.claude_code_light_model or None)
    extra = backups(s)
    return LLMChain([main, *extra]) if extra else main
