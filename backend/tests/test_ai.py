import json
import json as _json
import stat
import subprocess as sp
import sys

import pytest
from sqlalchemy.orm import sessionmaker

from app import ai_models as M
from app.autofill import launch
from app.llm import ClaudeCodeLLM, LLMError, get_llm
from app.main import app
from app.models import Application
from app.services import form_answers

from .conftest import FakeLLM, register


def test_ai_flow(client, h, fake_llm):
    base = client.post("/api/resumes", json={"name": "ML", "content": "Kush — PPO quadrotor"}, headers=h).json()
    empty = client.post("/api/resumes", json={"name": "empty"}, headers=h).json()

    rev = client.post(f"/api/resumes/{base['id']}/review", json={"target_role_type": "ml"}, headers=h)
    assert rev.status_code == 200 and rev.json()["review"]["overall_score"] == 72
    assert client.post(f"/api/resumes/{empty['id']}/review", json={}, headers=h).status_code == 422

    a = client.post("/api/applications", json={"company": "Adobe", "role": "MTS", "status": "applied",
                                               "resume_version_id": base["id"]}, headers=h).json()
    # tailoring needs a JD
    assert client.post(f"/api/applications/{a['id']}/tailor", json={"resume_id": base["id"]}, headers=h).status_code == 422
    client.patch(f"/api/applications/{a['id']}", json={"jd_text": "Python, RL, Kubernetes"}, headers=h)
    t = client.post(f"/api/applications/{a['id']}/tailor", json={"resume_id": base["id"]}, headers=h)
    assert t.status_code == 200, t.text
    tailored = t.json()["resume"]
    assert tailored["parent_id"] == base["id"] and tailored["name"] == "ML → Adobe"
    assert client.get(f"/api/applications/{a['id']}", headers=h).json()["resume_version_id"] == tailored["id"]
    assert "Python, RL, Kubernetes" in fake_llm.calls[-1]

    # Uses the application's (now tailored) resume when resume_id omitted
    assert client.post(f"/api/applications/{a['id']}/cover-letter", json={}, headers=h).json()["output"]["subject"] == "Application"
    assert client.post(f"/api/applications/{a['id']}/answer", json={"question": "Why Adobe?"}, headers=h).status_code == 200

    rnd = client.post(f"/api/applications/{a['id']}/rounds",
                      json={"round_type": "dsa", "struggled_topics": ["dp"], "questions": "LIS variant"}, headers=h)
    assert rnd.status_code == 201
    p = client.post(f"/api/applications/{a['id']}/prep", json={}, headers=h)
    assert p.status_code == 200 and p.json()["input"]["weak_topics"] == ["dp"]
    assert "LIS variant" in fake_llm.calls[-1]

    outs = client.get(f"/api/applications/{a['id']}/ai-outputs", headers=h).json()
    assert [o["kind"] for o in outs] == ["prep", "screening_answer", "cover_letter", "tailor"]

    # analytics groups the tailored version under its base
    stats = client.get("/api/analytics", headers=h).json()
    assert [r["key"] for r in stats["by_resume"]] == ["ML"]

    # deleting the application keeps the tailored resume but detaches it
    assert client.delete(f"/api/applications/{a['id']}", headers=h).status_code == 204
    left = {r["id"]: r for r in client.get("/api/resumes", headers=h).json()}
    assert left[tailored["id"]]["application_id"] is None


