from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import clock, services
from ..auth import get_current_user, require_supervisor
from ..database import get_db
from ..models import User
from ..schemas import GaugeCreate, GaugeUpdate, ToolCreate, ToolUpdate

# Every route on this router requires a signed-in user (see auth.get_current_user).
router = APIRouter(prefix="/api", tags=["inventory"], dependencies=[Depends(get_current_user)])


@router.get("/meta")
def meta():
    return {
        "business_date": clock.today_ist().isoformat(),
        "business_date_mode": "reference" if clock._override() not in ("", "today", "live") else "live",
        "reference_date": clock.DEFAULT_BUSINESS_DATE,
    }


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db)):
    return services.dashboard(db)


@router.get("/gauges")
def get_gauges(search: str | None = None, status: str | None = None, db: Session = Depends(get_db)):
    return {"items": services.list_gauges(db, search, status)}


@router.post("/gauges", status_code=201)
def add_gauge(payload: GaugeCreate, db: Session = Depends(get_db), user: User = Depends(require_supervisor)):
    payload.actor = user.name  # audit user comes from the signed-in session, never the client body
    return services.create_gauge(db, payload)


@router.patch("/gauges/{gauge_pk}")
def edit_gauge(gauge_pk: int, payload: GaugeUpdate, db: Session = Depends(get_db), user: User = Depends(require_supervisor)):
    payload.actor = user.name
    return services.update_gauge(db, gauge_pk, payload)


@router.get("/cutting-tools")
def get_tools(search: str | None = None, db: Session = Depends(get_db)):
    return {"items": services.list_tools(db, search)}


@router.post("/cutting-tools", status_code=201)
def add_tool(payload: ToolCreate, db: Session = Depends(get_db), user: User = Depends(require_supervisor)):
    payload.actor = user.name
    return services.create_tool(db, payload)


@router.patch("/cutting-tools/{tool_pk}")
def edit_tool(tool_pk: int, payload: ToolUpdate, db: Session = Depends(get_db), user: User = Depends(require_supervisor)):
    payload.actor = user.name
    return services.update_tool(db, tool_pk, payload)


@router.get("/employees")
def get_employees(db: Session = Depends(get_db)):
    return {"items": services.list_employees(db)}


@router.get("/jobs")
def get_jobs(db: Session = Depends(get_db)):
    return {"items": services.list_jobs(db)}
