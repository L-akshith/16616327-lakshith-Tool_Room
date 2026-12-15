from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

DEFAULT_ACTOR = "Tool Room Clerk"


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)  # full policy checked in auth.validate_password


class IssueRequest(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    employee: str = Field(min_length=1, max_length=80, description="Operator badge or name")
    job_no: str = Field(min_length=1, max_length=30)
    qty: int = Field(default=1, ge=1, le=100000)
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)
    notes: str | None = Field(default=None, max_length=500)


class ReturnItem(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    # Tools: good + worn + consumed must equal the returned quantity.
    good: int = Field(default=0, ge=0)
    worn: int = Field(default=0, ge=0)
    consumed: int = Field(default=0, ge=0)
    # Gauges only: what happens to the gauge after return.
    condition: Literal["AVAILABLE", "DAMAGED", "CALIBRATION"] = "AVAILABLE"


class ReturnRequest(BaseModel):
    items: list[ReturnItem] = Field(min_length=1, max_length=100)
    employee: str = Field(min_length=1, max_length=80)
    job_no: str | None = Field(default=None, max_length=30)
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)
    notes: str | None = Field(default=None, max_length=500)


class UndoRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)


class ReservationCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40, description="Gauge ID / barcode")
    employee: str = Field(min_length=1, max_length=80)
    job_no: str | None = Field(default=None, max_length=30)
    reserved_for_date: date
    notes: str | None = Field(default=None, max_length=500)
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)


class CancelRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)


class GaugeCreate(BaseModel):
    gauge_id: str = Field(min_length=2, max_length=30)
    description: str = Field(min_length=2, max_length=120)
    serial_number: str = Field(min_length=1, max_length=60)
    calibration_expiry: date | None = None
    status: Literal["AVAILABLE", "CALIBRATION", "DAMAGED"] = "AVAILABLE"
    calibration_sent_date: date | None = None
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)


class GaugeUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=60)
    calibration_expiry: date | None = None
    calibration_sent_date: date | None = None
    status: Literal["AVAILABLE", "CALIBRATION", "DAMAGED"] | None = None
    reason: str = Field(min_length=3, max_length=500)
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)


class ToolCreate(BaseModel):
    tool_id: str = Field(min_length=2, max_length=30)
    description: str = Field(min_length=2, max_length=120)
    stock: int = Field(ge=0)
    min_stock: int = Field(ge=0)
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)


class ToolUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=120)
    min_stock: int | None = Field(default=None, ge=0)
    new_stock: int | None = Field(default=None, ge=0, description="Physical stock count after correction")
    reason: str = Field(min_length=3, max_length=500)
    actor: str = Field(default=DEFAULT_ACTOR, max_length=80)
