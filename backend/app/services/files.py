"""Files kept for each account, under DATA_DIR/users/<id>: resume PDFs, what form filling hands to its browser, and what companies
paid at your campus."""

import shutil
from pathlib import Path

from ..config import get_settings
from ..models import ResumeVersion
from .latex import is_latex
from .typeset import typeset


def _account(user_id: int) -> Path:
    return get_settings().data_path / "users" / str(user_id)


def folder(user_id: int, kind: str) -> Path:
    d = _account(user_id) / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


def campus_pay(user_id: int) -> Path:
    """What companies paid at your campus, if you have a list of it (campus.py)."""
    return _account(user_id) / "campus-pay.csv"


def delete_all(user_id: int) -> None:
    shutil.rmtree(_account(user_id), ignore_errors=True)


def attached_pdf(r: ResumeVersion) -> Path | None:
    if not r.pdf_path:
        return None
    base = get_settings().data_path.resolve()
    p = (base / r.pdf_path).resolve()
    if base not in p.parents or not p.exists():  # never follow a stored path outside DATA_DIR
        return None
    return p


def attach_pdf(r: ResumeVersion, data: bytes) -> None:
    path = folder(r.user_id, "resumes") / f"{r.id}.pdf"
    path.write_bytes(data)
    r.pdf_path = str(path.relative_to(get_settings().data_path))


def pdf_of(r: ResumeVersion) -> bytes | None:
    """A version's PDF: the one attached to it, else one made from its text there and then, so it always says what the text
    says. None when there's nothing to make one from: no text, or LaTeX that hasn't been compiled."""
    attached = attached_pdf(r)
    if attached:
        return attached.read_bytes()
    return typeset(r.content) if r.content and r.content.strip() and not is_latex(r.content) else None


def pdf_to_send(r: ResumeVersion) -> Path | None:
    """The same as a file, under the name an employer should see, for an application form to upload."""
    data = pdf_of(r)
    if data is None:
        return None
    path = folder(r.user_id, "autofill") / r.pdf_name
    path.write_bytes(data)
    return path