def test_the_ai_never_sees_where_you_live_or_what_you_are(client, h, db, fake_llm, monkeypatch):
    """Those details are for application forms, on your laptop. The AI gets your facts, and for an email your name and how to reach you."""
    private = {"street": "12 Quiet Lane", "state": "Zembla", "postal_code": "987654", "citizenship": "Ruritania", "birth_date": "1999-12-31"}
    client.put("/api/settings/profile", json={**private, "gender": "Other", "first_name": "Asha", "about": "I built a tuning tool."}, headers=h)
    resume = client.post("/api/resumes", json={"name": "ML", "content": "Asha: Python"}, headers=h).json()["id"]
    job = client.post("/api/applications", json={"company": "Adobe", "role": "MTS", "jd_text": "Python", "resume_version_id": resume}, headers=h).json()["id"]
    asked = [(f"/api/resumes/{resume}/review", {}), (f"/api/applications/{job}/tailor", {"resume_id": resume}), (f"/api/applications/{job}/cover-letter", {}),
             (f"/api/applications/{job}/answer", {"question": "Why Adobe?"}), (f"/api/applications/{job}/prep", {}),
             ("/api/outreach/drafts", {"to_email": "hr@acme.io", "application_id": job, "kind": "follow_up", "generate": True})]
    for path, body in asked:
        r = client.post(path, json=body, headers=h)
        assert r.status_code in (200, 201), f"{path}: {r.text}"
    # What a form still asks, it's asked while the window is open.
    monkeypatch.setattr(launch, "result", lambda app: {**launch.NOTHING_WRITTEN, "state": "filled", "open": [{"id": 1, "question": "What draws you to Adobe?"}]})
    form_answers.look(sessionmaker(bind=db.get_bind(), expire_on_commit=False), db.get(Application, job).user_id, job, fake_llm, set())
    assert "What draws you to Adobe?" in fake_llm.calls[-1] and "I built a tuning tool." in fake_llm.calls[-1]
    prompts = "\n".join(fake_llm.calls)
    assert "I built a tuning tool." in prompts and "Asha" in prompts and len(fake_llm.calls) > len(asked)
    assert [v for v in private.values() if v in prompts] == [] and "gender" not in prompts.lower()


def test_llm_error_is_502(client, h, fake_llm):
    r = client.post("/api/resumes", json={"name": "x", "content": "y"}, headers=h).json()

    def boom(*a, **k):
        raise LLMError("not logged in")

    fake_llm.complete_json = boom
    res = client.post(f"/api/resumes/{r['id']}/review", json={}, headers=h)
    assert res.status_code == 502 and "not logged in" in res.json()["detail"]


def test_claude_code_provider_parsing(monkeypatch):
    """The CLI wrapper reads structured_output and treats is_error as a failure even on exit 0."""
    llm = ClaudeCodeLLM("claude", "sonnet", 30)
    monkeypatch.setattr("app.llm.shutil.which", lambda _: "/usr/bin/claude")
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["input"] = cmd, kw.get("input")
        return sp.CompletedProcess(cmd, 0, stdout=_json.dumps({"is_error": False, "structured_output": {"a": 1}}), stderr="")

    monkeypatch.setattr("app.llm.subprocess.run", fake_run)
    assert llm.complete_json("sys", "PROMPT", {"type": "object"}) == {"a": 1}
    assert "--json-schema" in seen["cmd"] and seen["input"] == "PROMPT"
    assert seen["cmd"][seen["cmd"].index("--tools") + 1] == ""

    monkeypatch.setattr(
        "app.llm.subprocess.run",
        lambda cmd, **kw: sp.CompletedProcess(cmd, 0, stdout=_json.dumps({"is_error": True, "result": "Not logged in"}), stderr=""),
    )
    with pytest.raises(LLMError, match="Not logged in"):
        llm.complete_json("sys", "p", {"type": "object"})


# ---------------- regressions found in the cross-check ----------------
class MalformedLLM(FakeLLM):
    def complete_json(self, system, prompt, schema, **kw):
        if "tailored_resume" in schema["properties"]:
            return {"tailored_resume": ""}  # empty core content
        if "overall_score" in schema["properties"]:
            return {"overall_score": 250, "issues": [{"problem": "p", "severity": "urgent"}]}
        return {"subject": "only a subject"}  # cover letter without a body


def _app_with_resume(client, h, jd="JD text"):
    base = client.post("/api/resumes", json={"name": "base", "content": "resume"}, headers=h).json()
    a = client.post("/api/applications", json={"company": "Adobe", "role": "MTS", "jd_text": jd,
                                               "resume_version_id": base["id"]}, headers=h).json()
    return base, a


