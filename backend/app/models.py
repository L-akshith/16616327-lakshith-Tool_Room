from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

# ---- Status constants -------------------------------------------------------
GAUGE_AVAILABLE = "AVAILABLE"
GAUGE_ISSUED = "ISSUED"
GAUGE_RESERVED = "RESERVED"
GAUGE_CALIBRATION = "CALIBRATION"
GAUGE_DAMAGED = "DAMAGED"
GAUGE_STATUSES = [
    GAUGE_AVAILABLE,
    GAUGE_ISSUED,
    GAUGE_RESERVED,
    GAUGE_CALIBRATION,
    GAUGE_DAMAGED,
]

RES_ACTIVE = "ACTIVE"
RES_FULFILLED = "FULFILLED"
RES_CANCELLED = "CANCELLED"

TXN_ISSUE = "ISSUE"
TXN_RETURN = "RETURN"
TXN_UNDO = "UNDO"

ITEM_GAUGE = "GAUGE"
ITEM_TOOL = "TOOL"

TXN_ACTIVE = "ACTIVE"
TXN_UNDONE = "UNDONE"

ROLE_CLERK = "CLERK"
ROLE_SUPERVISOR = "SUPERVISOR"


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True)
    badge: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    exit_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_no: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    machine: Mapped[str] = mapped_column(String(30))
    part_no: Mapped[str] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Gauge(Base):
    __tablename__ = "gauges"

    id: Mapped[int] = mapped_column(primary_key=True)
    gauge_id: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(120))
    serial_number: Mapped[str] = mapped_column(String(60))
    calibration_expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=GAUGE_AVAILABLE, index=True)
    calibration_sent_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CuttingTool(Base):
    __tablename__ = "cutting_tools"

    id: Mapped[int] = mapped_column(primary_key=True)
    tool_id: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(120))
    stock: Mapped[int] = mapped_column(Integer, default=0)
    min_stock: Mapped[int] = mapped_column(Integer, default=0)


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        # At the database level: at most one ACTIVE reservation per gauge.
        Index(
            "uq_active_reservation_per_gauge",
            "gauge_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    gauge_id: Mapped[int] = mapped_column(ForeignKey("gauges.id"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    reserved_for_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default=RES_ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Transaction(Base):
    """Append-only ledger of physical item movements (issues, returns, undos)."""

    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    txn_type: Mapped[str] = mapped_column(String(10), index=True)
    item_type: Mapped[str] = mapped_column(String(10), index=True)
    gauge_id: Mapped[int | None] = mapped_column(ForeignKey("gauges.id"), nullable=True, index=True)
    tool_id: Mapped[int | None] = mapped_column(ForeignKey("cutting_tools.id"), nullable=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    qty: Mapped[int] = mapped_column(Integer, default=1)
    good_qty: Mapped[int] = mapped_column(Integer, default=0)
    worn_qty: Mapped[int] = mapped_column(Integer, default=0)
    consumed_qty: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default=TXN_ACTIVE, index=True)
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id"), nullable=True)
    reservation_id: Mapped[int | None] = mapped_column(ForeignKey("reservations.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    actor: Mapped[str] = mapped_column(String(80), default="Tool Room Clerk")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditLog(Base):
    """Append-only audit trail. Rows are never updated or deleted."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    user: Mapped[str] = mapped_column(String(80))
    operator: Mapped[str] = mapped_column(String(120), default="—")
    item: Mapped[str] = mapped_column(String(160), default="—")
    action: Mapped[str] = mapped_column(String(40), index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    related_txn_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class User(Base):
    """Application login account (tool-room staff). Separate from shop-floor operators."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(20), default=ROLE_CLERK)  # CLERK | SUPERVISOR
    password_hash: Mapped[str] = mapped_column(String(128))
    password_salt: Mapped[str] = mapped_column(String(64))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UserSession(Base):
    """Server-side login sessions. Only the SHA-256 hash of the bearer token is stored."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LoginAttempt(Base):
    """Failed sign-in attempts, used for brute-force rate limiting (rolling 15-minute window)."""

    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), index=True)
    ip_address: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
