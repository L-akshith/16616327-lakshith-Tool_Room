from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import services
from ..auth import get_current_user, require_supervisor
from ..database import get_db
from ..models import User
from ..schemas import CancelRequest, IssueRequest, ReservationCreate, ReturnRequest, UndoRequest

# Every route on this router requires a signed-in user.
router = APIRouter(prefix="/api", tags=["operations"], dependencies=[Depends(get_current_user)])


@router.post("/issue")
def issue(payload: IssueRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    payload.actor = user.name  # server-side identity for the audit trail
    return services.issue_item(db, payload)


@router.post("/returns")
def returns(payload: ReturnRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    payload.actor = user.name
    return services.return_items(db, payload)


@router.post("/transactions/{txn_id}/undo")
def undo(txn_id: int, payload: UndoRequest, db: Session = Depends(get_db), user: User = Depends(require_supervisor)):
    payload.actor = user.name
    return services.undo_transaction(db, txn_id, payload)


@router.get("/transactions")
def transactions(item_type: str | None = None, status: str | None = None, limit: int = 200, db: Session = Depends(get_db)):
    return {"items": services.list_transactions(db, item_type, status, limit)}


@router.get("/reservations")
def reservations(status: str | None = "ACTIVE", db: Session = Depends(get_db)):
    return {"items": services.list_reservations(db, status)}


@router.post("/reservations", status_code=201)
def add_reservation(payload: ReservationCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    payload.actor = user.name
    return services.create_reservation(db, payload)


@router.post("/reservations/{res_id}/cancel")
def cancel(res_id: int, payload: CancelRequest, db: Session = Depends(get_db), user: User = Depends(require_supervisor)):
    payload.actor = user.name
    return services.cancel_reservation(db, res_id, payload)