def test_malformed_ai_output_is_rejected_and_not_stored(client):
    app.dependency_overrides[get_llm] = lambda: MalformedLLM()
    h = register(client)
    base, a = _app_with_resume(client, h)
    r = client.post(f"/api/applications/{a['id']}/tailor", json={"resume_id": base["id"]}, headers=h)
    assert r.status_code == 502 and "incomplete" in r.json()["detail"]
    assert client.post(f"/api/applications/{a['id']}/cover-letter", json={}, headers=h).status_code == 502
    assert client.get(f"/api/applications/{a['id']}/ai-outputs", headers=h).json() == []
    assert len(client.get("/api/resumes", headers=h).json()) == 1  # no half-made tailored version
    # out-of-range scores / unknown enum values: the review is rejected rather than stored
    assert client.post(f"/api/resumes/{base['id']}/review", json={}, headers=h).status_code == 502


def test_scores_are_clamped_and_missing_lists_default(client):
    class Sloppy(FakeLLM):
        def complete_json(self, system, prompt, schema, **kw):
            return {"overall_score": 140, "summary": "s", "issues": [{"problem": "no skills section"}]}
    app.dependency_overrides[get_llm] = lambda: Sloppy()
    h = register(client)
    base, _ = _app_with_resume(client, h)
    rev = client.post(f"/api/resumes/{base['id']}/review", json={}, headers=h).json()["review"]
    assert rev["overall_score"] == 100 and rev["strengths"] == [] and rev["issues"][0]["severity"] == "medium"


def test_editing_resume_content_clears_stale_review(client, h, fake_llm):
    base, _ = _app_with_resume(client, h)
    assert client.post(f"/api/resumes/{base['id']}/review", json={}, headers=h).json()["review"]
    same = client.put(f"/api/resumes/{base['id']}", json={"name": "renamed", "content": "resume"}, headers=h).json()
    assert same["review"] is not None  # renaming keeps it
    changed = client.put(f"/api/resumes/{base['id']}", json={"name": "renamed", "content": "new text"}, headers=h).json()
    assert changed["review"] is None


def test_claude_code_mode_serves_only_the_owner(client):
    class CC(FakeLLM):
        name = "claude_code"
    app.dependency_overrides[get_llm] = lambda: CC()
    owner = register(client, "owner@example.com")
    friend = register(client, "friend@example.com")
    assert client.get("/api/ai/status", headers=owner).json()["available"] is True
    st = client.get("/api/ai/status", headers=friend).json()
    assert st["available"] is False and "anthropic_api" in st["detail"]
    for h, expected in ((owner, 200), (friend, 403)):
        base, a = _app_with_resume(client, h)
        assert client.post(f"/api/resumes/{base['id']}/review", json={}, headers=h).status_code == expected
        assert client.post(f"/api/applications/{a['id']}/prep", json={}, headers=h).status_code == expected


def test_api_provider_serves_everyone(client):
    class API(FakeLLM):
        name = "anthropic_api"
    app.dependency_overrides[get_llm] = lambda: API()
    register(client, "owner@example.com")
    friend = register(client, "friend@example.com")
    base, _ = _app_with_resume(client, friend)
    assert client.post(f"/api/resumes/{base['id']}/review", json={}, headers=friend).status_code == 200


# ----- the real CLI wrapper, against a stand-in `claude` executable (POSIX shell script) -----
needs_posix = pytest.mark.skipif(sys.platform == "win32", reason="uses a shell-script stand-in for claude")

FAKE_CLI = r"""#!/bin/sh
# Stand-in for the claude CLI. Records argv and stdin, then behaves according to $FAKE_MODE.
printf '%s\n' "$@" > "$FAKE_LOG.args"
cat > "$FAKE_LOG.stdin"
for a in "$@"; do
  if [ "$a" = "--json-schema" ] && [ "$FAKE_MODE" = "ancient" ]; then
    echo "error: unknown option '--json-schema'" >&2; exit 1
  fi
done
case "$FAKE_MODE" in
  notloggedin) printf '{"is_error":true,"result":"Not logged in · Please run /login"}' ;;
  badbytes) printf '{"is_error":false,"structured_output":{"a":"caf\377"}}' ;;
  *) printf '{"is_error":false,"subtype":"success","structured_output":{"a":"ok"}}' ;;
esac
"""


