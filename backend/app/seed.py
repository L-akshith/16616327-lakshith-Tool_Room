"""Seed the exact assessment sample data (reference date 2026-11-10 IST).

Run directly:
    python -m app.seed            # create tables + seed if empty
    python -m app.seed --reset    # drop everything and re-seed (destructive!)
"""
import os
import sys
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock
from .models import (
    GAUGE_AVAILABLE,
    GAUGE_CALIBRATION,
    GAUGE_ISSUED,
    GAUGE_RESERVED,
    ITEM_GAUGE,
    ITEM_TOOL,
    RES_ACTIVE,
    ROLE_CLERK,
    ROLE_SUPERVISOR,
    TXN_ACTIVE,
    TXN_ISSUE,
    AuditLog,
    CuttingTool,
    Employee,
    Gauge,
    Job,
    Reservation,
    Transaction,
    User,
)

SEED_ACTOR = "System (seed)"

# Default application logins (seeded once if missing). Override the initial
# passwords with the environment variables before first start for real use.
DEFAULT_USERS = [
    ("clerk", "Priya Nair", ROLE_CLERK, "TOOLROOM_SEED_CLERK_PASSWORD", "clerk@123"),
    ("supervisor", "Vikram Rao", ROLE_SUPERVISOR, "TOOLROOM_SEED_SUPERVISOR_PASSWORD", "super@123"),
]


def ensure_users(db: Session) -> bool:
    """Create the default login accounts if they do not exist yet. Returns True if any were added."""
    from .auth import hash_password

    created = False
    for username, name, role, env_key, default_password in DEFAULT_USERS:
        if db.scalar(select(User).where(User.username == username)) is not None:
            continue
        password = os.getenv(env_key, default_password)
        pw_hash, salt = hash_password(password)
        db.add(
            User(
                username=username,
                name=name,
                role=role,
                password_hash=pw_hash,
                password_salt=salt,
                active=True,
                created_at=clock.ist_dt(date(2026, 11, 10), 8, 0),
            )
        )
        created = True
    if created:
        db.commit()
    return created


def seed_if_empty(db: Session) -> bool:
    """Seed only when the database has no employees/gauges yet. Returns True if seeded."""
    existing = db.scalar(select(func.count()).select_from(Employee)) or 0
    if existing > 0:
        return False
    seed(db)
    return True


