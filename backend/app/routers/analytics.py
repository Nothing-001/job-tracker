from fastapi import APIRouter

from ..access import Db, Me
from ..schemas import Analytics
from ..services import analytics as A

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("", response_model=Analytics)
def analytics(db: Db, user: Me):
    return A.summary(db, user)
