"""Business rules for the tool room.

Every rule in the brief is enforced here, on the server, inside a single database
transaction. The routers only translate HTTP <-> service calls.
"""
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import clock
from .models import (
    GAUGE_AVAILABLE,
    GAUGE_CALIBRATION,
    GAUGE_DAMAGED,
    GAUGE_ISSUED,
    GAUGE_RESERVED,
    ITEM_GAUGE,
    ITEM_TOOL,
    RES_ACTIVE,
    RES_CANCELLED,
    RES_FULFILLED,
    TXN_ACTIVE,
    TXN_ISSUE,
    TXN_RETURN,
    TXN_UNDO,
    TXN_UNDONE,
    AuditLog,
    CuttingTool,
    Employee,
    Gauge,
    Job,
    Reservation,
    Transaction,
)
from .schemas import (
    CancelRequest,
    GaugeCreate,
    GaugeUpdate,
    IssueRequest,
    ReservationCreate,
    ReturnRequest,
    ToolCreate,
    ToolUpdate,
    UndoRequest,
)

DUE_SOON_DAYS = 7


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def label_employee(emp: Employee | None) -> str:
    if emp is None:
        return "—"
    return f"{emp.name} ({emp.badge})"


def label_gauge(g: Gauge) -> str:
    return f"{g.gauge_id} — {g.description} ({g.serial_number})"


def label_tool(t: CuttingTool) -> str:
    return f"{t.tool_id} — {t.description}"


def add_audit(
    db: Session,
    *,
    action: str,
    item: str,
    user: str,
    operator: str = "—",
    reason: str | None = None,
    details: str | None = None,
    related_txn_id: int | None = None,
    timestamp: datetime | None = None,
) -> AuditLog:
    row = AuditLog(
        timestamp=timestamp or clock.now(),
        user=user or "Tool Room Clerk",
        operator=operator or "—",
        item=item or "—",
        action=action,
        reason=(reason or None),
        details=details,
        related_txn_id=related_txn_id,
    )
    db.add(row)
    return row


def resolve_employee(db: Session, ident: str) -> Employee:
    ident = (ident or "").strip()
    if not ident:
        raise HTTPException(422, "Operator badge or name is required.")
    emp = db.scalar(select(Employee).where(func.upper(Employee.badge) == ident.upper()))
    if emp is None:
        matches = db.scalars(select(Employee).where(func.lower(Employee.name) == ident.lower())).all()
        if len(matches) == 1:
            emp = matches[0]
        elif len(matches) > 1:
            emp = next((m for m in matches if m.active), matches[0])
    if emp is None:
        raise HTTPException(404, f"Operator '{ident}' not found. Scan a valid badge (e.g. B-0101) or enter the name.")
    return emp


def require_active_employee(emp: Employee) -> None:
    if not emp.active:
        left = f" on {emp.exit_date.isoformat()}" if emp.exit_date else ""
        raise HTTPException(
            409,
            f"{emp.name} ({emp.badge}) is inactive (left{left}). New issues are not allowed.",
        )


def resolve_job(db: Session, job_no: str | None) -> Job:
    if not job_no or not job_no.strip():
        raise HTTPException(422, "Select an active production job.")
    job = db.scalar(select(Job).where(func.upper(Job.job_no) == job_no.strip().upper()))
    if job is None:
        raise HTTPException(404, f"Job '{job_no}' not found.")
    if not job.active:
        raise HTTPException(409, f"Job {job.job_no} is not active.")
    return job


def find_gauge(db: Session, code: str) -> Gauge | None:
    return db.scalar(select(Gauge).where(func.upper(Gauge.gauge_id) == (code or "").strip().upper()))


def find_tool(db: Session, code: str) -> CuttingTool | None:
    return db.scalar(select(CuttingTool).where(func.upper(CuttingTool.tool_id) == (code or "").strip().upper()))


def resolve_item(db: Session, code: str) -> tuple[str, Gauge | CuttingTool]:
    c = (code or "").strip().upper()
    if not c:
        raise HTTPException(422, "Scan or type an item code.")
    g = find_gauge(db, c)
    if g is not None:
        return ITEM_GAUGE, g
    t = find_tool(db, c)
    if t is not None:
        return ITEM_TOOL, t
    raise HTTPException(404, f"Unknown item code '{code}'. Expected a gauge ID (G-xxx) or cutting tool ID (T-xxx).")


# ---------------------------------------------------------------------------
# Calibration helpers
# ---------------------------------------------------------------------------
def calibration_state(g: Gauge, today: date | None = None) -> str:
    """VALID | DUE_SOON | EXPIRED | IN_CALIBRATION | NO_DATE"""
    today = today or clock.today_ist()
    if g.status == GAUGE_CALIBRATION:
        return "IN_CALIBRATION"
    if g.calibration_expiry is None:
        return "NO_DATE"
    days = (g.calibration_expiry - today).days
    if days < 0:
        return "EXPIRED"
    if days <= DUE_SOON_DAYS:
        return "DUE_SOON"
    return "VALID"


def ensure_calibration_valid(g: Gauge, today: date) -> None:
    """A gauge may only be issued/reserved if calibrated through today (IST)."""
    if g.calibration_expiry is None:
        raise HTTPException(
            409,
            f"Gauge {g.gauge_id} has no calibration expiry date on record. "
            "Send it for calibration and record the new date before issuing.",
        )
    if today > g.calibration_expiry:
        raise HTTPException(
            409,
            f"Gauge {g.gauge_id} is expired (calibration expired on {g.calibration_expiry.isoformat()} IST). "
            "Issuance is blocked.",
        )


# ---------------------------------------------------------------------------
# Ledger lookup helpers
# ---------------------------------------------------------------------------
def active_gauge_issue(db: Session, gauge_pk: int) -> Transaction | None:
    return db.scalar(
        select(Transaction)
        .where(
            Transaction.item_type == ITEM_GAUGE,
            Transaction.gauge_id == gauge_pk,
            Transaction.txn_type == TXN_ISSUE,
            Transaction.status == TXN_ACTIVE,
        )
        .order_by(Transaction.id.desc())
        .limit(1)
    )


