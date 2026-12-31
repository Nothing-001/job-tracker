"""End-to-end check of the configured AI provider.

Run from the backend folder:  python -m app.check_ai
It reads the same .env as the server and makes one small real request to each model of each provider: the main one
(Claude Code or the Anthropic API) and every free backup that has a key.
"""

import sys
import time

from pydantic import BaseModel

from .ai_models import schema
from .commands import asked
from .llm import LLMError, get_llm
from .textutil import console_safe


class Rewritten(BaseModel):
    rewritten: str
    score: int


def try_one(llm) -> bool:
    """One small request to each model a provider answers with: a backup judges with one and writes with another."""
    ok, detail = llm.status()
    print(("  ok    " if ok else "  --    ") + detail)
    if not ok:
        return False
    for model, task in {llm.model_for(task): task for task in ("match", "answer")}.items():
        started = time.time()
        try:
            out = llm.complete_json(
                "You review resume bullets. Never invent facts.",
                "Rewrite this bullet to be concise and give the original a 0-100 score:\n"
                "'Was responsible for working on making a web dashboard for tracking things'",
                schema(Rewritten),
                task=task,
            )
        except LLMError as e:
            print(f"  FAIL  {model}: {e}")
            ok = False
        else:
            print(f"  ok    {model}: reply in {time.time() - started:.0f}s: {out}")
    return ok


def main() -> int:
    console_safe()
    members = get_llm().members
    working = 0
    for i, m in enumerate(members):
        what = "Main AI" if i == 0 else f"Backup {i}"
        print(f"{what}: {m.label}")
        working += try_one(m)
    if len(members) == 1:
        print("No free backups are set up (GROQ_API_KEY, OPENROUTER_API_KEY, CLOUDFLARE_API_TOKEN in backend/.env).")
    print(f"{working} of {len(members)} AI provider{'s' if len(members) != 1 else ''} answered.")
    return 0 if working else 1


if __name__ == "__main__":
    asked(__doc__)
    sys.exit(main())
