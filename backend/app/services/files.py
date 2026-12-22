"""Files kept for each account, under DATA_DIR/users/<id>: resume PDFs, and what form filling hands to its browser."""

import shutil
from pathlib import Path

from ..config import get_settings
from ..models import ResumeVersion


def _account(user_id: int) -> Path:
    return get_settings().data_path / "users" / str(user_id)


def folder(user_id: int, kind: str) -> Path:
    d = _account(user_id) / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


def delete_all(user_id: int) -> None:
    shutil.rmtree(_account(user_id), ignore_errors=True)


def resume_pdf(r: ResumeVersion) -> Path | None:
    if not r.pdf_path:
        return None
    base = get_settings().data_path.resolve()
    p = (base / r.pdf_path).resolve()
    if base not in p.parents or not p.exists():  # never follow a stored path outside DATA_DIR
        return None
    return p


def save_resume_pdf(r: ResumeVersion, data: bytes) -> None:
    path = folder(r.user_id, "resumes") / f"{r.id}.pdf"
    path.write_bytes(data)
    r.pdf_path = str(path.relative_to(get_settings().data_path))