def tool_outstanding(db: Session, tool_pk: int, employee_pk: int) -> int:
    def total(txn_type: str) -> int:
        return int(
            db.scalar(
                select(func.coalesce(func.sum(Transaction.qty), 0)).where(
                    Transaction.item_type == ITEM_TOOL,
                    Transaction.tool_id == tool_pk,
                    Transaction.employee_id == employee_pk,
                    Transaction.txn_type == txn_type,
                    Transaction.status == TXN_ACTIVE,
                )
            )
            or 0
        )

    return total(TXN_ISSUE) - total(TXN_RETURN)


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------
def gauge_view(db: Session, g: Gauge, today: date | None = None) -> dict:
    today = today or clock.today_ist()
    state = calibration_state(g, today)
    days_left = (g.calibration_expiry - today).days if g.calibration_expiry else None
    holder = None
    reservation = None
    flags: list[dict] = []

    if g.status == GAUGE_ISSUED:
        txn = active_gauge_issue(db, g.id)
        if txn is not None:
            emp = db.get(Employee, txn.employee_id)
            job = db.get(Job, txn.job_id) if txn.job_id else None
            issued_ist = clock.to_ist(txn.created_at)
            holder = {
                "txn_id": txn.id,
                "employee_id": emp.id,
                "name": emp.name,
                "badge": emp.badge,
                "employee_active": emp.active,
                "exit_date": emp.exit_date.isoformat() if emp.exit_date else None,
                "job_no": job.job_no if job else None,
                "issued_at": clock.iso(txn.created_at),
            }
            if not emp.active:
                flags.append(
                    {
                        "severity": "critical",
                        "code": "ISSUED_TO_INACTIVE",
                        "message": f"Issued to inactive employee {emp.name} ({emp.badge})"
                        + (f", left {emp.exit_date.isoformat()}" if emp.exit_date else "")
                        + " — investigate.",
                    }
                )
            if emp.exit_date and issued_ist and issued_ist.date() > emp.exit_date:
                flags.append(
                    {
                        "severity": "critical",
                        "code": "ISSUED_AFTER_EXIT",
                        "message": f"Issued on {issued_ist.date().isoformat()}, after {emp.name}'s exit date "
                        f"{emp.exit_date.isoformat()} — investigate.",
                    }
                )
        if state == "EXPIRED":
            flags.append(
                {
                    "severity": "critical",
                    "code": "EXPIRED_WHILE_ISSUED",
                    "message": f"Calibration expired on {g.calibration_expiry.isoformat()} while still issued — recall for calibration.",
                }
            )
        elif state == "DUE_SOON":
            flags.append(
                {
                    "severity": "warning",
                    "code": "DUE_WHILE_ISSUED",
                    "message": f"Calibration due {g.calibration_expiry.isoformat()} while issued.",
                }
            )
    elif g.status == GAUGE_AVAILABLE:
        if state == "EXPIRED":
            flags.append(
                {
                    "severity": "warning",
                    "code": "EXPIRED_IN_STOCK",
                    "message": f"Calibration expired on {g.calibration_expiry.isoformat()} — cannot be issued until recalibrated.",
                }
            )
        elif state == "NO_DATE":
            flags.append(
                {
                    "severity": "warning",
                    "code": "NO_CALIBRATION_DATE",
                    "message": "No calibration expiry date on record — cannot be issued.",
                }
            )

    res = db.scalar(
        select(Reservation).where(Reservation.gauge_id == g.id, Reservation.status == RES_ACTIVE)
    )
    if res is not None:
        emp = db.get(Employee, res.employee_id)
        job = db.get(Job, res.job_id) if res.job_id else None
        reservation = {
            "id": res.id,
            "employee_id": emp.id,
            "name": emp.name,
            "badge": emp.badge,
            "job_no": job.job_no if job else None,
            "reserved_for_date": res.reserved_for_date.isoformat(),
            "notes": res.notes,
            "created_at": clock.iso(res.created_at),
        }

    return {
        "id": g.id,
        "gauge_id": g.gauge_id,
        "description": g.description,
        "serial_number": g.serial_number,
        "calibration_expiry": g.calibration_expiry.isoformat() if g.calibration_expiry else None,
        "calibration_sent_date": g.calibration_sent_date.isoformat() if g.calibration_sent_date else None,
        "status": g.status,
        "calibration_state": state,
        "days_to_expiry": days_left,
        "issued_to": holder,
        "reservation": reservation,
        "flags": flags,
        "created_at": clock.iso(g.created_at),
    }


def tool_outstanding_rows(db: Session, tool: CuttingTool) -> list[dict]:
    """One row per (employee) with outstanding quantity for this tool."""
    employees = db.scalars(select(Employee).order_by(Employee.id)).all()
    rows = []
    for emp in employees:
        qty = tool_outstanding(db, tool.id, emp.id)
        if qty > 0:
            # Latest issue context (job) for display
            txn = db.scalar(
                select(Transaction)
                .where(
                    Transaction.item_type == ITEM_TOOL,
                    Transaction.tool_id == tool.id,
                    Transaction.employee_id == emp.id,
                    Transaction.txn_type == TXN_ISSUE,
                    Transaction.status == TXN_ACTIVE,
                )
                .order_by(Transaction.id.desc())
                .limit(1)
            )
            job = db.get(Job, txn.job_id) if txn and txn.job_id else None
            rows.append(
                {
                    "employee_id": emp.id,
                    "name": emp.name,
                    "badge": emp.badge,
                    "employee_active": emp.active,
                    "qty": qty,
                    "job_no": job.job_no if job else None,
                    "last_issued_at": clock.iso(txn.created_at) if txn else None,
                }
            )
    return rows


def tool_view(db: Session, t: CuttingTool) -> dict:
    return {
        "id": t.id,
        "tool_id": t.tool_id,
        "description": t.description,
        "stock": t.stock,
        "min_stock": t.min_stock,
        "low_stock": t.stock <= t.min_stock,
        "outstanding": tool_outstanding_rows(db, t),
    }


def txn_view(db: Session, txn: Transaction) -> dict:
    gauge = db.get(Gauge, txn.gauge_id) if txn.gauge_id else None
    tool = db.get(CuttingTool, txn.tool_id) if txn.tool_id else None
    emp = db.get(Employee, txn.employee_id)
    job = db.get(Job, txn.job_id) if txn.job_id else None
    if gauge is not None:
        item_code, item_label = gauge.gauge_id, label_gauge(gauge)
    else:
        item_code, item_label = tool.tool_id, label_tool(tool)
    action_word = {TXN_ISSUE: "Issued", TXN_RETURN: "Returned", TXN_UNDO: "Undo"}[txn.txn_type]
    breakdown = None
    if txn.item_type == ITEM_TOOL and txn.txn_type == TXN_RETURN:
        breakdown = {"good": txn.good_qty, "worn": txn.worn_qty, "consumed": txn.consumed_qty}
    return {
        "id": txn.id,
        "txn_type": txn.txn_type,
        "item_type": txn.item_type,
        "item_code": item_code,
        "item_label": item_label,
        "employee_id": emp.id,
        "operator": label_employee(emp),
        "operator_active": emp.active,
        "job_no": job.job_no if job else None,
        "qty": txn.qty,
        "good_qty": txn.good_qty,
        "worn_qty": txn.worn_qty,
        "consumed_qty": txn.consumed_qty,
        "breakdown": breakdown,
        "status": txn.status,
        "reverses_id": txn.reverses_id,
        "undoable": txn.status == TXN_ACTIVE and txn.txn_type != TXN_UNDO,
        "created_at": clock.iso(txn.created_at),
        "actor": txn.actor,
        "notes": txn.notes,
        "summary": _txn_summary(txn, item_code, emp, job),
        "action_word": action_word,
    }


