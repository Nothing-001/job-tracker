from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Application, ResumeVersion, User
from ..owner import require_owner
from ..ratelimit import limiter
from ..schemas import ResumeIn, ResumeOut
from ..security import get_current_user
from ..services.latex import LatexError, compile_pdf, find_compiler, is_latex

router = APIRouter(prefix="/api/resumes", tags=["resumes"])


def get_owned_resume(db: Session, user: User, resume_id: int) -> ResumeVersion:
    r = db.get(ResumeVersion, resume_id)
    if r is None or r.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume version not found")
    return r


@router.get("", response_model=list[ResumeOut])
def list_resumes(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.scalars(
        select(ResumeVersion).where(ResumeVersion.user_id == user.id).order_by(ResumeVersion.id)
    ).all()


@router.post("", response_model=ResumeOut, status_code=status.HTTP_201_CREATED)
def create_resume(body: ResumeIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = ResumeVersion(user_id=user.id, **body.model_dump())
    db.add(r)
    db.commit()
    return r


@router.put("/{resume_id}", response_model=ResumeOut)
def update_resume(
    resume_id: int, body: ResumeIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    r = get_owned_resume(db, user, resume_id)
    if body.content != r.content:
        r.review = None  # the stored review scored the old text
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    db.commit()
    return r


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(resume_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = get_owned_resume(db, user, resume_id)
    # Detach explicitly: SQLite ignores ON DELETE SET NULL unless foreign keys are enabled.
    for app in db.scalars(select(Application).where(Application.resume_version_id == r.id)):
        app.resume_version_id = None
    pdf = pdf_file(r)
    db.delete(r)
    db.commit()
    if pdf:
        pdf.unlink(missing_ok=True)


# ------------------------------------------------------------------ PDFs
def _user_dir(user_id: int) -> Path:
    d = get_settings().data_path / "users" / str(user_id) / "resumes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pdf_file(r: ResumeVersion) -> Path | None:
    if not r.pdf_path:
        return None
    base = get_settings().data_path.resolve()
    p = (base / r.pdf_path).resolve()
    if base not in p.parents or not p.exists():  # never follow a stored path outside DATA_DIR
        return None
    return p


def _save_pdf(r: ResumeVersion, data: bytes) -> None:
    path = _user_dir(r.user_id) / f"{r.id}.pdf"
    path.write_bytes(data)
    r.pdf_path = str(path.relative_to(get_settings().data_path))


@router.post("/{resume_id}/pdf", response_model=ResumeOut)
async def upload_pdf(
    resume_id: int, file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    r = get_owned_resume(db, user, resume_id)
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"PDF is larger than {limit // 1_000_000} MB.")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "That file isn't a PDF.")
    _save_pdf(r, data)
    db.commit()
    return r


@router.post("/{resume_id}/compile", response_model=ResumeOut)
def compile_resume(resume_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_owner(db, user, "Compiling LaTeX")
    limiter.check(f"latex:{user.id}", 20, 3600)
    r = get_owned_resume(db, user, resume_id)
    if not is_latex(r.content):
        raise HTTPException(422, "This version isn't LaTeX. Upload its PDF instead.")
    try:
        _save_pdf(r, compile_pdf(r.content or ""))
    except LatexError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return r


@router.get("/{resume_id}/pdf")
def download_pdf(resume_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = get_owned_resume(db, user, resume_id)
    p = pdf_file(r)
    if p is None:
        raise HTTPException(404, "No PDF for this version yet")
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "-" for ch in r.name).strip() or "resume"
    return FileResponse(p, media_type="application/pdf", filename=f"{safe}.pdf")


@router.get("/latex/status")
def latex_status(user: User = Depends(get_current_user)):
    cmd = find_compiler()
    return {"available": bool(cmd), "compiler": cmd[0] if cmd else None}
