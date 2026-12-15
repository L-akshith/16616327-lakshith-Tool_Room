from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import services
from ..database import get_db
from ..schemas import CancelRequest, IssueRequest, ReservationCreate, ReturnRequest, UndoRequest

router = APIRouter(prefix="/api", tags=["operations"])


@router.post("/issue")
def issue(payload: IssueRequest, db: Session = Depends(get_db)):
    return services.issue_item(db, payload)


@router.post("/returns")
def returns(payload: ReturnRequest, db: Session = Depends(get_db)):
    return services.return_items(db, payload)


@router.post("/transactions/{txn_id}/undo")
def undo(txn_id: int, payload: UndoRequest, db: Session = Depends(get_db)):
    return services.undo_transaction(db, txn_id, payload)


@router.get("/transactions")
def transactions(item_type: str | None = None, status: str | None = None, limit: int = 200, db: Session = Depends(get_db)):
    return {"items": services.list_transactions(db, item_type, status, limit)}


@router.get("/reservations")
def reservations(status: str | None = "ACTIVE", db: Session = Depends(get_db)):
    return {"items": services.list_reservations(db, status)}


@router.post("/reservations", status_code=201)
def add_reservation(payload: ReservationCreate, db: Session = Depends(get_db)):
    return services.create_reservation(db, payload)


@router.post("/reservations/{res_id}/cancel")
def cancel(res_id: int, payload: CancelRequest, db: Session = Depends(get_db)):
    return services.cancel_reservation(db, res_id, payload)