def _txn_summary(txn: Transaction, item_code: str, emp: Employee, job: Job | None) -> str:
    if txn.txn_type == TXN_ISSUE:
        return f"Issued {txn.qty} × {item_code} to {emp.name}" + (f" for {job.job_no}" if job else "")
    if txn.txn_type == TXN_RETURN:
        if txn.item_type == ITEM_GAUGE:
            return f"Returned gauge {item_code} from {emp.name}"
        return (
            f"Returned {txn.qty} × {item_code} from {emp.name} "
            f"(good {txn.good_qty}, worn/scrapped {txn.worn_qty}, consumed {txn.consumed_qty})"
        )
    return f"Undo of transaction #{txn.reverses_id} ({item_code}, {emp.name})"


def reservation_view(db: Session, res: Reservation) -> dict:
    g = db.get(Gauge, res.gauge_id)
    emp = db.get(Employee, res.employee_id)
    job = db.get(Job, res.job_id) if res.job_id else None
    today = clock.today_ist()
    return {
        "id": res.id,
        "gauge_id": g.gauge_id,
        "description": g.description,
        "serial_number": g.serial_number,
        "calibration_expiry": g.calibration_expiry.isoformat() if g.calibration_expiry else None,
        "calibration_state": calibration_state(g, today),
        "gauge_status": g.status,
        "employee_id": emp.id,
        "name": emp.name,
        "badge": emp.badge,
        "employee_active": emp.active,
        "job_no": job.job_no if job else None,
        "job_machine": job.machine if job else None,
        "reserved_for_date": res.reserved_for_date.isoformat(),
        "status": res.status,
        "created_at": clock.iso(res.created_at),
        "notes": res.notes,
    }


def audit_view(row: AuditLog) -> dict:
    return {
        "id": row.id,
        "timestamp": clock.iso(row.timestamp),
        "user": row.user,
        "operator": row.operator,
        "item": row.item,
        "action": row.action,
        "reason": row.reason,
        "details": row.details,
        "related_txn_id": row.related_txn_id,
    }


