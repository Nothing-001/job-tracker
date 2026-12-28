"""Free AI backups: limits are recognised, exhausted providers rest, other accounts never reach Claude Code."""

import json
import subprocess
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from app import llm as L
from app.ai_models import AnswerOut, CoverOut, MatchOut
from app.check_ai import try_one
from app.config import get_settings
from app.llm import LLM, LLMError, LLMLimitError, LLMTooLargeError, OpenAICompatLLM
from app.main import app
from app.services.email_sync import EMAIL_BATCH, EMAIL_BATCH_SMALL, ai_classify
from app.services.mail import ParsedEmail

from .conftest import FakeLLM, register

IST = ZoneInfo("Asia/Kolkata")


def test_claude_limit_messages_say_when_to_try_again():
    now = datetime(2026, 12, 9, 20, 0, tzinfo=IST)
    weekly = "You've hit your weekly limit · resets 4:30am (Asia/Kolkata)"
    assert L.is_limit_message(weekly)
    assert L.claude_limit_until(weekly, now) == datetime(2026, 12, 10, 4, 30, tzinfo=IST).timestamp() + 60
    dated = "You've hit your weekly limit · resets Dec 13, 4:30am (Asia/Kolkata)"
    assert L.claude_limit_until(dated, now) == datetime(2026, 12, 13, 4, 30, tzinfo=IST).timestamp() + 60
    assert L.claude_limit_until("Claude AI usage limit reached|1796900000", now) == 1796900000.0
    assert abs(L.claude_limit_until("You've hit your limit", now) - (time.time() + 3600)) < 5
    assert not L.is_limit_message("Not logged in · Please run /login")


def test_claude_code_limit_is_a_limit_error():
    proc = subprocess.CompletedProcess([], 1, json.dumps(
        {"is_error": True, "result": "You've hit your weekly limit · resets 4:30am (Asia/Kolkata)"}), "")
    with pytest.raises(LLMLimitError) as e:
        L.ClaudeCodeLLM._parse(proc)
    assert e.value.until > time.time()


class Replies:
    """Stands in for httpx.post: answers with the queued responses, recording each request body."""

    def __init__(self, monkeypatch, *responses):
        self.queue, self.bodies = list(responses), []
        monkeypatch.setattr(L.httpx, "post", self)
        self.slept: list[float] = []
        monkeypatch.setattr(L.time, "sleep", self.slept.append)

    def __call__(self, url, json=None, headers=None, timeout=None):
        self.bodies.append(dict(json))  # as sent: a retry changes the same one
        status, body, hdrs = self.queue.pop(0)
        return httpx.Response(status, json=body, headers=hdrs, request=httpx.Request("POST", url))


