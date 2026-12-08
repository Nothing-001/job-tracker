"""LLM providers.

`claude_code` (default) shells out to the Claude Code CLI in headless mode, so it uses whatever account
you're logged into with `claude`, with no API key. It's for running the app on your own machine, for yourself:
Anthropic's terms don't allow routing other people's requests through a Free/Pro/Max login, so the AI
endpoints only serve the owner account in this mode (see routers/ai.py).

`anthropic_api` calls the Messages API with ANTHROPIC_API_KEY. Use it when other people use your deployment.

Every call asks for JSON matching a schema, so callers get a dict back.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import date
from typing import Protocol

import httpx

from .config import get_settings

log = logging.getLogger("uvicorn.error")


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    name: str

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
                [path, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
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
            )
        except subprocess.TimeoutExpired:
            raise LLMError(f"Claude Code took longer than {self.timeout_s}s (LLM_TIMEOUT_S).")
        except OSError as e:
            raise LLMError(f"Could not start Claude Code: {e}")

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
            if "unknown option" in err:
                raise LLMError(f"Your Claude Code is too old for this feature ({err}). Run `claude update`.")
            raise LLMError(f"Claude Code failed (exit {proc.returncode}): {err}")
        # A failed run can still exit 0, so check is_error explicitly.
        if data.get("is_error"):
            raise LLMError(f"Claude Code error: {str(data.get('result'))[:500]}")
        out = data.get("structured_output")
        if not isinstance(out, dict):
            raise LLMError(
                f"Claude Code returned no structured output ({data.get('subtype', 'unknown')}); please try again."
            )
        return out, _claude_code_usage(data)


def _claude_code_usage(data: dict) -> dict:
    """Tokens and model from Claude Code's JSON result (fields it doesn't send count as 0)."""
    u = data.get("usage") if isinstance(data.get("usage"), dict) else {}

    def n(key: str) -> int:
        try:
            return int(u.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    models = data.get("modelUsage") if isinstance(data.get("modelUsage"), dict) else {}
    tokens_in = n("input_tokens") + n("cache_read_input_tokens") + n("cache_creation_input_tokens")
    return {"in": tokens_in, "out": n("output_tokens"), "model": ", ".join(models) or None}


class AnthropicAPILLM:
    name = "anthropic_api"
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
        # Forcing a single tool call is a reliable way to get schema-shaped JSON back.
        body = {
            "model": model,
            "max_tokens": 16000,  # a tailored LaTeX resume plus notes can run to several thousand tokens
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "tools": [{"name": "respond", "description": "Return the result.", "input_schema": schema}],
            "tool_choice": {"type": "tool", "name": "respond"},
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        try:
            r = httpx.post(self.URL, json=body, headers=headers, timeout=self.timeout_s)
        except httpx.HTTPError as e:
            raise LLMError(f"Anthropic API request failed: {e}")
        if r.status_code != 200:
            raise LLMError(f"Anthropic API error {r.status_code}: {r.text[:300]}")
        data = r.json()
        if data.get("stop_reason") == "max_tokens":
            raise LLMError("The AI response was cut off (too long). Try a shorter resume or job description.")
        u = data.get("usage") or {}
        record_usage(task, model, int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0),
                     int(u.get("output_tokens") or 0), time.monotonic() - started)
        for block in data.get("content", []):
            if block.get("type") == "tool_use":
                return block["input"]
        raise LLMError("Anthropic API returned no structured output.")


def get_llm() -> LLM:
    s = get_settings()
    if s.llm_provider == "anthropic_api":
        return AnthropicAPILLM(s.anthropic_api_key, s.anthropic_model, s.llm_timeout_s, s.anthropic_light_model or None)
    return ClaudeCodeLLM(s.claude_code_bin, s.claude_code_model, s.llm_timeout_s, s.claude_code_light_model or None)