def seed(db: Session) -> None:
    # ---- Employees (exact from brief) --------------------------------------
    ravi = Employee(badge="B-0101", name="Ravi", active=True, exit_date=None)
    meena = Employee(badge="B-0102", name="Meena", active=True, exit_date=None)
    karthik = Employee(badge="B-0103", name="Karthik", active=False, exit_date=date(2026, 10, 10))
    db.add_all([ravi, meena, karthik])

    # ---- Jobs (exact from brief) -------------------------------------------
    j1 = Job(job_no="J-5501", machine="M05", part_no="PN-20417", active=True)
    j2 = Job(job_no="J-5502", machine="M09", part_no="PN-20533", active=True)
    j3 = Job(job_no="J-5503", machine="M17", part_no="PN-20417", active=True)
    db.add_all([j1, j2, j3])
    db.flush()

    seed_ts = clock.ist_dt(date(2026, 11, 10), 8, 0)

    # ---- Gauges (exact from brief) -----------------------------------------
    g1 = Gauge(
        gauge_id="G-001", description="Vernier caliper", serial_number="VC-2231",
        calibration_expiry=date(2026, 11, 8), status=GAUGE_ISSUED, created_at=seed_ts,
    )
    g2 = Gauge(
        gauge_id="G-002", description="Micrometer", serial_number="MM-0412",
        calibration_expiry=date(2026, 11, 28), status=GAUGE_RESERVED, created_at=seed_ts,
    )
    g3 = Gauge(
        gauge_id="G-003", description="Micrometer", serial_number="MM-0413",
        calibration_expiry=date(2026, 11, 10), status=GAUGE_ISSUED, created_at=seed_ts,
    )
    g4 = Gauge(
        gauge_id="G-004", description="Bore gauge", serial_number="BG-0077",
        calibration_expiry=date(2026, 11, 11), status=GAUGE_ISSUED, created_at=seed_ts,
    )
    g5 = Gauge(
        gauge_id="G-005", description="Height gauge", serial_number="HG-0150",
        calibration_expiry=date(2026, 12, 20), status=GAUGE_AVAILABLE, created_at=seed_ts,
    )
    g7 = Gauge(
        gauge_id="G-007", description="Dial indicator", serial_number="DI-0932",
        calibration_expiry=None, status=GAUGE_CALIBRATION,
        calibration_sent_date=date(2026, 11, 5), created_at=seed_ts,
    )
    db.add_all([g1, g2, g3, g4, g5, g7])
    db.flush()

    # ---- Cutting tools (stock = on-hand available quantity) ----------------
    t101 = CuttingTool(tool_id="T-101", description="Carbide drill", stock=12, min_stock=4)
    t102 = CuttingTool(tool_id="T-102", description="End mill", stock=6, min_stock=3)
    t103 = CuttingTool(tool_id="T-103", description="Insert CNMG 120408", stock=40, min_stock=20)
    t104 = CuttingTool(tool_id="T-104", description="Tap M10 x 1.5", stock=3, min_stock=2)
    db.add_all([t101, t102, t103, t104])
    db.flush()

    # ---- Historical ledger entries (preserve sample inconsistencies) -------
    def seed_txn(*, txn_type, item_type, created_at, actor=SEED_ACTOR, notes, **kw) -> Transaction:
        txn = Transaction(
            txn_type=txn_type, item_type=item_type, qty=kw.pop("qty", 1),
            status=TXN_ACTIVE, created_at=created_at, actor=actor, notes=notes, **kw,
        )
        db.add(txn)
        db.flush()
        return txn

    def seed_audit(*, timestamp, action, item, operator, details, related_txn_id=None, reason=None):
        db.add(
            AuditLog(
                timestamp=timestamp, user=SEED_ACTOR, operator=operator, item=item,
                action=action, reason=reason, details=details, related_txn_id=related_txn_id,
            )
        )

    # G-001: issued to Meena on 2026-11-05 (valid at the time; calibration expired 2026-11-08).
    ts = clock.ist_dt(date(2026, 11, 5), 9, 15)
    txn = seed_txn(
        txn_type=TXN_ISSUE, item_type=ITEM_GAUGE, gauge_id=g1.id, employee_id=meena.id, job_id=None,
        created_at=ts, notes="Seeded historical issue (pre-expiry). Now overdue while issued.",
    )
    seed_audit(
        timestamp=ts, action="ISSUE_GAUGE", item="G-001 — Vernier caliper (VC-2231)", operator="Meena (B-0102)",
        details="Seeded historical issue · calibration was valid until 2026-11-08", related_txn_id=txn.id,
    )

    # G-003: issued to Karthik on 2026-10-12 — AFTER his exit date 2026-10-10 (intentional anomaly).
    ts = clock.ist_dt(date(2026, 10, 12), 10, 30)
    txn = seed_txn(
        txn_type=TXN_ISSUE, item_type=ITEM_GAUGE, gauge_id=g3.id, employee_id=karthik.id, job_id=None,
        created_at=ts,
        notes="Seeded historical issue to Karthik (B-0103) after exit date 2026-10-10 — flagged for investigation.",
    )
    seed_audit(
        timestamp=ts, action="ISSUE_GAUGE", item="G-003 — Micrometer (MM-0413)", operator="Karthik (B-0103)",
        details="Seeded historical issue · operator left on 2026-10-10 — flagged for investigation",
        related_txn_id=txn.id,
    )

    # G-004: issued to Ravi on J-5502.
    ts = clock.ist_dt(date(2026, 11, 9), 8, 45)
    txn = seed_txn(
        txn_type=TXN_ISSUE, item_type=ITEM_GAUGE, gauge_id=g4.id, employee_id=ravi.id, job_id=j2.id,
        created_at=ts, notes="Seeded historical issue.",
    )
    seed_audit(
        timestamp=ts, action="ISSUE_GAUGE", item="G-004 — Bore gauge (BG-0077)", operator="Ravi (B-0101)",
        details="Job J-5502 · calibration valid until 2026-11-11", related_txn_id=txn.id,
    )

    # T-101: 2 units issued to Ravi on J-5501 (stock 12 is the remaining on-hand quantity).
    ts = clock.ist_dt(date(2026, 11, 6), 11, 0)
    txn = seed_txn(
        txn_type=TXN_ISSUE, item_type=ITEM_TOOL, tool_id=t101.id, employee_id=ravi.id, job_id=j1.id,
        qty=2, created_at=ts, notes="Seeded historical issue.",
    )
    seed_audit(
        timestamp=ts, action="ISSUE_TOOL", item="T-101 — Carbide drill", operator="Ravi (B-0101)",
        details="Qty 2 · Job J-5501 · stock remaining 12", related_txn_id=txn.id,
    )

    # Reservation: G-002 reserved for Meena on 2026-11-11 (future job J-5503).
    res_ts = clock.ist_dt(date(2026, 11, 9), 16, 20)
    res = Reservation(
        gauge_id=g2.id, employee_id=meena.id, job_id=j3.id,
        reserved_for_date=date(2026, 11, 11), status=RES_ACTIVE, created_at=res_ts,
        notes="Seeded upcoming reservation for job J-5503.",
    )
    db.add(res)
    db.flush()
    seed_audit(
        timestamp=res_ts, action="RESERVE_GAUGE", item="G-002 — Micrometer (MM-0412)", operator="Meena (B-0102)",
        details=f"Reservation #{res.id} · for 2026-11-11 · Job J-5503",
        reason="Seeded upcoming reservation for job J-5503.",
    )

    db.commit()
    ensure_users(db)


def main() -> None:
    from .database import Base, SessionLocal, engine

    reset = "--reset" in sys.argv
    if reset:
        Base.metadata.drop_all(bind=engine)
        print("Dropped all tables.")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seeded = False
        if reset:
            seed(db)
            seeded = True
            print("Database reset and seeded with sample data.")
        elif seed_if_empty(db):
            seeded = True
            print("Database seeded with sample data.")
        else:
            print("Database already contains data — sample data not reseeded.")
        users_added = ensure_users(db)
        if seeded or users_added:
            print("Default login accounts available: clerk (Tool Room Clerk), supervisor (Supervisor).")
            print("Override initial passwords with TOOLROOM_SEED_CLERK_PASSWORD / TOOLROOM_SEED_SUPERVISOR_PASSWORD before first seeding.")


if __name__ == "__main__":
    main()
