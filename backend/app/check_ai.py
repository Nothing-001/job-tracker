"""End-to-end check of the configured AI provider.

Run from the backend folder:  python -m app.check_ai
It reads the same .env as the server and makes one small real request to each provider: the main one
(Claude Code or the Anthropic API) and every free backup that has a key.
"""

import sys
import time

from .config import get_settings
from .llm import LLMChain, LLMError, get_llm
from .textutil import console_safe

SCHEMA = {
    "type": "object",
    "properties": {"rewritten": {"type": "string"}, "score": {"type": "integer"}},
    "required": ["rewritten", "score"],
    "additionalProperties": False,
}


def try_one(llm) -> bool:
    ok, detail = llm.status()
    print(("  ok    " if ok else "  --    ") + detail)
    if not ok:
        return False
    started = time.time()
    try:
        out = llm.complete_json(
            "You review resume bullets. Never invent facts.",
            "Rewrite this bullet to be concise and give the original a 0-100 score:\n"
            "'Was responsible for working on making a web dashboard for tracking things'",
            SCHEMA,
            task="check",
        )
    except LLMError as e:
        print(f"  FAIL  {e}")
        return False
    print(f"  ok    reply in {time.time() - started:.0f}s: {out}")
    return True


def main() -> int:
    console_safe()
    s = get_settings()
    llm = get_llm()
    members = llm.members if isinstance(llm, LLMChain) else [llm]
    working = 0
    for i, m in enumerate(members):
        what = "Main AI" if i == 0 else f"Backup {i}"
        print(f"{what}: {getattr(m, 'label', m.name)}" + (f" (model: {s.claude_code_model})" if m.name == "claude_code" else ""))
        working += try_one(m)
    if len(members) == 1:
        print("No free backups are set up (GROQ_API_KEY, OPENROUTER_API_KEY, CLOUDFLARE_API_TOKEN in backend/.env).")
    print(f"{working} of {len(members)} AI provider{'s' if len(members) != 1 else ''} answered.")
    return 0 if working else 1


if __name__ == "__main__":
    sys.exit(main())