# ---------------------------------------------------------------------------
# Issue
# ---------------------------------------------------------------------------
def issue_item(db: Session, req: IssueRequest) -> dict:
    emp = resolve_employee(db, req.employee)
    require_active_employee(emp)
    job = resolve_job(db, req.job_no)
    kind, item = resolve_item(db, req.code)
    now = clock.now()
    today = clock.today_ist()

    if kind == ITEM_GAUGE:
        g: Gauge = item
        reservation: Reservation | None = None
        if g.status == GAUGE_AVAILABLE:
            pass
        elif g.status == GAUGE_RESERVED:
            reservation = db.scalar(
                select(Reservation).where(Reservation.gauge_id == g.id, Reservation.status == RES_ACTIVE)
            )
            if reservation is None:
                raise HTTPException(
                    409,
                    f"Gauge {g.gauge_id} is marked reserved but has no active reservation. "
                    "Investigate the record before issuing.",
                )
            holder = db.get(Employee, reservation.employee_id)
            if reservation.employee_id != emp.id:
                raise HTTPException(
                    409,
                    f"Gauge {g.gauge_id} is reserved for {holder.name} ({holder.badge}) and cannot be issued "
                    f"to {emp.name} ({emp.badge}).",
                )
        else:
            raise HTTPException(
                409,
                f"Gauge {g.gauge_id} is not available (current status: {g.status.title()}).",
            )

        # Re-validate calibration at processing time (never trust the client).
        ensure_calibration_valid(g, today)

        # Conditional update = atomic compare-and-set on the expected state.
        result = db.execute(
            update(Gauge)
            .where(Gauge.id == g.id, Gauge.status.in_([GAUGE_AVAILABLE, GAUGE_RESERVED]))
            .values(status=GAUGE_ISSUED)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            db.rollback()
            raise HTTPException(
                409,
                f"Gauge {g.gauge_id} was just issued or changed by another transaction. "
                "Duplicate issuance prevented — refresh and check the current status.",
            )
        db.refresh(g)  # keep the in-session ORM object in sync with the conditional UPDATE

        extra = ""
        reservation_id = None
        if reservation is not None:
            reservation.status = RES_FULFILLED
            reservation_id = reservation.id
            extra = f" · fulfilled reservation #{reservation.id}"

        txn = Transaction(
            txn_type=TXN_ISSUE,
            item_type=ITEM_GAUGE,
            gauge_id=g.id,
            employee_id=emp.id,
            job_id=job.id,
            qty=1,
            status=TXN_ACTIVE,
            reservation_id=reservation_id,
            created_at=now,
            actor=req.actor,
            notes=req.notes,
        )
        db.add(txn)
        db.flush()
        add_audit(
            db,
            action="ISSUE_GAUGE",
            item=label_gauge(g),
            user=req.actor,
            operator=label_employee(emp),
            reason=req.notes,
            details=f"Job {job.job_no} · calibration valid until {g.calibration_expiry.isoformat()}{extra}",
            related_txn_id=txn.id,
            timestamp=now,
        )
        db.commit()
        return {
            "message": f"Issued {g.gauge_id} ({g.description}) to {emp.name} for job {job.job_no}.",
            "transaction": txn_view(db, txn),
            "item": gauge_view(db, db.get(Gauge, g.id), today),
        }

    # ---- Cutting tool -------------------------------------------------------
    t: CuttingTool = item
    qty = req.qty
    result = db.execute(
        update(CuttingTool)
        .where(CuttingTool.id == t.id, CuttingTool.stock >= qty)
        .values(stock=CuttingTool.stock - qty)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        available = db.scalar(select(CuttingTool.stock).where(CuttingTool.id == t.id))
        raise HTTPException(
            409,
            f"Insufficient stock for {t.tool_id} ({t.description}): requested {qty}, available {available}.",
        )
    db.refresh(t)
    txn = Transaction(
        txn_type=TXN_ISSUE,
        item_type=ITEM_TOOL,
        tool_id=t.id,
        employee_id=emp.id,
        job_id=job.id,
        qty=qty,
        status=TXN_ACTIVE,
        created_at=now,
        actor=req.actor,
        notes=req.notes,
    )
    db.add(txn)
    db.flush()
    stock_now = db.scalar(select(CuttingTool.stock).where(CuttingTool.id == t.id))
    add_audit(
        db,
        action="ISSUE_TOOL",
        item=label_tool(t),
        user=req.actor,
        operator=label_employee(emp),
        reason=req.notes,
        details=f"Qty {qty} · Job {job.job_no} · stock remaining {stock_now}",
        related_txn_id=txn.id,
        timestamp=now,
    )
    db.commit()
    return {
        "message": f"Issued {qty} × {t.tool_id} ({t.description}) to {emp.name} for job {job.job_no}. Stock left: {stock_now}.",
        "transaction": txn_view(db, txn),
        "item": tool_view(db, db.get(CuttingTool, t.id)),
    }


# ---------------------------------------------------------------------------
# Returns (single or multi-item batch, all-or-nothing)
# ---------------------------------------------------------------------------
def return_items(db: Session, req: ReturnRequest) -> dict:
    emp = resolve_employee(db, req.employee)
    job = resolve_job(db, req.job_no) if req.job_no else None
    now = clock.now()
    today = clock.today_ist()
    results = []

    for line in req.items:
        kind, item = resolve_item(db, line.code)
        if kind == ITEM_GAUGE:
            g: Gauge = item
            if g.status != GAUGE_ISSUED:
                raise HTTPException(
                    409,
                    f"Gauge {g.gauge_id} is not currently issued (status: {g.status.title()}) — nothing to return.",
                )
            target = {
                "AVAILABLE": GAUGE_AVAILABLE,
                "DAMAGED": GAUGE_DAMAGED,
                "CALIBRATION": GAUGE_CALIBRATION,
            }[line.condition]
            values: dict = {"status": target}
            if target == GAUGE_CALIBRATION:
                values["calibration_sent_date"] = today
            result = db.execute(
                update(Gauge)
                .where(Gauge.id == g.id, Gauge.status == GAUGE_ISSUED)
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                db.rollback()
                raise HTTPException(409, f"Gauge {g.gauge_id} changed concurrently. Refresh and retry.")
            db.refresh(g)
            txn = Transaction(
                txn_type=TXN_RETURN,
                item_type=ITEM_GAUGE,
                gauge_id=g.id,
                employee_id=emp.id,
                job_id=job.id if job else None,
                qty=1,
                status=TXN_ACTIVE,
                created_at=now,
                actor=req.actor,
                notes=req.notes,
            )
            db.add(txn)
            db.flush()
            add_audit(
                db,
                action="RETURN_GAUGE",
                item=label_gauge(g),
                user=req.actor,
                operator=label_employee(emp),
                reason=req.notes,
                details=f"Condition: {line.condition} · new status {target}"
                + (f" · Job {job.job_no}" if job else ""),
                related_txn_id=txn.id,
                timestamp=now,
            )
            results.append(
                {
                    "kind": ITEM_GAUGE,
                    "code": g.gauge_id,
                    "message": f"Returned {g.gauge_id} ({g.description}) → {target.title()}"
                    + (" — calibration date is now required before next issue." if target == GAUGE_CALIBRATION else "."),
                    "transaction": txn_view(db, txn),
                }
            )
        else:
            t: CuttingTool = item
            total = line.good + line.worn + line.consumed
            if total <= 0:
                raise HTTPException(
                    422,
                    f"Return quantity for {t.tool_id} must be at least 1. Enter good, worn/scrapped or consumed units.",
                )
            outstanding = tool_outstanding(db, t.id, emp.id)
            if total > outstanding:
                raise HTTPException(
                    409,
                    f"Cannot return {total} × {t.tool_id}: {emp.name} ({emp.badge}) has only {outstanding} outstanding.",
                )
            if line.good > 0:
                result = db.execute(
                    update(CuttingTool)
                    .where(CuttingTool.id == t.id)
                    .values(stock=CuttingTool.stock + line.good)
                    .execution_options(synchronize_session=False)
                )
                if result.rowcount != 1:  # pragma: no cover - defensive
                    db.rollback()
                    raise HTTPException(409, f"Cutting tool {t.tool_id} not found.")
                db.refresh(t)
            txn = Transaction(
                txn_type=TXN_RETURN,
                item_type=ITEM_TOOL,
                tool_id=t.id,
                employee_id=emp.id,
                job_id=job.id if job else None,
                qty=total,
                good_qty=line.good,
                worn_qty=line.worn,
                consumed_qty=line.consumed,
                status=TXN_ACTIVE,
                created_at=now,
                actor=req.actor,
                notes=req.notes,
            )
            db.add(txn)
            db.flush()
            stock_now = db.scalar(select(CuttingTool.stock).where(CuttingTool.id == t.id))
            add_audit(
                db,
                action="RETURN_TOOL",
                item=label_tool(t),
                user=req.actor,
                operator=label_employee(emp),
                reason=req.notes,
                details=(
                    f"Qty {total} → Good {line.good} (back to stock), Worn/Scrapped {line.worn}, "
                    f"Consumed {line.consumed} · stock on hand {stock_now}"
                    + (f" · Job {job.job_no}" if job else "")
                ),
                related_txn_id=txn.id,
                timestamp=now,
            )
            results.append(
                {
                    "kind": ITEM_TOOL,
                    "code": t.tool_id,
                    "message": f"Returned {total} × {t.tool_id} (good {line.good}, worn {line.worn}, consumed {line.consumed}). Stock now {stock_now}.",
                    "transaction": txn_view(db, txn),
                }
            )

    db.commit()
    count = len(results)
    return {
        "message": f"Returned {count} item line{'s' if count != 1 else ''} from {emp.name} ({emp.badge}).",
        "items": results,
    }


# ---------------------------------------------------------------------------
# Undo via compensating transaction
# ---------------------------------------------------------------------------
def undo_transaction(db: Session, txn_id: int, req: UndoRequest) -> dict:
    txn = db.get(Transaction, txn_id)
    if txn is None:
        raise HTTPException(404, f"Transaction #{txn_id} not found.")
    if txn.txn_type == TXN_UNDO:
        raise HTTPException(409, "An undo entry cannot itself be undone.")
    if txn.status != TXN_ACTIVE:
        raise HTTPException(409, f"Transaction #{txn.id} has already been undone.")
    reason = (req.reason or "").strip()
    if len(reason) < 3:
        raise HTTPException(422, "A reason is required to undo a transaction.")

    now = clock.now()
    today = clock.today_ist()
    emp = db.get(Employee, txn.employee_id)
    job = db.get(Job, txn.job_id) if txn.job_id else None
    new_txn: Transaction

    if txn.item_type == ITEM_GAUGE:
        g = db.get(Gauge, txn.gauge_id)
        if txn.txn_type == TXN_ISSUE:
            if g.status != GAUGE_ISSUED:
                raise HTTPException(
                    409,
                    f"Cannot undo issue of {g.gauge_id}: gauge is currently {g.status.title()}"
                    + (" (it has already been returned)." if g.status == GAUGE_AVAILABLE else "."),
                )
            reservation = db.get(Reservation, txn.reservation_id) if txn.reservation_id else None
            if reservation is not None:
                reservation.status = RES_ACTIVE
                target_status = GAUGE_RESERVED
                extra = f" · reservation #{reservation.id} restored"
            else:
                target_status = GAUGE_AVAILABLE
                extra = ""
            result = db.execute(
                update(Gauge)
                .where(Gauge.id == g.id, Gauge.status == GAUGE_ISSUED)
                .values(status=target_status)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                db.rollback()
                raise HTTPException(409, f"Gauge {g.gauge_id} changed concurrently. Refresh and retry.")
            db.refresh(g)
            new_txn = Transaction(
                txn_type=TXN_UNDO,
                item_type=ITEM_GAUGE,
                gauge_id=g.id,
                employee_id=txn.employee_id,
                job_id=txn.job_id,
                qty=1,
                status=TXN_ACTIVE,
                reverses_id=txn.id,
                created_at=now,
                actor=req.actor,
                notes=reason,
            )
            db.add(new_txn)
            db.flush()
            txn.status = TXN_UNDONE
            add_audit(
                db,
                action="UNDO_ISSUE_GAUGE",
                item=label_gauge(g),
                user=req.actor,
                operator=label_employee(emp),
                reason=reason,
                details=f"Compensating entry for transaction #{txn.id} · gauge set to {target_status.title()}{extra}",
                related_txn_id=new_txn.id,
                timestamp=now,
            )
            message = f"Undone: issue of {g.gauge_id}. Gauge is {target_status.title().lower()} again."
        elif txn.txn_type == TXN_RETURN:
            allowed = (GAUGE_AVAILABLE, GAUGE_DAMAGED, GAUGE_CALIBRATION)
            if g.status not in allowed:
                raise HTTPException(
                    409,
                    f"Cannot undo return of {g.gauge_id}: gauge is currently {g.status.title()}.",
                )
            result = db.execute(
                update(Gauge)
                .where(Gauge.id == g.id, Gauge.status.in_(allowed))
                .values(status=GAUGE_ISSUED)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                db.rollback()
                raise HTTPException(409, f"Gauge {g.gauge_id} changed concurrently. Refresh and retry.")
            db.refresh(g)
            new_txn = Transaction(
                txn_type=TXN_UNDO,
                item_type=ITEM_GAUGE,
                gauge_id=g.id,
                employee_id=txn.employee_id,
                job_id=txn.job_id,
                qty=1,
                status=TXN_ACTIVE,
                reverses_id=txn.id,
                created_at=now,
                actor=req.actor,
                notes=reason,
            )
            db.add(new_txn)
            db.flush()
            txn.status = TXN_UNDONE
            add_audit(
                db,
                action="UNDO_RETURN_GAUGE",
                item=label_gauge(g),
                user=req.actor,
                operator=label_employee(emp),
                reason=reason,
                details=f"Compensating entry for transaction #{txn.id} · gauge set back to Issued",
                related_txn_id=new_txn.id,
                timestamp=now,
            )
            message = f"Undone: return of {g.gauge_id}. Gauge is Issued again."
        else:  # pragma: no cover
            raise HTTPException(409, "Unsupported transaction type for undo.")
    else:
        t = db.get(CuttingTool, txn.tool_id)
        if txn.txn_type == TXN_ISSUE:
            outstanding = tool_outstanding(db, t.id, txn.employee_id)
            if outstanding < txn.qty:
                raise HTTPException(
                    409,
                    f"Cannot undo issue of {txn.qty} × {t.tool_id}: only {outstanding} unit(s) are still "
                    "outstanding for this operator (some were already returned).",
                )
            result = db.execute(
                update(CuttingTool)
                .where(CuttingTool.id == t.id)
                .values(stock=CuttingTool.stock + txn.qty)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:  # pragma: no cover
                db.rollback()
                raise HTTPException(409, f"Cutting tool {t.tool_id} not found.")
            db.refresh(t)
            new_txn = Transaction(
                txn_type=TXN_UNDO,
                item_type=ITEM_TOOL,
                tool_id=t.id,
                employee_id=txn.employee_id,
                job_id=txn.job_id,
                qty=txn.qty,
                status=TXN_ACTIVE,
                reverses_id=txn.id,
                created_at=now,
                actor=req.actor,
                notes=reason,
            )
            db.add(new_txn)
            db.flush()
            txn.status = TXN_UNDONE
            stock_now = db.scalar(select(CuttingTool.stock).where(CuttingTool.id == t.id))
            add_audit(
                db,
                action="UNDO_ISSUE_TOOL",
                item=label_tool(t),
                user=req.actor,
                operator=label_employee(emp),
                reason=reason,
                details=f"Compensating entry for transaction #{txn.id} · {txn.qty} unit(s) returned to stock (stock now {stock_now})",
                related_txn_id=new_txn.id,
                timestamp=now,
            )
            message = f"Undone: issue of {txn.qty} × {t.tool_id}. Stock restored to {stock_now}."
        elif txn.txn_type == TXN_RETURN:
            if txn.good_qty > 0:
                result = db.execute(
                    update(CuttingTool)
                    .where(CuttingTool.id == t.id, CuttingTool.stock >= txn.good_qty)
                    .values(stock=CuttingTool.stock - txn.good_qty)
                    .execution_options(synchronize_session=False)
                )
                if result.rowcount != 1:
                    db.rollback()
                    stock_now = db.scalar(select(CuttingTool.stock).where(CuttingTool.id == t.id))
                    raise HTTPException(
                        409,
                        f"Cannot undo return of {t.tool_id}: not enough stock on hand (available {stock_now}) "
                        f"to reverse {txn.good_qty} good unit(s) back out.",
                    )
                db.refresh(t)
            new_txn = Transaction(
                txn_type=TXN_UNDO,
                item_type=ITEM_TOOL,
                tool_id=t.id,
                employee_id=txn.employee_id,
                job_id=txn.job_id,
                qty=txn.qty,
                good_qty=txn.good_qty,
                worn_qty=txn.worn_qty,
                consumed_qty=txn.consumed_qty,
                status=TXN_ACTIVE,
                reverses_id=txn.id,
                created_at=now,
                actor=req.actor,
                notes=reason,
            )
            db.add(new_txn)
            db.flush()
            txn.status = TXN_UNDONE
            stock_now = db.scalar(select(CuttingTool.stock).where(CuttingTool.id == t.id))
            add_audit(
                db,
                action="UNDO_RETURN_TOOL",
                item=label_tool(t),
                user=req.actor,
                operator=label_employee(emp),
                reason=reason,
                details=(
                    f"Compensating entry for transaction #{txn.id} · reversed good {txn.good_qty}, "
                    f"worn/scrapped {txn.worn_qty}, consumed {txn.consumed_qty} · stock on hand {stock_now}"
                ),
                related_txn_id=new_txn.id,
                timestamp=now,
            )
            message = f"Undone: return of {txn.qty} × {t.tool_id}. Stock is now {stock_now}."
        else:  # pragma: no cover
            raise HTTPException(409, "Unsupported transaction type for undo.")

    db.commit()
    return {"message": message, "undo_transaction": txn_view(db, new_txn), "original_transaction": txn_view(db, txn)}


# ---------------------------------------------------------------------------
# Reservations
# ---------------------------------------------------------------------------
def create_reservation(db: Session, req: ReservationCreate) -> dict:
    g = find_gauge(db, req.code)
    if g is None:
        if find_tool(db, req.code) is not None:
            raise HTTPException(409, "Only gauges can be reserved. Cutting tools are consumables and are issued by quantity.")
        raise HTTPException(404, f"Gauge '{req.code}' not found.")
    today = clock.today_ist()
    emp = resolve_employee(db, req.employee)
    require_active_employee(emp)
    job = resolve_job(db, req.job_no) if req.job_no else None
    if req.reserved_for_date < today:
        raise HTTPException(
            409,
            f"Reservation date {req.reserved_for_date.isoformat()} is in the past (today is {today.isoformat()} IST).",
        )
    if g.status != GAUGE_AVAILABLE:
        raise HTTPException(
            409,
            f"Gauge {g.gauge_id} cannot be reserved (current status: {g.status.title()}). "
            "Conflicting reservations are not allowed.",
        )
    ensure_calibration_valid(g, today)

    result = db.execute(
        update(Gauge)
        .where(Gauge.id == g.id, Gauge.status == GAUGE_AVAILABLE)
        .values(status=GAUGE_RESERVED)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(
            409,
            f"Gauge {g.gauge_id} was just reserved or issued by another transaction. Conflicting reservation prevented.",
        )
    db.refresh(g)
    now = clock.now()
    res = Reservation(
        gauge_id=g.id,
        employee_id=emp.id,
        job_id=job.id if job else None,
        reserved_for_date=req.reserved_for_date,
        status=RES_ACTIVE,
        created_at=now,
        notes=req.notes,
    )
    db.add(res)
    db.flush()
    add_audit(
        db,
        action="RESERVE_GAUGE",
        item=label_gauge(g),
        user=req.actor,
        operator=label_employee(emp),
        reason=req.notes,
        details=f"Reservation #{res.id} · for {req.reserved_for_date.isoformat()} · Job {job.job_no if job else '—'}",
        timestamp=now,
    )
    db.commit()
    return {
        "message": f"Reserved {g.gauge_id} for {emp.name} ({emp.badge}) on {req.reserved_for_date.isoformat()}.",
        "reservation": reservation_view(db, res),
    }


def cancel_reservation(db: Session, res_id: int, req: CancelRequest) -> dict:
    res = db.get(Reservation, res_id)
    if res is None:
        raise HTTPException(404, f"Reservation #{res_id} not found.")
    if res.status != RES_ACTIVE:
        raise HTTPException(409, f"Reservation #{res.id} is already {res.status.title().lower()} and cannot be cancelled.")
    g = db.get(Gauge, res.gauge_id)
    emp = db.get(Employee, res.employee_id)
    now = clock.now()
    if g.status == GAUGE_RESERVED:
        result = db.execute(
            update(Gauge)
            .where(Gauge.id == g.id, Gauge.status == GAUGE_RESERVED)
            .values(status=GAUGE_AVAILABLE)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            db.rollback()
            raise HTTPException(409, f"Gauge {g.gauge_id} changed concurrently. Refresh and retry.")
        db.refresh(g)
    res.status = RES_CANCELLED
    add_audit(
        db,
        action="CANCEL_RESERVATION",
        item=label_gauge(g),
        user=req.actor,
        operator=label_employee(emp),
        reason=req.reason,
        details=f"Reservation #{res.id} (for {res.reserved_for_date.isoformat()}) cancelled · gauge released to Available",
        timestamp=now,
    )
    db.commit()
    return {"message": f"Reservation #{res.id} cancelled. {g.gauge_id} is available again.", "reservation": reservation_view(db, res)}


# ---------------------------------------------------------------------------
# Gauge / tool management (add + corrections)
# ---------------------------------------------------------------------------
def create_gauge(db: Session, req: GaugeCreate) -> dict:
    gauge_id = req.gauge_id.strip().upper()
    if find_gauge(db, gauge_id) is not None:
        raise HTTPException(409, f"Gauge ID {gauge_id} already exists.")
    now = clock.now()
    today = clock.today_ist()
    sent_date = req.calibration_sent_date or (today if req.status == GAUGE_CALIBRATION else None)
    g = Gauge(
        gauge_id=gauge_id,
        description=req.description.strip(),
        serial_number=req.serial_number.strip(),
        calibration_expiry=req.calibration_expiry,
        status=req.status,
        calibration_sent_date=sent_date,
        created_at=now,
    )
    db.add(g)
    db.flush()
    add_audit(
        db,
        action="CREATE_GAUGE",
        item=label_gauge(g),
        user=req.actor,
        operator="—",
        details=f"Gauge added · status {req.status} · calibration expiry {req.calibration_expiry.isoformat() if req.calibration_expiry else 'not set'}",
        timestamp=now,
    )
    db.commit()
    return {"message": f"Gauge {g.gauge_id} added.", "gauge": gauge_view(db, g, today)}


def update_gauge(db: Session, gauge_pk: int, req: GaugeUpdate) -> dict:
    g = db.get(Gauge, gauge_pk)
    if g is None:
        raise HTTPException(404, f"Gauge #{gauge_pk} not found.")
    today = clock.today_ist()
    changes: list[str] = []
    fields = req.model_fields_set

    if req.description is not None and req.description.strip() != g.description:
        changes.append(f"description '{g.description}' → '{req.description.strip()}'")
        g.description = req.description.strip()
    if req.serial_number is not None and req.serial_number.strip() != g.serial_number:
        changes.append(f"serial '{g.serial_number}' → '{req.serial_number.strip()}'")
        g.serial_number = req.serial_number.strip()
    if "calibration_expiry" in fields and req.calibration_expiry != g.calibration_expiry:
        changes.append(
            f"calibration expiry {g.calibration_expiry.isoformat() if g.calibration_expiry else '—'} → "
            f"{req.calibration_expiry.isoformat() if req.calibration_expiry else '—'}"
        )
        g.calibration_expiry = req.calibration_expiry
    if "calibration_sent_date" in fields and req.calibration_sent_date != g.calibration_sent_date:
        changes.append(
            f"calibration sent date {g.calibration_sent_date.isoformat() if g.calibration_sent_date else '—'} → "
            f"{req.calibration_sent_date.isoformat() if req.calibration_sent_date else '—'}"
        )
        g.calibration_sent_date = req.calibration_sent_date
    if req.status is not None and req.status != g.status:
        if g.status not in (GAUGE_AVAILABLE, GAUGE_DAMAGED, GAUGE_CALIBRATION):
            raise HTTPException(
                409,
                f"Status of {g.gauge_id} is {g.status.title()} and cannot be changed by correction. "
                + ("Return the gauge first." if g.status == GAUGE_ISSUED else "Cancel the reservation first."),
            )
        changes.append(f"status {g.status} → {req.status}")
        g.status = req.status
        if req.status == GAUGE_CALIBRATION and "calibration_sent_date" not in fields:
            g.calibration_sent_date = today
        if req.status != GAUGE_CALIBRATION and "calibration_sent_date" not in fields:
            g.calibration_sent_date = None
    if g.status == GAUGE_AVAILABLE and g.calibration_expiry is None:
        raise HTTPException(409, "An available gauge must have a calibration expiry date. Set the new calibration date first.")
    if g.status == GAUGE_AVAILABLE and today > g.calibration_expiry:
        # Allowed physically (e.g. returned expired gauge) but every edit should still be explicit.
        changes.append("note: gauge is past calibration expiry and remains blocked from issue")

    if not changes:
        raise HTTPException(409, "No changes were made. Edit a field or choose a different status.")

    now = clock.now()
    add_audit(
        db,
        action="CORRECTION_GAUGE",
        item=label_gauge(g),
        user=req.actor,
        operator="—",
        reason=req.reason,
        details="; ".join(changes),
        timestamp=now,
    )
    db.commit()
    return {"message": f"Gauge {g.gauge_id} updated ({len(changes)} change(s) recorded in audit trail).", "gauge": gauge_view(db, g, today)}


def create_tool(db: Session, req: ToolCreate) -> dict:
    tool_id = req.tool_id.strip().upper()
    if find_tool(db, tool_id) is not None:
        raise HTTPException(409, f"Cutting tool ID {tool_id} already exists.")
    t = CuttingTool(tool_id=tool_id, description=req.description.strip(), stock=req.stock, min_stock=req.min_stock)
    db.add(t)
    db.flush()
    add_audit(
        db,
        action="CREATE_TOOL",
        item=label_tool(t),
        user=req.actor,
        operator="—",
        details=f"Cutting tool added · opening stock {req.stock} · minimum {req.min_stock}",
        timestamp=clock.now(),
    )
    db.commit()
    return {"message": f"Cutting tool {t.tool_id} added.", "tool": tool_view(db, t)}


def update_tool(db: Session, tool_pk: int, req: ToolUpdate) -> dict:
    t = db.get(CuttingTool, tool_pk)
    if t is None:
        raise HTTPException(404, f"Cutting tool #{tool_pk} not found.")
    changes: list[str] = []
    if req.description is not None and req.description.strip() != t.description:
        changes.append(f"description '{t.description}' → '{req.description.strip()}'")
        t.description = req.description.strip()
    if req.min_stock is not None and req.min_stock != t.min_stock:
        changes.append(f"minimum stock {t.min_stock} → {req.min_stock}")
        t.min_stock = req.min_stock
    if req.new_stock is not None and req.new_stock != t.stock:
        delta = req.new_stock - t.stock
        changes.append(f"stock {t.stock} → {req.new_stock} (adjustment {delta:+d})")
        t.stock = req.new_stock
    if not changes:
        raise HTTPException(409, "No changes were made.")
    add_audit(
        db,
        action="CORRECTION_TOOL",
        item=label_tool(t),
        user=req.actor,
        operator="—",
        reason=req.reason,
        details="; ".join(changes),
        timestamp=clock.now(),
    )
    db.commit()
    return {"message": f"Cutting tool {t.tool_id} updated.", "tool": tool_view(db, t)}


# ---------------------------------------------------------------------------
# Read models
# ---------------------------------------------------------------------------
def list_gauges(db: Session, search: str | None = None, status: str | None = None) -> list[dict]:
    today = clock.today_ist()
    gauges = db.scalars(select(Gauge).order_by(Gauge.gauge_id)).all()
    views = [gauge_view(db, g, today) for g in gauges]
    if search:
        s = search.strip().lower()
        views = [
            v
            for v in views
            if s in v["gauge_id"].lower()
            or s in v["description"].lower()
            or s in v["serial_number"].lower()
            or (v["issued_to"] and s in f"{v['issued_to']['name']} {v['issued_to']['badge']}".lower())
            or (v["reservation"] and s in f"{v['reservation']['name']} {v['reservation']['badge']}".lower())
        ]
    if status:
        views = [v for v in views if v["status"] == status.upper() or v["calibration_state"] == status.upper()]
    return views


def list_tools(db: Session, search: str | None = None) -> list[dict]:
    tools = db.scalars(select(CuttingTool).order_by(CuttingTool.tool_id)).all()
    views = [tool_view(db, t) for t in tools]
    if search:
        s = search.strip().lower()
        views = [v for v in views if s in v["tool_id"].lower() or s in v["description"].lower()]
    return views


def list_transactions(db: Session, item_type: str | None = None, status: str | None = None, limit: int = 200) -> list[dict]:
    stmt = select(Transaction).order_by(Transaction.id.desc()).limit(max(1, min(limit, 1000)))
    if item_type:
        stmt = stmt.where(Transaction.item_type == item_type.upper())
    if status:
        stmt = stmt.where(Transaction.status == status.upper())
    return [txn_view(db, t) for t in db.scalars(stmt).all()]


def list_reservations(db: Session, status: str | None = "ACTIVE") -> list[dict]:
    stmt = select(Reservation)
    if status and status.upper() != "ALL":
        stmt = stmt.where(Reservation.status == status.upper())
    stmt = stmt.order_by(Reservation.status == RES_ACTIVE, Reservation.reserved_for_date, Reservation.id)
    return [reservation_view(db, r) for r in db.scalars(stmt).all()]


def list_audit(
    db: Session,
    action: str | None = None,
    operator: str | None = None,
    user: str | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 500,
) -> dict:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action.upper())
    if operator:
        stmt = stmt.where(func.lower(AuditLog.operator).contains(operator.strip().lower()))
    if user:
        stmt = stmt.where(func.lower(AuditLog.user).contains(user.strip().lower()))
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            func.lower(
                func.coalesce(AuditLog.item, "")
                + " " + func.coalesce(AuditLog.details, "")
                + " " + func.coalesce(AuditLog.reason, "")
                + " " + func.coalesce(AuditLog.operator, "")
                + " " + func.coalesce(AuditLog.action, "")
            ).like(like)
        )
    if date_from:
        stmt = stmt.where(AuditLog.timestamp >= datetime.combine(date_from, time.min))
    if date_to:
        stmt = stmt.where(AuditLog.timestamp < datetime.combine(date_to + timedelta(days=1), time.min))
    rows = db.scalars(stmt.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).limit(max(1, min(limit, 2000)))).all()
    actions = list(db.scalars(select(AuditLog.action).distinct().order_by(AuditLog.action)).all())
    return {"items": [audit_view(r) for r in rows], "count": len(rows), "actions": actions}


def list_employees(db: Session) -> list[dict]:
    today = clock.today_ist()
    out = []
    for emp in db.scalars(select(Employee).order_by(Employee.id)).all():
        issued_gauges = [
            g.gauge_id
            for g in db.scalars(select(Gauge).where(Gauge.status == GAUGE_ISSUED)).all()
            if (txn := active_gauge_issue(db, g.id)) is not None and txn.employee_id == emp.id
        ]
        tools = []
        for t in db.scalars(select(CuttingTool).order_by(CuttingTool.tool_id)).all():
            qty = tool_outstanding(db, t.id, emp.id)
            if qty > 0:
                tools.append({"tool_id": t.tool_id, "qty": qty})
        out.append(
            {
                "id": emp.id,
                "badge": emp.badge,
                "name": emp.name,
                "active": emp.active,
                "exit_date": emp.exit_date.isoformat() if emp.exit_date else None,
                "issued_gauges": issued_gauges,
                "issued_tools": tools,
            }
        )
    return out


def list_jobs(db: Session) -> list[dict]:
    return [
        {"id": j.id, "job_no": j.job_no, "machine": j.machine, "part_no": j.part_no, "active": j.active}
        for j in db.scalars(select(Job).order_by(Job.job_no)).all()
    ]


def dashboard(db: Session) -> dict:
    today = clock.today_ist()
    gauges = db.scalars(select(Gauge).order_by(Gauge.gauge_id)).all()
    views = [gauge_view(db, g, today) for g in gauges]
    tools = list_tools(db)
    txns = [txn_view(db, t) for t in db.scalars(select(Transaction).order_by(Transaction.id.desc()).limit(20)).all()]

    counts = {
        "total": len(views),
        "available": sum(1 for v in views if v["status"] == GAUGE_AVAILABLE),
        "issued": sum(1 for v in views if v["status"] == GAUGE_ISSUED),
        "reserved": sum(1 for v in views if v["status"] == GAUGE_RESERVED),
        "calibration": sum(1 for v in views if v["status"] == GAUGE_CALIBRATION),
        "damaged": sum(1 for v in views if v["status"] == GAUGE_DAMAGED),
        "due_soon": sum(1 for v in views if v["calibration_state"] == "DUE_SOON"),
        "expired": sum(1 for v in views if v["calibration_state"] == "EXPIRED"),
        "blocked_no_date": sum(1 for v in views if v["calibration_state"] == "NO_DATE"),
    }

    issued_gauges = [v for v in views if v["status"] == GAUGE_ISSUED]
    issued_tools = []
    for tv in tools:
        for o in tv["outstanding"]:
            issued_tools.append(
                {
                    "tool_id": tv["tool_id"],
                    "description": tv["description"],
                    "stock": tv["stock"],
                    "min_stock": tv["min_stock"],
                    "name": o["name"],
                    "badge": o["badge"],
                    "employee_active": o["employee_active"],
                    "qty": o["qty"],
                    "job_no": o["job_no"],
                    "last_issued_at": o["last_issued_at"],
                }
            )

    flags: list[dict] = []
    for v in views:
        for f in v["flags"]:
            if f["code"] in ("ISSUED_TO_INACTIVE", "ISSUED_AFTER_EXIT", "EXPIRED_WHILE_ISSUED"):
                flags.append({"severity": f["severity"], "item": v["gauge_id"], "code": f["code"], "message": f["message"]})
        if v["issued_to"] and not v["issued_to"]["employee_active"] and not any(
            f["code"] == "ISSUED_TO_INACTIVE" for f in v["flags"]
        ):
            flags.append(
                {
                    "severity": "critical",
                    "item": v["gauge_id"],
                    "code": "ISSUED_TO_INACTIVE",
                    "message": f"Issued to inactive employee {v['issued_to']['name']} ({v['issued_to']['badge']}) — investigate.",
                }
            )
    for it in issued_tools:
        if not it["employee_active"]:
            flags.append(
                {
                    "severity": "warning",
                    "item": it["tool_id"],
                    "code": "TOOL_OUTSTANDING_INACTIVE",
                    "message": f"{it['qty']} × {it['tool_id']} still outstanding with inactive employee {it['name']} ({it['badge']}) — investigate.",
                }
            )

    low_stock = [
        {"tool_id": t["tool_id"], "description": t["description"], "stock": t["stock"], "min_stock": t["min_stock"]}
        for t in tools
        if t["low_stock"]
    ]
    upcoming = [r for r in list_reservations(db, "ACTIVE")]

    return {
        "business_date": today.isoformat(),
        "business_date_mode": "reference" if clock._override() not in ("", "today", "live") else "live",
        "counts": counts,
        "tools_summary": {
            "total_tools": len(tools),
            "total_units_in_stock": sum(t["stock"] for t in tools),
            "total_units_issued": sum(it["qty"] for it in issued_tools),
            "low_stock_count": len(low_stock),
        },
        "low_stock": low_stock,
        "issued_gauges": issued_gauges,
        "issued_tools": issued_tools,
        "due_soon_gauges": [v for v in views if v["calibration_state"] == "DUE_SOON"],
        "expired_gauges": [v for v in views if v["calibration_state"] == "EXPIRED"],
        "upcoming_reservations": upcoming,
        "flags": flags,
        "recent_transactions": txns,
        "tools": tools,
    }


# ---------------------------------------------------------------------------
# Init / seed
# ---------------------------------------------------------------------------
def init_database() -> None:
    """Create tables if missing and seed the sample data into an empty database."""
    from . import seed as seed_module
    from .database import Base, SessionLocal, engine

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as session:
        seed_module.seed_if_empty(session)
        seed_module.ensure_users(session)  # also adds default logins to an existing database
