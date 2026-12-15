from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import services
from ..auth import get_current_user
from ..database import get_db

router = APIRouter(prefix="/api", tags=["audit"], dependencies=[Depends(get_current_user)])


@router.get("/audit")
def audit(
    action: str | None = None,
    operator: str | None = None,
    user: str | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 500,
    db: Session = Depends(get_db),
):
    return services.list_audit(db, action, operator, user, q, date_from, date_to, limit)