def ok(content, usage=(100, 20)):
    return 200, {"choices": [{"message": {"content": content}}],
                 "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}, {}


def groq(**kw):
    return OpenAICompatLLM("groq", "Groq", "https://api.groq.com/openai/v1/chat/completions", "key", kw.get("model", "big"), "small",
                           30, judge_model=kw.get("judge"), token_budget=kw.get("budget", 7800), extra={"reasoning_effort": "low"})


def test_free_backup_returns_json_and_waits_out_a_short_limit(monkeypatch):
    r = Replies(monkeypatch, (429, {"error": {"message": "slow down"}}, {"retry-after": "2"}),
                ok('```json\n{"a": 1}\n```'))
    assert groq().complete_json("sys", "prompt", {"type": "object"}, task="check", tier="light") == {"a": 1}
    assert r.slept == [2.5] and r.bodies[0]["model"] == "small"
    assert r.bodies[0]["response_format"] == {"type": "json_object"} and "JSON Schema" in r.bodies[0]["messages"][0]["content"]


def test_free_backup_limits_and_sizes(monkeypatch):
    Replies(monkeypatch, (429, {"error": {"message": "requests per day (RPD): Limit 1000"}}, {"retry-after": "3600"}))
    with pytest.raises(LLMLimitError) as e:
        groq().complete_json("sys", "prompt", {})
    assert 3500 < e.value.until - time.time() <= 3600
    Replies(monkeypatch, (413, {"error": {"message": "Request too large for model"}}, {}))
    with pytest.raises(LLMTooLargeError):
        groq().complete_json("sys", "prompt", {})
    Replies(monkeypatch, (429, {"error": {"message": "Request too large for model `qwen` on input tokens per minute: Limit 7000"}}, {}))
    with pytest.raises(LLMTooLargeError):  # waiting wouldn't make it fit, so this is no limit to rest for
        groq().complete_json("sys", "prompt", {})
    with pytest.raises(LLMTooLargeError):  # never sent: it can't fit Groq's free 8,000 tokens a minute
        groq().complete_json("sys", "x" * 30000, {})


def test_an_error_doesnt_name_your_account(monkeypatch):
    """Groq puts its number into what it says of a limit, and that goes into the log and onto the screen."""
    Replies(monkeypatch, (429, {"error": {"message": "Rate limit reached for model `qwen` in organization `org_01abc9` service tier `on_demand` on requests per day"}}, {"retry-after": "3600"}))
    with pytest.raises(LLMLimitError) as e:
        groq().complete_json("sys", "prompt", {})
    assert "org_" not in str(e.value) and "model `qwen` service tier" in str(e.value)


def test_free_backup_drops_options_a_model_does_not_take(monkeypatch):
    r = Replies(monkeypatch, (400, {"error": {"message": "response_format json_object is not supported"}}, {}),
                ok('{"b": 2}'))
    assert groq().complete_json("sys", "prompt", {}) == {"b": 2}
    assert "response_format" not in r.bodies[1] and "reasoning_effort" not in r.bodies[1]


@pytest.mark.parametrize("words", [
    "Asks for work on long context length models", "The team is too large for a fresher", "Writes the data policy",
    "Maximum context for your resume", "Rust is not supported here"])
def test_an_answer_may_say_what_a_refusal_would(monkeypatch, words):
    """Words like "context length" mark a refusal, but only in one: an answer about an ML job says them too."""
    Replies(monkeypatch, ok(json.dumps({"summary": words})))
    assert groq().complete_json("sys", "prompt", {}) == {"summary": words}


def test_options_are_left_off_once_not_for_ever(monkeypatch):
    """A model that says "not supported" whatever it's sent used to be asked again without end."""
    no = (400, {"error": {"message": "This model is not supported."}}, {})
    r = Replies(monkeypatch, no, no, no, no)
    with pytest.raises(LLMError, match="error 400: This model is not supported"):
        groq().complete_json("sys", "prompt", {})
    assert len(r.bodies) == 2 and "response_format" in r.bodies[0] and "response_format" not in r.bodies[1]


@pytest.mark.parametrize("status, message, kind, resets", [
    (429, "Limit of 14400 requests per day reached", LLMLimitError, 3600),  # nobody says when it ends, so it's asked again soon
    (429, "you have used up your daily free allocation of 10,000 neurons", LLMLimitError, 3600),
    (429, "Too many requests", LLMLimitError, 600),
    (503, "overloaded", LLMLimitError, 120),
    (404, "No endpoints found matching your data policy", LLMError, None),
    (400, "Please reduce the length: maximum context length is 8192", LLMTooLargeError, None),
    (401, "Invalid API key", LLMError, None),
])
def test_each_refusal_tells_the_chain_what_to_do(monkeypatch, status, message, kind, resets):
    Replies(monkeypatch, (status, {"error": {"message": message}}, {}))
    with pytest.raises(LLMError) as e:
        groq().complete_json("sys", "prompt", {})
    assert type(e.value) is kind
    if resets:
        assert abs(e.value.until - time.time() - resets) < 5


def test_openrouter_never_routes_to_providers_that_train(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ai_backups", "openrouter")
    monkeypatch.setattr(s, "openrouter_api_key", "o")
    router = L.backups(s)[0]
    assert router.model == "openrouter/free"
    r = Replies(monkeypatch, (400, {"error": {"message": "reasoning is not supported"}}, {}), ok('{"c": 3}'))
    assert router.complete_json("sys", "prompt", {}) == {"c": 3}
    assert all(b["provider"] == {"data_collection": "deny"} for b in r.bodies)  # kept on the retry too
    Replies(monkeypatch, (404, {"error": {"message": "No endpoints found matching your data policy"}}, {}))
    with pytest.raises(LLMError, match="keeps prompts out of training"):
        router.complete_json("sys", "prompt", {})


class Member(FakeLLM):
    def __init__(self, name, answers):
        super().__init__()
        self.name, self.label, self.answers, self.calls = name, name.title(), list(answers), 0

    def status(self):
        return True, f"{self.label} ready"

    def complete_json(self, system, prompt, schema, **kw):
        self.calls += 1
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def test_chain_rests_a_provider_that_hit_its_limit():
    claude = Member("claude_code", [LLMLimitError("weekly limit", time.time() + 100), {"answer": "never used"}])
    backup = Member("groq", [{"answer": "one"}, {"answer": "two"}])
    chain = LLM([claude, backup])
    assert [chain.ask("s", "p", AnswerOut, "check").answer for _ in range(2)] == ["one", "two"]
    assert claude.calls == 1  # resting, so not asked again
    ok_, detail = chain.status()
    assert ok_ and detail.startswith("Groq ready") and "Claude_Code resting until" in detail


def test_chain_skips_incomplete_answers_and_reports_when_all_fail():
    first, second = Member("groq", [{"notes": "no answer"}]), Member("openrouter", [{"answer": "good"}])
    assert LLM([first, second]).ask("s", "p", AnswerOut, "check").answer == "good" and first.calls == 1
    dead = LLM([Member("groq", [LLMError("boom")]), Member("openrouter", [LLMTooLargeError("too big")])])
    with pytest.raises(LLMError, match="boom; too big"):
        dead.ask("s", "p", AnswerOut, "check")


@pytest.mark.parametrize("answers, alert", [([LLMLimitError("weekly limit", 9e9)], False), ([LLMError("not logged in")], True)])
def test_a_lone_provider_at_its_limit_is_no_fault(monkeypatch, answers, alert):
    """With no backups, Claude Code reaching its usage limit is normal: it rests, and only a real failure is an alert."""
    monkeypatch.setattr(L, "_outcomes", [])
    alone = LLM([Member("claude_code", answers)])
    with pytest.raises(LLMError):
        alone.ask("s", "p", AnswerOut, "check")
    assert any(o.provider == L.ALL_FAILED for o in L.outcomes_since(0)) is alert
    assert alone.status()[0] is alert  # resting until the limit resets


def test_claude_alone_for_what_the_backups_get_wrong(monkeypatch):
    monkeypatch.setattr(L, "_outcomes", [])
    claude, backup = Member("claude_code", [LLMError("not logged in"), LLMLimitError("weekly limit", time.time() + 100)]), Member("groq", [])
    chain = LLM([claude, backup])
    alone = chain.without_backups()
    assert alone.members == [claude] and LLM([backup]).without_backups() is None
    for _ in range(2):
        with pytest.raises(LLMError):
            alone.ask("s", "p", AnswerOut, "pay")
    # The backups weren't asked, so this doesn't say that the AI as a whole isn't answering; that Claude isn't, it does.
    assert [(o.provider, o.limit) for o in L.outcomes_since(0)] == [("claude_code", False), ("claude_code", True)]
    assert chain.without_backups() is None and backup.calls == 0  # resting until the limit resets


def test_other_accounts_never_reach_claude_code(client):
    claude = Member("claude_code", [])
    backup = Member("groq", [])
    backup.answers = None  # answer every call
    backup.complete_json = lambda system, prompt, schema, **kw: FakeLLM().complete_json(system, prompt, schema, **kw)
    app.dependency_overrides[L.get_llm] = lambda: LLM([claude, backup])
    register(client, "owner@example.com")
    friend = register(client, "friend@example.com")
    st = client.get("/api/ai/status", headers=friend).json()
    assert st["available"] is True and st["provider"] == "groq"
    base = client.post("/api/resumes", json={"name": "base", "content": "resume"}, headers=friend).json()
    assert client.post(f"/api/resumes/{base['id']}/review", json={}, headers=friend).status_code == 200
    assert claude.calls == 0


def test_a_backup_judges_with_one_model_and_writes_with_another(monkeypatch):
    """The one that writes best scored jobs worst. Each has a free allowance of its own, so a limit on one leaves the other."""
    r = Replies(monkeypatch, ok('{"jobs": []}'), ok('{"body": "Dear team"}'),
                (429, {"error": {"message": "tokens per day: Limit 200000"}}, {"retry-after": "3600"}), ok('{"body": "Dear team"}'))
    chain = LLM([groq(judge="judge")])
    assert chain.ask("s", "p", MatchOut, "match").by == "groq" and chain.ask("s", "p", CoverOut, "cover").by == "groq"
    with pytest.raises(LLMError):
        chain.ask("s", "p", MatchOut, "titles")
    assert chain.ask("s", "p", CoverOut, "cover").body == "Dear team"
    assert [b["model"] for b in r.bodies] == ["judge", "big", "judge", "big"]


@pytest.mark.parametrize(("provider", "model", "option"), [
    ("groq", "openai/gpt-oss-120b", {"reasoning_effort": "low"}), ("groq", "qwen/qwen3.8-27b", {}),
    ("cloudflare", "@cf/qwen/qwen3.8-27b", {"chat_template_kwargs": {"enable_thinking": False}}), ("openrouter", "other/model", {})])
def test_each_model_is_kept_from_thinking_at_length_in_its_own_way(monkeypatch, provider, model, option):
    r = Replies(monkeypatch, ok("{}"))
    OpenAICompatLLM(provider, "X", "https://x.example", "key", model, None, 30).complete_json("sys", "prompt", {})
    assert set(r.bodies[0]) == {"model", "messages", "response_format", "max_tokens", "temperature", *option}
    assert {k: r.bodies[0][k] for k in option} == option


def test_work_in_the_background_waits_for_a_limit_that_ends_soon(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(L.time, "time", lambda: now[0])
    monkeypatch.setattr(L.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    monkeypatch.setattr(L, "_resting", {"claude_code": 1000.0 + 7200})

    def chain(seconds):
        limit = LLMLimitError("tokens per minute", now[0] + seconds)
        return LLM([Member("claude_code", []), Member("groq", [limit, {"answer": "yes"}])])

    with pytest.raises(LLMError):  # somebody is waiting: say so at once
        chain(40).ask("s", "p", AnswerOut, "answer")
    L._resting.pop("groq")
    assert chain(40).in_background().ask("s", "p", AnswerOut, "match").answer == "yes" and now[0] == 1041
    with pytest.raises(LLMError):  # an hour is too long to hold up a check
        chain(3600).in_background().ask("s", "p", AnswerOut, "match")
    assert now[0] == 1041


def test_the_status_says_which_half_of_a_backup_rests(monkeypatch):
    chain, later = LLM([Member("claude_code", []), groq(judge="judge")]), time.time() + 3600
    for resting, says in (({"groq judge"}, "limit reached, for judging jobs and emails"), ({"groq big"}, "limit reached, for writing")):
        monkeypatch.setattr(L, "_resting", dict.fromkeys(resting, later))
        ok, detail = chain.status()
        assert ok and "backups: Groq" in detail and f"Groq resting until {L.clock(later)} ({says})" in detail
    monkeypatch.setattr(L, "_resting", dict.fromkeys(["groq judge", "groq big"], later))
    assert "backups" not in chain.status()[1] and "(limit reached)" in chain.status()[1]


def test_the_ai_check_asks_each_model_once(monkeypatch, capsys):
    r = Replies(monkeypatch, ok('{"rewritten": "x", "score": 40}'), (400, {"error": {"message": "no such model"}}, {}))
    assert try_one(groq(judge="judge")) is False and [b["model"] for b in r.bodies[:2]] == ["judge", "big"]
    assert "ok    judge: reply" in (said := capsys.readouterr().out) and "FAIL  big: " in said


def test_backups_come_from_settings_in_order(monkeypatch):
    s = get_settings()
    for k, v in {"ai_backups": "openrouter,groq,cloudflare,groq", "groq_api_key": "g", "openrouter_api_key": "o",
                 "cloudflare_api_token": "c", "cloudflare_account_id": None}.items():
        monkeypatch.setattr(s, k, v)
    assert [b.name for b in L.backups(s)] == ["openrouter", "groq"]  # Cloudflare also needs its account ID
    monkeypatch.setattr(s, "cloudflare_account_id", "acct")
    cf = L.backups(s)[-1]
    assert cf.name == "cloudflare" and "/accounts/acct/ai/v1/chat/completions" in cf.url
    judging, others = ("match", "titles", "pay", "email", "check"), ("tailor", "outreach")
    assert {cf.model_for(t) for t in judging} == {s.cloudflare_judge_model} and {cf.model_for(t) for t in others} == {s.cloudflare_model}
    assert [m.name for m in L.get_llm().members][1:] == ["openrouter", "groq", "cloudflare"]


def test_batches_shrink_when_a_free_backup_answers():
    claude = Member("claude_code", [])
    backup = Member("groq", [])
    chain = LLM([claude, backup])
    assert [len(b) for b in chain.batches(list(range(8)), 6, 2)] == [6, 2]
    L._resting["claude_code"] = time.time() + 60
    assert [len(b) for b in chain.batches(list(range(5)), 6, 2)] == [2, 2, 1]
    assert chain.for_owner(False).members == [backup] and chain.for_owner(True).members == [claude, backup]


def test_batches_shrink_mid_run_when_claude_hits_its_limit():
    sizes = []

    def answer(prompt):
        ids = [line.split("id=")[1].rstrip(">") for line in prompt.splitlines() if line.startswith("<email id=")]
        sizes.append(len(ids))
        return {"emails": [{"id": i, "category": "other", "company": "", "summary": "s"} for i in ids], "postings": []}

    class Claude(Member):
        def complete_json(self, system, prompt, schema, **kw):
            self.calls += 1
            if self.calls > 1:
                raise LLMLimitError("You've hit your 5-hour limit", time.time() + 600)
            return answer(prompt)

    class Groq(Member):
        def complete_json(self, system, prompt, schema, **kw):
            self.calls += 1
            return answer(prompt)

    emails = [ParsedEmail(f"m{i}", None, "HR", "hr@acme.com", "me", f"Update {i}", datetime(2026, 12, 10, tzinfo=UTC), None, "", "Hi")
              for i in range(20)]
    claude, groq = Claude("claude_code", []), Groq("groq", [])
    items, _ = ai_classify(LLM([claude, groq]), emails)
    assert len(items) == 20
    # The batch Claude was on goes to the backup as it was; every batch after that is the smaller size.
    assert sizes[:2] == [EMAIL_BATCH, EMAIL_BATCH] and max(sizes[2:]) <= EMAIL_BATCH_SMALL < EMAIL_BATCH
