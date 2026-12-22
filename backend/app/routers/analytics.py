from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas import Analytics
from ..security import get_current_user
from ..services import analytics as A

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("", response_model=Analytics)
def analytics(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return A.summary(db, user)
