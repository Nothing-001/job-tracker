---
paths:
  - "backend/**/*.py"
  - "backend/{constraints,requirements,requirements-dev}.txt"
  - "backend/pyproject.toml"
---

# The server

- **Schema changes** are numbered Alembic migrations in `backend/app/migrations/versions/` (next: `0017`). From
  `backend`: `.venv\Scripts\alembic revision --autogenerate --rev-id 0017 -m "..."`, then read what it wrote and
  test on SQLite and Postgres.
- **A new module** gets a line in the README's layout, and a count or a default that changes is changed there and in `.env.example` too
  (`tests/test_docs.py` says what's missing).
- **Package versions** are pinned in `backend/constraints.txt`. To upgrade one: `pip install -U`, run the tests,
  then `.venv\Scripts\python -m app.deps --freeze`.
- **Commit before waiting.** SQLite lets one connection write at a time, and another save gives up after 30 seconds, so
  never leave flushed changes uncommitted while a site, the AI or a push service is being asked. A check
  commits after storing, after `closing.track` and after each AI batch (`tests/test_check_in_steps.py`).
- **Say each thing once.** A route asks for `Db`, `Me` and `AnyAI` or `MyAI` (`access.py`). A feature asks the AI with
  `llm.ask(system, prompt, Shape, task)`; the shape (`ai_models.py`) also makes the schema that's sent. A source reader uses
  `get_json`, `get_xml` and the helpers in `sources/base.py`. A column's type comes from its annotation (`db.Base`). Work
  that runs in the background takes its turn through `services/background.py`, except the thread that follows a form's window
  (`form_answers.follow`): it lives as long as the window, and a check would have to wait for it. A round still ahead of you is
  `pipeline.STILL_ON`, for the Upcoming page, the board, the morning summary and the calendar alike.
- **Layers** (`tests/test_layers.py`): routes read the request and shape the answer, services do the work and know nothing
  about requests, and site readers never touch the database. A service says what went wrong with `app/errors.py`.
