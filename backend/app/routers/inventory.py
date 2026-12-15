from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import clock, services
from ..database import get_db
from ..schemas import GaugeCreate, GaugeUpdate, ToolCreate, ToolUpdate

router = APIRouter(prefix="/api", tags=["inventory"])


@router.get("/meta")
def meta():
    return {
        "business_date": clock.today_ist().isoformat(),
        "business_date_mode": "reference" if clock._override() not in ("", "today", "live") else "live",
        "reference_date": clock.DEFAULT_BUSINESS_DATE,
        "default_actor": "Tool Room Clerk",
    }


@router.get("/health")
def health():
    return {"status": "ok", "business_date": clock.today_ist().isoformat()}


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db)):
    return services.dashboard(db)


@router.get("/gauges")
def get_gauges(search: str | None = None, status: str | None = None, db: Session = Depends(get_db)):
    return {"items": services.list_gauges(db, search, status)}


@router.post("/gauges", status_code=201)
def add_gauge(payload: GaugeCreate, db: Session = Depends(get_db)):
    return services.create_gauge(db, payload)


@router.patch("/gauges/{gauge_pk}")
def edit_gauge(gauge_pk: int, payload: GaugeUpdate, db: Session = Depends(get_db)):
    return services.update_gauge(db, gauge_pk, payload)


@router.get("/cutting-tools")
def get_tools(search: str | None = None, db: Session = Depends(get_db)):
    return {"items": services.list_tools(db, search)}


@router.post("/cutting-tools", status_code=201)
def add_tool(payload: ToolCreate, db: Session = Depends(get_db)):
    return services.create_tool(db, payload)


@router.patch("/cutting-tools/{tool_pk}")
def edit_tool(tool_pk: int, payload: ToolUpdate, db: Session = Depends(get_db)):
    return services.update_tool(db, tool_pk, payload)


@router.get("/employees")
def get_employees(db: Session = Depends(get_db)):
    return {"items": services.list_employees(db)}


@router.get("/jobs")
def get_jobs(db: Session = Depends(get_db)):
    return {"items": services.list_jobs(db)}
