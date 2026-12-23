from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select

from ..access import Db, Me, owned
from ..config import get_settings
from ..models import ResumeVersion
from ..owner import require_owner
from ..ratelimit import limiter
from ..schemas import ResumeIn, ResumeOut
from ..services import files
from ..services.latex import compile_pdf, find_compiler, is_latex

router = APIRouter(prefix="/api/resumes", tags=["resumes"])


@router.get("", response_model=list[ResumeOut])
def list_resumes(db: Db, user: Me):
    return db.scalars(
        select(ResumeVersion).where(ResumeVersion.user_id == user.id).order_by(ResumeVersion.id)
    ).all()


@router.post("", response_model=ResumeOut, status_code=status.HTTP_201_CREATED)
def create_resume(body: ResumeIn, db: Db, user: Me):
    r = ResumeVersion(user_id=user.id, **body.model_dump())
    db.add(r)
    db.commit()
    return r


@router.put("/{resume_id}", response_model=ResumeOut)
def update_resume(resume_id: int, body: ResumeIn, db: Db, user: Me):
    r = owned(db, user, ResumeVersion, resume_id)
    if body.content != r.content:
        r.review = None  # the stored review scored the old text
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    db.commit()
    return r


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(resume_id: int, db: Db, user: Me):
    r = owned(db, user, ResumeVersion, resume_id)
    pdf = files.attached_pdf(r)
    db.delete(r)
    db.commit()
    if pdf:
        pdf.unlink(missing_ok=True)


# ------------------------------------------------------------------ PDFs
@router.post("/{resume_id}/pdf", response_model=ResumeOut)
async def upload_pdf(resume_id: int, db: Db, user: Me, file: UploadFile = File(...)):
    r = owned(db, user, ResumeVersion, resume_id)
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"PDF is larger than {limit // 1_000_000} MB.")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "That file isn't a PDF.")
    files.attach_pdf(r, data)
    db.commit()
    return r


@router.delete("/{resume_id}/pdf", response_model=ResumeOut)
def remove_pdf(resume_id: int, db: Db, user: Me):
    """Take the attached PDF off: from then on the version's PDF is made from its text."""
    r = owned(db, user, ResumeVersion, resume_id)
    pdf = files.attached_pdf(r)
    r.pdf_path = None
    db.commit()
    if pdf:
        pdf.unlink(missing_ok=True)
    return r


@router.post("/{resume_id}/compile", response_model=ResumeOut)
def compile_resume(resume_id: int, db: Db, user: Me):
    require_owner(db, user, "Compiling LaTeX")
    limiter.check(f"latex:{user.id}", 20, 3600)
    r = owned(db, user, ResumeVersion, resume_id)
    if not is_latex(r.content):
        raise HTTPException(422, "This version isn't LaTeX: its PDF is made from the text by itself.")
    files.attach_pdf(r, compile_pdf(r.content or ""))
    db.commit()
    return r


@router.get("/{resume_id}/pdf")
def download_pdf(resume_id: int, db: Db, user: Me):
    r = owned(db, user, ResumeVersion, resume_id)
    limiter.check(f"pdf:{user.id}", 120, 3600)
    data = files.pdf_of(r)
    if data is None:
        raise HTTPException(404, "No PDF for this version yet")
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(r.pdf_name)}"})


@router.get("/latex/status")
def latex_status(user: Me):
    cmd = find_compiler()
    return {"available": bool(cmd), "compiler": cmd[0] if cmd else None}
