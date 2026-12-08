"""End-to-end check of the configured AI provider.

Run from the backend folder:  python -m app.check_ai
It reads the same .env as the server and makes one small real request.
"""

import sys
import time

from .config import get_settings
from .llm import LLMError, get_llm

SCHEMA = {
    "type": "object",
    "properties": {"rewritten": {"type": "string"}, "score": {"type": "integer"}},
    "required": ["rewritten", "score"],
    "additionalProperties": False,
}


def main() -> int:
    s = get_settings()
    llm = get_llm()
    print(f"Provider: {llm.name}" + (f" (model: {s.claude_code_model})" if llm.name == "claude_code" else ""))
    ok, detail = llm.status()
    print(("  ok    " if ok else "  FAIL  ") + detail)
    if not ok:
        return 1
    print("  Sending one small test request...")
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
        return 1
    print(f"  ok    reply in {time.time() - started:.0f}s: {out}")
    print("AI features are ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