@pytest.fixture()
def fake_cli(tmp_path, monkeypatch):
    exe = tmp_path / "claude"
    exe.write_text(FAKE_CLI)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "call"
    monkeypatch.setenv("FAKE_LOG", str(log))
    return str(exe), log


@needs_posix
def test_cli_wrapper_keeps_long_text_out_of_argv(fake_cli, monkeypatch):
    exe, log = fake_cli
    monkeypatch.setenv("FAKE_MODE", "ok")
    system = "Line one.\nLine two with \"quotes\" & <angle> brackets and 50% off."
    prompt = "<resume>\nNaïve café résumé → ₹10 LPA\n</resume>"
    out = ClaudeCodeLLM(exe, "sonnet", 30).complete_json(system, prompt, {"type": "object"})
    assert out == {"a": "ok"}
    args = (log.parent / "call.args").read_text(encoding="utf-8").splitlines()
    assert all("\n" not in a for a in args)            # nothing multi-line on the command line
    assert "--system-prompt-file" in args and "--system-prompt" not in args
    assert "--safe-mode" in args and "--strict-mcp-config" in args
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--model") + 1] == "sonnet"
    assert (log.parent / "call.stdin").read_text(encoding="utf-8") == prompt  # unicode survives the pipe


@needs_posix
def test_cli_wrapper_error_messages(fake_cli, monkeypatch):
    exe, _ = fake_cli
    monkeypatch.setenv("FAKE_MODE", "ancient")
    with pytest.raises(LLMError, match="claude update"):
        ClaudeCodeLLM(exe, None, 30).complete_json("s", "p", {"type": "object"})
    monkeypatch.setenv("FAKE_MODE", "notloggedin")
    with pytest.raises(LLMError, match="Not logged in"):
        ClaudeCodeLLM(exe, None, 30).complete_json("s", "p", {"type": "object"})
    monkeypatch.setenv("FAKE_MODE", "badbytes")  # invalid UTF-8 from the CLI must not crash the server
    assert ClaudeCodeLLM(exe, None, 30).complete_json("s", "p", {"type": "object"})["a"].startswith("caf")


def test_missing_cli_is_a_clear_error():
    llm = ClaudeCodeLLM("definitely-not-installed-claude", None, 5)
    ok, detail = llm.status()
    assert ok is False and "CLAUDE_CODE_BIN" in detail
    with pytest.raises(LLMError, match="not found"):
        llm.complete_json("s", "p", {"type": "object"})


def test_schemas_are_strict_friendly():
    """Every object in every schema closes additionalProperties and lists all its properties as required."""
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False
                assert set(node["required"]) == set(node["properties"])
            assert "minimum" not in node and "maximum" not in node
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for answer in (M.ReviewOut, M.TailorOut, M.CoverOut, M.AnswerOut, M.PrepOut, M.EmailBatchOut, M.TitlesOut, M.MatchOut, M.PayOut,
                   M.JDOut, M.OutreachOut):
        walk(M.schema(answer))
        assert len(json.dumps(M.schema(answer))) < 4000  # stays far below Windows' 8191-char cmd.exe limit
    about = [M.schema(answer)["properties"]["jobs"]["items"]["properties"] for answer in (M.MatchOut, M.PayOut)]
    # In the order they're asked for: the score before what explains it, the level before the amounts.
    assert [list(a) for a in about] == [["id", "score", "summary", "reasons", "gaps"], ["id", "level", "lpa_low", "lpa_high"]]
    assert about[0]["gaps"] == {"type": "array", "items": {"type": "string"}} and about[1]["lpa_low"] == {"type": ["number", "null"]}
