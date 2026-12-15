"""End-to-end tests for the Tool Room Gauge & Cutting-Tool Manager.

Business date for every test is the assessment reference date: 2026-11-10 IST.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app import services
from app.database import SessionLocal
from app.models import (
    GAUGE_AVAILABLE,
    GAUGE_ISSUED,
    GAUGE_RESERVED,
    RES_ACTIVE,
    RES_FULFILLED,
    TXN_ACTIVE,
    TXN_UNDO,
    TXN_UNDONE,
    AuditLog,
    CuttingTool,
    Gauge,
    Reservation,
    Transaction,
)
from app.schemas import IssueRequest, ReturnItem, ReturnRequest, UndoRequest

ACTOR = "Vikram Rao"  # name of the seeded Supervisor account used by the `client` fixture


def issue(client, code, employee, job_no="J-5501", qty=1):
    return client.post("/api/issue", json={"code": code, "employee": employee, "job_no": job_no, "qty": qty, "actor": ACTOR})


def ret(client, items, employee, job_no=None, notes=None):
    return client.post("/api/returns", json={"items": items, "employee": employee, "job_no": job_no, "notes": notes, "actor": ACTOR})


def undo(client, txn_id, reason="Typed wrong entry during test"):
    return client.post(f"/api/transactions/{txn_id}/undo", json={"reason": reason, "actor": ACTOR})


def gauge_by_id(client, gauge_id):
    items = client.get("/api/gauges").json()["items"]
    return next(g for g in items if g["gauge_id"] == gauge_id)


def tool_by_id(client, tool_id):
    items = client.get("/api/cutting-tools").json()["items"]
    return next(t for t in items if t["tool_id"] == tool_id)


# ---------------------------------------------------------------------------
# Seed data + dashboard
# ---------------------------------------------------------------------------
def test_seed_data_matches_brief(client):
    gauges = {g["gauge_id"]: g for g in client.get("/api/gauges").json()["items"]}
    assert set(gauges) == {"G-001", "G-002", "G-003", "G-004", "G-005", "G-007"}

    assert gauges["G-001"]["description"] == "Vernier caliper"
    assert gauges["G-001"]["serial_number"] == "VC-2231"
    assert gauges["G-001"]["calibration_expiry"] == "2026-11-08"
    assert gauges["G-001"]["status"] == "ISSUED"
    assert gauges["G-001"]["issued_to"]["badge"] == "B-0102"
    assert gauges["G-001"]["calibration_state"] == "EXPIRED"

    assert gauges["G-002"]["status"] == "RESERVED"
    assert gauges["G-002"]["calibration_expiry"] == "2026-11-28"
    assert gauges["G-002"]["reservation"]["badge"] == "B-0102"
    assert gauges["G-002"]["reservation"]["reserved_for_date"] == "2026-11-11"

    assert gauges["G-003"]["calibration_expiry"] == "2026-11-10"
    assert gauges["G-003"]["status"] == "ISSUED"
    assert gauges["G-003"]["issued_to"]["badge"] == "B-0103"
    assert gauges["G-003"]["issued_to"]["employee_active"] is False
    assert gauges["G-003"]["calibration_state"] == "DUE_SOON"  # valid through the whole day, not expired

    assert gauges["G-004"]["calibration_expiry"] == "2026-11-11"
    assert gauges["G-004"]["status"] == "ISSUED"
    assert gauges["G-004"]["issued_to"]["badge"] == "B-0101"
    assert gauges["G-004"]["issued_to"]["job_no"] == "J-5502"

    assert gauges["G-005"]["status"] == "AVAILABLE"
    assert gauges["G-005"]["calibration_expiry"] == "2026-12-20"

    assert gauges["G-007"]["status"] == "CALIBRATION"
    assert gauges["G-007"]["calibration_sent_date"] == "2026-11-05"

    tools = {t["tool_id"]: t for t in client.get("/api/cutting-tools").json()["items"]}
    assert set(tools) == {"T-101", "T-102", "T-103", "T-104"}
    assert (tools["T-101"]["description"], tools["T-101"]["stock"], tools["T-101"]["min_stock"]) == ("Carbide drill", 12, 4)
    assert (tools["T-102"]["description"], tools["T-102"]["stock"], tools["T-102"]["min_stock"]) == ("End mill", 6, 3)
    assert (tools["T-103"]["description"], tools["T-103"]["stock"], tools["T-103"]["min_stock"]) == ("Insert CNMG 120408", 40, 20)
    assert (tools["T-104"]["description"], tools["T-104"]["stock"], tools["T-104"]["min_stock"]) == ("Tap M10 x 1.5", 3, 2)
    assert tools["T-101"]["outstanding"] == [
        {
            "employee_id": tools["T-101"]["outstanding"][0]["employee_id"],
            "name": "Ravi",
            "badge": "B-0101",
            "employee_active": True,
            "qty": 2,
            "job_no": "J-5501",
            "last_issued_at": tools["T-101"]["outstanding"][0]["last_issued_at"],
        }
    ]

    jobs = {j["job_no"]: j for j in client.get("/api/jobs").json()["items"]}
    assert (jobs["J-5501"]["machine"], jobs["J-5501"]["part_no"]) == ("M05", "PN-20417")
    assert (jobs["J-5502"]["machine"], jobs["J-5502"]["part_no"]) == ("M09", "PN-20533")
    assert (jobs["J-5503"]["machine"], jobs["J-5503"]["part_no"]) == ("M17", "PN-20417")

    employees = {e["badge"]: e for e in client.get("/api/employees").json()["items"]}
    assert (employees["B-0101"]["name"], employees["B-0101"]["active"]) == ("Ravi", True)
    assert (employees["B-0102"]["name"], employees["B-0102"]["active"]) == ("Meena", True)
    assert (employees["B-0103"]["name"], employees["B-0103"]["active"], employees["B-0103"]["exit_date"]) == ("Karthik", False, "2026-10-10")


def test_dashboard_counts_and_anomalies_visible(client):
    d = client.get("/api/dashboard").json()
    assert d["business_date"] == "2026-11-10"
    c = d["counts"]
    assert (c["total"], c["available"], c["issued"], c["reserved"], c["calibration"], c["damaged"]) == (6, 1, 3, 1, 1, 0)
    assert c["due_soon"] == 2  # G-003 (today) and G-004 (tomorrow)
    assert c["expired"] == 1  # G-001
    assert d["tools_summary"]["total_units_in_stock"] == 61
    assert d["tools_summary"]["total_tools"] == 4
    assert d["tools_summary"]["low_stock_count"] == 0
    assert d["tools_summary"]["total_units_issued"] == 2
    assert {g["gauge_id"] for g in d["issued_gauges"]} == {"G-001", "G-003", "G-004"}
    assert {(t["tool_id"], t["badge"], t["qty"]) for t in d["issued_tools"]} == {("T-101", "B-0101", 2)}
    assert [r["gauge_id"] for r in d["upcoming_reservations"]] == ["G-002"]
    codes = {f["code"] for f in d["flags"]}
    assert {"EXPIRED_WHILE_ISSUED", "ISSUED_TO_INACTIVE", "ISSUED_AFTER_EXIT"} <= codes
    assert any("Karthik" in f["message"] for f in d["flags"])


def test_historical_inconsistencies_are_preserved_not_auto_corrected(client):
    # G-003 is still issued to Karthik (inactive) with its original seeded dates.
    g3 = gauge_by_id(client, "G-003")
    assert g3["status"] == "ISSUED"
    assert g3["issued_to"]["badge"] == "B-0103"
    assert g3["issued_to"]["issued_at"].startswith("2026-10-12")
    assert {"ISSUED_TO_INACTIVE", "ISSUED_AFTER_EXIT"} <= {f["code"] for f in g3["flags"]}
    # G-001 is still issued even though its calibration is expired.
    g1 = gauge_by_id(client, "G-001")
    assert g1["status"] == "ISSUED"
    assert {"EXPIRED_WHILE_ISSUED"} <= {f["code"] for f in g1["flags"]}


# ---------------------------------------------------------------------------
# Issuance rules
# ---------------------------------------------------------------------------
def test_expired_gauge_issuance_is_blocked(client):
    # G-001 is currently issued to Meena; return it first so it sits in stock expired.
    r = ret(client, [{"code": "G-001"}], "B-0102")
    assert r.status_code == 200, r.text
    g1 = gauge_by_id(client, "G-001")
    assert g1["status"] == "AVAILABLE"
    assert g1["calibration_state"] == "EXPIRED"

    # Attempting to issue the expired gauge is rejected on the server.
    r = issue(client, "G-001", "B-0101", "J-5501")
    assert r.status_code == 409
    assert "expired" in r.json()["detail"].lower()
    assert "issuance is blocked" in r.json()["detail"].lower()
    assert gauge_by_id(client, "G-001")["status"] == "AVAILABLE"

    # Nothing was written to the ledger or audit for the blocked attempt.
    ledger = client.get("/api/transactions").json()["items"]
    assert not any(t["item_code"] == "G-001" and t["txn_type"] == "ISSUE" and t["created_at"].startswith("2026-11-10") for t in ledger)
    audit = client.get("/api/audit?action=ISSUE_GAUGE&q=G-001").json()["items"]
    assert len(audit) == 1  # only the seeded historical issue


def test_calibration_expiry_valid_through_entire_date_ist(client, monkeypatch):
    # Add a gauge that expires today (2026-11-10) — it must be issuable all day.
    r = client.post(
        "/api/gauges",
        json={"gauge_id": "G-010", "description": "Test gauge", "serial_number": "TG-1", "calibration_expiry": "2026-11-10", "status": "AVAILABLE", "actor": ACTOR},
    )
    assert r.status_code == 201, r.text
    r = issue(client, "G-010", "B-0101", "J-5501")
    assert r.status_code == 200, r.text
    assert gauge_by_id(client, "G-010")["status"] == "ISSUED"

    # The very next day in IST the same gauge is expired and blocked.
    txn_id = r.json()["transaction"]["id"]
    assert undo(client, txn_id).status_code == 200
    monkeypatch.setenv("TOOLROOM_BUSINESS_DATE", "2026-11-11")
    # Moving the business date forward a day also expires the 12-hour login session, so sign in again.
    # The new session arrives as an HttpOnly cookie in the client's cookie jar.
    relogin = client.post("/api/auth/login", json={"username": "supervisor", "password": "super@123"})
    assert relogin.status_code == 200, relogin.text
    r = issue(client, "G-010", "B-0101", "J-5501")
    assert r.status_code == 409
    assert "expired" in r.json()["detail"].lower()
    assert gauge_by_id(client, "G-010")["calibration_state"] == "EXPIRED"


def test_active_employee_can_receive_available_gauge(client):
    r = issue(client, "G-005", "B-0101", "J-5501")
    assert r.status_code == 200, r.text
    body = r.json()
    assert "Issued G-005" in body["message"]
    assert body["item"]["status"] == "ISSUED"
    assert body["item"]["issued_to"]["badge"] == "B-0101"
    assert body["item"]["issued_to"]["job_no"] == "J-5501"
    g5 = gauge_by_id(client, "G-005")
    assert g5["status"] == "ISSUED"
    assert g5["issued_to"]["name"] == "Ravi"

    # Audit entry written with user, operator, item, action.
    audit = client.get("/api/audit?action=ISSUE_GAUGE&q=G-005").json()["items"]
    assert len(audit) == 1
    assert audit[0]["user"] == ACTOR
    assert audit[0]["operator"] == "Ravi (B-0101)"
    assert "G-005" in audit[0]["item"]
    assert audit[0]["timestamp"].startswith("2026-11-10T")
    assert audit[0]["timestamp"].endswith("+05:30")

    # Resolution by name also works.
    r = issue(client, "G-007", "Ravi", "J-5501")  # G-007 is in calibration
    assert r.status_code == 409 and "calibration" in r.json()["detail"].lower()


def test_inactive_employee_cannot_receive_new_items_or_reserve(client):
    # Gauge issue by badge and by name.
    for ident in ("B-0103", "Karthik"):
        r = issue(client, "G-005", ident, "J-5501")
        assert r.status_code == 409
        assert "inactive" in r.json()["detail"].lower()
        assert "2026-10-10" in r.json()["detail"]

    # Cutting tool issue.
    r = issue(client, "T-102", "B-0103", "J-5501", qty=1)
    assert r.status_code == 409
    assert "inactive" in r.json()["detail"].lower()
    assert tool_by_id(client, "T-102")["stock"] == 6

    # Reservation creation.
    r = client.post(
        "/api/reservations",
        json={"code": "G-005", "employee": "B-0103", "job_no": "J-5501", "reserved_for_date": "2026-11-11", "actor": ACTOR},
    )
    assert r.status_code == 409
    assert "inactive" in r.json()["detail"].lower()
    assert gauge_by_id(client, "G-005")["status"] == "AVAILABLE"


def test_reserved_gauge_cannot_be_issued_to_another_operator(client):
    # G-002 is reserved for Meena (B-0102).
    r = issue(client, "G-002", "B-0101", "J-5501")
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert "reserved for Meena" in detail
    assert "cannot be issued to Ravi" in detail
    g2 = gauge_by_id(client, "G-002")
    assert g2["status"] == "RESERVED"
    assert g2["reservation"]["badge"] == "B-0102"

    # Issuing to the reserving operator succeeds and fulfils the reservation.
    r = issue(client, "G-002", "B-0102", "J-5503")
    assert r.status_code == 200, r.text
    g2 = gauge_by_id(client, "G-002")
    assert g2["status"] == "ISSUED"
    assert g2["issued_to"]["badge"] == "B-0102"
    assert g2["reservation"] is None
    history = client.get("/api/reservations?status=ALL").json()["items"]
    res = next(x for x in history if x["gauge_id"] == "G-002")
    assert res["status"] == "FULFILLED"
    assert "fulfilled reservation" in client.get("/api/audit?action=ISSUE_GAUGE&q=G-002").json()["items"][0]["details"]

    # Undoing that issue restores the reservation and the Reserved status.
    txn_id = r.json()["transaction"]["id"]
    r = undo(client, txn_id, "Issued to wrong job by mistake")
    assert r.status_code == 200, r.text
    g2 = gauge_by_id(client, "G-002")
    assert g2["status"] == "RESERVED"
    assert g2["reservation"]["badge"] == "B-0102"
    res = next(x for x in client.get("/api/reservations?status=ALL").json()["items"] if x["gauge_id"] == "G-002")
    assert res["status"] == "ACTIVE"


def test_duplicate_gauge_issuance_is_prevented(client):
    r1 = issue(client, "G-005", "B-0101", "J-5501")
    assert r1.status_code == 200
    # Same operator again, and a different operator both get a clear 409.
    r2 = issue(client, "G-005", "B-0101", "J-5501")
    assert r2.status_code == 409
    assert "not available" in r2.json()["detail"].lower()
    r3 = issue(client, "G-005", "B-0102", "J-5502")
    assert r3.status_code == 409
    # Only one issue transaction exists for G-005.
    ledger = [t for t in client.get("/api/transactions").json()["items"] if t["item_code"] == "G-005" and t["txn_type"] == "ISSUE"]
    assert len(ledger) == 1
    assert gauge_by_id(client, "G-005")["issued_to"]["badge"] == "B-0101"


def test_unknown_codes_jobs_and_bad_input_are_rejected(client):
    assert issue(client, "G-999", "B-0101", "J-5501").status_code == 404
    assert issue(client, "T-999", "B-0101", "J-5501").status_code == 404
    assert issue(client, "G-005", "B-9999", "J-5501").status_code == 404
    assert issue(client, "G-005", "B-0101", "J-9999").status_code == 404
    r = issue(client, "G-005", "B-0101", "")
    assert r.status_code in (409, 422)  # no job selected
    r = issue(client, "T-102", "B-0101", "J-5501", qty=0)
    assert r.status_code == 422
    assert gauge_by_id(client, "G-005")["status"] == "AVAILABLE"


# ---------------------------------------------------------------------------
# Cutting tools
# ---------------------------------------------------------------------------
def test_tool_issue_updates_stock_and_triggers_low_stock_alert(client):
    r = issue(client, "T-104", "B-0101", "J-5501", qty=2)
    assert r.status_code == 200, r.text
    assert "Stock left: 1" in r.json()["message"]
    t104 = tool_by_id(client, "T-104")
    assert t104["stock"] == 1
    assert t104["low_stock"] is True  # 1 <= min 2
    assert t104["outstanding"][0]["qty"] == 2  # Ravi's seeded 0 + 2

    d = client.get("/api/dashboard").json()
    assert d["tools_summary"]["low_stock_count"] == 1
    assert d["low_stock"][0]["tool_id"] == "T-104"
    assert d["tools_summary"]["total_units_in_stock"] == 59  # 61 on hand - 2 issued
    assert d["tools_summary"]["total_units_issued"] == 4

    # Requesting more than stock is rejected and stock is untouched.
    r = issue(client, "T-104", "B-0101", "J-5501", qty=5)
    assert r.status_code == 409
    assert "insufficient stock" in r.json()["detail"].lower()
    assert tool_by_id(client, "T-104")["stock"] == 1

    # Multiple quantity issue for T-102.
    r = issue(client, "T-102", "B-0102", "J-5503", qty=4)
    assert r.status_code == 200
    assert tool_by_id(client, "T-102")["stock"] == 2
    assert tool_by_id(client, "T-102")["low_stock"] is True


def test_good_worn_consumed_returns_update_stock_correctly(client):
    # Ravi has 2 x T-101 from the seed. Issue 2 more (stock 12 -> 10, outstanding 4).
    assert issue(client, "T-101", "B-0101", "J-5501", qty=2).status_code == 200
    assert tool_by_id(client, "T-101")["stock"] == 10
    # Issue 2 x T-104 (stock 3 -> 1).
    assert issue(client, "T-104", "B-0101", "J-5502", qty=2).status_code == 200
    assert tool_by_id(client, "T-104")["stock"] == 1

    # Multi-item batch return: T-101 good 2 + worn 1 + consumed 1 = 4; T-104 good 1 + consumed 1 = 2.
    r = ret(
        client,
        [
            {"code": "T-101", "good": 2, "worn": 1, "consumed": 1},
            {"code": "T-104", "good": 1, "worn": 0, "consumed": 1},
        ],
        "B-0101",
        "J-5501",
        notes="End of shift return",
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) == 2
    # Only GOOD units return to stock: T-101 10 + 2 = 12; T-104 1 + 1 = 2.
    t101 = tool_by_id(client, "T-101")
    t104 = tool_by_id(client, "T-104")
    assert t101["stock"] == 12
    assert t101["outstanding"] == []
    assert t104["stock"] == 2
    assert t104["low_stock"] is True  # 2 <= minimum 2, still at alert level
    assert t104["outstanding"] == []

    # Ledger + audit rows recorded with the classification.
    ledger = [t for t in client.get("/api/transactions").json()["items"] if t["txn_type"] == "RETURN"]
    assert len(ledger) == 2
    t101_txn = next(t for t in ledger if t["item_code"] == "T-101")
    assert (t101_txn["qty"], t101_txn["good_qty"], t101_txn["worn_qty"], t101_txn["consumed_qty"]) == (4, 2, 1, 1)
    audit = client.get("/api/audit?action=RETURN_TOOL&q=T-101").json()["items"]
    assert any("Good 2" in a["details"] and "Worn/Scrapped 1" in a["details"] and "Consumed 1" in a["details"] for a in audit)
    assert audit[0]["reason"] == "End of shift return"


def test_over_return_and_failed_batch_roll_back_everything(client):
    # Ravi has no T-102 outstanding.
    r = ret(client, [{"code": "T-102", "good": 1}], "B-0101")
    assert r.status_code == 409
    assert "only 0 outstanding" in r.json()["detail"]
    assert tool_by_id(client, "T-102")["stock"] == 6

    # Zero-quantity return line.
    r = ret(client, [{"code": "T-101", "good": 0, "worn": 0, "consumed": 0}], "B-0101")
    assert r.status_code == 422

    # Issue 2 x T-102 to Ravi (stock 6 -> 4). A batch whose second line is invalid must not commit the first line.
    assert issue(client, "T-102", "B-0101", "J-5501", qty=2).status_code == 200
    assert tool_by_id(client, "T-102")["stock"] == 4
    r = ret(
        client,
        [
            {"code": "T-102", "good": 2},
            {"code": "T-102", "good": 50},
        ],
        "B-0101",
    )
    assert r.status_code == 409
    t102 = tool_by_id(client, "T-102")
    assert t102["stock"] == 4  # first line rolled back
    assert t102["outstanding"][0]["qty"] == 2
    return_txns = [t for t in client.get("/api/transactions").json()["items"] if t["txn_type"] == "RETURN" and t["item_code"] == "T-102"]
    assert return_txns == []


# ---------------------------------------------------------------------------
# Reservations
# ---------------------------------------------------------------------------
def test_reservations_conflicts_and_cancel_flow(client):
    # Reserve available non-expired G-005 for Ravi on 2026-11-11.
    r = client.post(
        "/api/reservations",
        json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501", "reserved_for_date": "2026-11-11", "notes": "Setup job", "actor": ACTOR},
    )
    assert r.status_code == 201, r.text
    res_id = r.json()["reservation"]["id"]
    assert gauge_by_id(client, "G-005")["status"] == "RESERVED"

    # Conflicting reservation for another operator is blocked.
    r = client.post(
        "/api/reservations",
        json={"code": "G-005", "employee": "B-0102", "job_no": "J-5502", "reserved_for_date": "2026-11-12", "actor": ACTOR},
    )
    assert r.status_code == 409
    assert "cannot be reserved" in r.json()["detail"]

    # Reserved gauge cannot be issued to someone other than the reserver.
    r = issue(client, "G-005", "B-0102", "J-5502")
    assert r.status_code == 409
    assert "reserved for Ravi" in r.json()["detail"]

    # Past date and already-reserved/issued gauges are rejected.
    for payload, expected in [
        ({"code": "G-002", "employee": "B-0101", "job_no": "J-5501", "reserved_for_date": "2026-11-20"}, 409),
        ({"code": "T-102", "employee": "B-0101", "job_no": "J-5501", "reserved_for_date": "2026-11-20"}, 409),
        ({"code": "G-999", "employee": "B-0101", "job_no": "J-5501", "reserved_for_date": "2026-11-20"}, 404),
    ]:
        r = client.post("/api/reservations", json={**payload, "actor": ACTOR})
        assert r.status_code == expected, (payload, r.text)

    # G-005 is now reserved, so a past-date check needs another available gauge: add fresh G-011.
    client.post(
        "/api/gauges",
        json={"gauge_id": "G-011", "description": "Past date gauge", "serial_number": "TG-2", "calibration_expiry": "2027-01-01", "status": "AVAILABLE", "actor": ACTOR},
    )
    r = client.post(
        "/api/reservations",
        json={"code": "G-011", "employee": "B-0101", "job_no": "J-5501", "reserved_for_date": "2026-11-09", "actor": ACTOR},
    )
    assert r.status_code == 409 and "past" in r.json()["detail"].lower()
    assert gauge_by_id(client, "G-011")["status"] == "AVAILABLE"

    # Cancel the G-005 reservation (reason recorded in the audit trail).
    r = client.post(f"/api/reservations/{res_id}/cancel", json={"reason": "Job postponed", "actor": ACTOR})
    assert r.status_code == 200, r.text
    assert gauge_by_id(client, "G-005")["status"] == "AVAILABLE"
    r = client.post(f"/api/reservations/{res_id}/cancel", json={"reason": "Again", "actor": ACTOR})
    assert r.status_code == 409

    audit = client.get("/api/audit?action=CANCEL_RESERVATION&q=G-005").json()["items"]
    assert len(audit) == 1
    assert audit[0]["reason"] == "Job postponed"
    assert audit[0]["operator"] == "Ravi (B-0101)"

    # Upcoming reservations list only shows active ones.
    upcoming = client.get("/api/reservations").json()["items"]
    assert [r["gauge_id"] for r in upcoming] == ["G-002"]
    all_res = client.get("/api/reservations?status=ALL").json()["items"]
    assert len(all_res) == 2


# ---------------------------------------------------------------------------
# Undo / compensating transactions
# ---------------------------------------------------------------------------
def test_undo_creates_compensating_transaction_and_audit_entry(client):
    r = issue(client, "G-005", "B-0101", "J-5501")
    txn_id = r.json()["transaction"]["id"]

    r = undo(client, txn_id, "Scanned wrong item code")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["original_transaction"]["status"] == "UNDONE"
    assert body["undo_transaction"]["txn_type"] == "UNDO"
    assert body["undo_transaction"]["reverses_id"] == txn_id
    assert gauge_by_id(client, "G-005")["status"] == "AVAILABLE"

    # Original row is preserved (not deleted), undo entry is a new row.
    ledger = client.get("/api/transactions").json()["items"]
    original = next(t for t in ledger if t["id"] == txn_id)
    assert original["txn_type"] == "ISSUE" and original["status"] == "UNDONE"
    assert any(t["txn_type"] == "UNDO" and t["reverses_id"] == txn_id for t in ledger)

    # Audit entry written for the undo with user, operator, reason.
    audit = client.get("/api/audit?action=UNDO_ISSUE_GAUGE").json()["items"]
    assert len(audit) == 1
    assert audit[0]["reason"] == "Scanned wrong item code"
    assert audit[0]["user"] == ACTOR
    assert audit[0]["operator"] == "Ravi (B-0101)"
    assert f"#{txn_id}" in audit[0]["details"]

    # Cannot undo twice or undo an undo entry.
    r = undo(client, txn_id)
    assert r.status_code == 409
    undo_txn_id = body["undo_transaction"]["id"]
    assert undo(client, undo_txn_id).status_code == 409

    # Undo requires a reason.
    r2 = issue(client, "G-005", "B-0101", "J-5501")
    t2 = r2.json()["transaction"]["id"]
    assert client.post(f"/api/transactions/{t2}/undo", json={"reason": "", "actor": ACTOR}).status_code == 422
    assert client.post(f"/api/transactions/{t2}/undo", json={"reason": "ok", "actor": ACTOR}).status_code == 422
    assert client.post(f"/api/transactions/{t2}/undo", json={"reason": "Valid reason", "actor": ACTOR}).status_code == 200

    # Gauge that was already returned cannot have its issue undone.
    r3 = issue(client, "G-005", "B-0101", "J-5501")
    t3 = r3.json()["transaction"]["id"]
    assert ret(client, [{"code": "G-005"}], "B-0101").status_code == 200
    r = undo(client, t3)
    assert r.status_code == 409
    assert "already been returned" in r.json()["detail"]

    # Undo of a gauge return puts it back to Issued and is audited.
    return_txn = next(t for t in client.get("/api/transactions").json()["items"] if t["txn_type"] == "RETURN" and t["item_code"] == "G-005")
    r = undo(client, return_txn["id"], "Return entered by mistake")
    assert r.status_code == 200, r.text
    assert gauge_by_id(client, "G-005")["status"] == "ISSUED"
    assert len(client.get("/api/audit?action=UNDO_RETURN_GAUGE").json()["items"]) == 1
    # Now the original issue can be undone again.
    assert undo(client, t3, "Second correction after reversing the return").status_code == 200
    assert gauge_by_id(client, "G-005")["status"] == "AVAILABLE"


def test_tool_undo_restores_stock_and_respects_outstanding_and_stock_limits(client):
    # Issue 5 x T-103 (stock 40 -> 35), then undo -> stock 40.
    r = issue(client, "T-103", "B-0101", "J-5501", qty=5)
    issue_id = r.json()["transaction"]["id"]
    assert tool_by_id(client, "T-103")["stock"] == 35
    r = undo(client, issue_id, "Wrong quantity keyed in")
    assert r.status_code == 200, r.text
    assert tool_by_id(client, "T-103")["stock"] == 40
    assert len(client.get("/api/audit?action=UNDO_ISSUE_TOOL").json()["items"]) == 1

    # Return + undo return maths: issue 5, return good 2 (stock -3), undo return (stock back to -5), then undo issue (stock restored).
    r = issue(client, "T-103", "B-0101", "J-5501", qty=5)
    issue_id = r.json()["transaction"]["id"]
    assert tool_by_id(client, "T-103")["stock"] == 35
    r = ret(client, [{"code": "T-103", "good": 2, "worn": 1, "consumed": 2}], "B-0101")
    ret_id = r.json()["items"][0]["transaction"]["id"]
    assert tool_by_id(client, "T-103")["stock"] == 37
    # Undoing the issue while 5 units are outstanding? 5 are outstanding (return does not change outstanding of issued units? it does:
    # outstanding = issues(5) - returns(5) = 0 after full return, so undo issue must be blocked).
    r = undo(client, issue_id)
    assert r.status_code == 409
    assert "outstanding" in r.json()["detail"]

    # Undo the return -> stock 37 - 2 = 35, outstanding 5 again, audit UNDO_RETURN_TOOL.
    r = undo(client, ret_id, "Good/worn split was wrong")
    assert r.status_code == 200, r.text
    assert tool_by_id(client, "T-103")["stock"] == 35
    assert len(client.get("/api/audit?action=UNDO_RETURN_TOOL").json()["items"]) == 1
    # Now undo the issue -> stock 40.
    assert undo(client, issue_id, "Issue keyed to wrong job") .status_code == 200
    assert tool_by_id(client, "T-103")["stock"] == 40

    # Undo return blocked when the good units have since been issued out (not enough stock on hand).
    r = issue(client, "T-104", "B-0101", "J-5501", qty=2)  # stock 1, outstanding 2
    assert tool_by_id(client, "T-104")["stock"] == 1
    r = ret(client, [{"code": "T-104", "good": 2}], "B-0101")  # stock 3, outstanding 0
    ret_id = r.json()["items"][0]["transaction"]["id"]
    assert tool_by_id(client, "T-104")["stock"] == 3
    assert issue(client, "T-104", "B-0102", "J-5503", qty=3).status_code == 200  # stock 0
    r = undo(client, ret_id, "Try to reverse after stock re-issued")
    assert r.status_code == 409
    assert "not enough stock" in r.json()["detail"].lower()


def test_partial_tool_return_then_undo_issue_is_blocked(client):
    # T-101: Ravi outstanding 2 from seed. Issue 3 more (outstanding 5, stock 9), return 3 good (outstanding 2, stock 12).
    r = issue(client, "T-101", "B-0101", "J-5501", qty=3)
    issue_id = r.json()["transaction"]["id"]
    assert ret(client, [{"code": "T-101", "good": 3}], "B-0101").status_code == 200
    # Only 2 units are still outstanding, fewer than the 3 issued in that transaction -> undo is blocked.
    r = undo(client, issue_id)
    assert r.status_code == 409
    assert "only 2" in r.json()["detail"]
    assert tool_by_id(client, "T-101")["stock"] == 12


# ---------------------------------------------------------------------------
# Audit filters + corrections
# ---------------------------------------------------------------------------
def test_audit_log_filters(client):
    all_rows = client.get("/api/audit").json()
    assert "ISSUE_GAUGE" in all_rows["actions"]

    # Seed audit actions: G-001 issue, G-003 issue, G-004 issue, T-101 issue, G-002 reservation = 5 rows,
    # plus 1 LOGIN_SUCCESS row written when the supervisor test client signed in.
    assert all_rows["count"] == 6

    seeded_anomaly = client.get("/api/audit", params={"q": "G-003"}).json()["items"]
    assert len(seeded_anomaly) == 1
    assert seeded_anomaly[0]["operator"] == "Karthik (B-0103)"
    assert "2026-10-10" in seeded_anomaly[0]["details"]

    assert len(client.get("/api/audit", params={"operator": "karthik"}).json()["items"]) == 1
    assert client.get("/api/audit", params={"action": "RESERVE_GAUGE"}).json()["count"] == 1
    date_today = client.get("/api/audit", params={"date_from": "2026-11-10"}).json()["items"]
    assert [a["action"] for a in date_today] == ["LOGIN_SUCCESS"]
    assert client.get("/api/audit", params={"date_from": "2026-11-05", "date_to": "2026-11-05"}).json()["count"] == 1
    assert client.get("/api/audit", params={"user": "nobody"}).json()["count"] == 0

    # New actions become filterable.
    issue(client, "G-005", "B-0101", "J-5501")
    r = client.get("/api/audit", params={"action": "ISSUE_GAUGE", "date_from": "2026-11-10"})
    assert r.json()["count"] == 1
    assert r.json()["items"][0]["operator"] == "Ravi (B-0101)"


def test_gauge_corrections_are_audited_and_calibration_return_unblocks_issue(client):
    g7 = gauge_by_id(client, "G-007")
    # Missing reason is rejected by validation.
    r = client.patch(f"/api/gauges/{g7['id']}", json={"status": "AVAILABLE", "calibration_expiry": "2027-05-10", "reason": ""})
    assert r.status_code == 422
    # Available requires an expiry date.
    r = client.patch(f"/api/gauges/{g7['id']}", json={"status": "AVAILABLE", "reason": "Calibration done, forgot the date"})
    assert r.status_code == 409
    assert gauge_by_id(client, "G-007")["status"] == "CALIBRATION"

    # Return from calibration: set new expiry + Available.
    r = client.patch(
        f"/api/gauges/{g7['id']}",
        json={"status": "AVAILABLE", "calibration_expiry": "2027-05-10", "reason": "Calibration certificate #12345"},
    )
    assert r.status_code == 200, r.text
    g7 = gauge_by_id(client, "G-007")
    assert g7["status"] == "AVAILABLE"
    assert g7["calibration_expiry"] == "2027-05-10"
    assert g7["calibration_state"] == "VALID"

    audit = client.get("/api/audit", params={"action": "CORRECTION_GAUGE", "q": "G-007"}).json()["items"]
    assert len(audit) == 1
    assert audit[0]["reason"] == "Calibration certificate #12345"
    assert "CALIBRATION → AVAILABLE" in audit[0]["details"]
    assert audit[0]["user"] == ACTOR

    # Gauge is now issuable.
    assert issue(client, "G-007", "B-0101", "J-5501").status_code == 200

    # Issued gauges cannot have their status changed through corrections.
    g1 = gauge_by_id(client, "G-001")
    r = client.patch(f"/api/gauges/{g1['id']}", json={"status": "AVAILABLE", "reason": "Trying to bypass the return flow"})
    assert r.status_code == 409
    assert "cannot be changed by correction" in r.json()["detail"]

    # No changes -> 409.
    g5 = gauge_by_id(client, "G-005")
    r = client.patch(f"/api/gauges/{g5['id']}", json={"description": g5["description"], "reason": "No-op edit attempt"})
    assert r.status_code == 409


def test_tool_correction_audited(client):
    t = tool_by_id(client, "T-102")
    r = client.patch(f"/api/cutting-tools/{t['id']}", json={"new_stock": 5, "min_stock": 4, "reason": "Physical count", "actor": ACTOR})
    assert r.status_code == 200, r.text
    t = tool_by_id(client, "T-102")
    assert t["stock"] == 5
    assert t["min_stock"] == 4
    assert t["low_stock"] is False
    audit = client.get("/api/audit?action=CORRECTION_TOOL").json()["items"]
    assert len(audit) == 1
    assert "stock 6 → 5" in audit[0]["details"]
    assert audit[0]["reason"] == "Physical count"


def test_inactive_employee_can_still_return_items(client):
    # Karthik (B-0103) returns his seeded gauge G-003 - an explicit, audited action.
    r = ret(client, [{"code": "G-003", "condition": "AVAILABLE"}], "B-0103", notes="Returned by operator after exit")
    assert r.status_code == 200, r.text
    g3 = gauge_by_id(client, "G-003")
    assert g3["status"] == "AVAILABLE"
    assert g3["calibration_state"] == "DUE_SOON"  # expires today, still valid today
    # Because it still has a valid expiry today, it could be issued to an ACTIVE operator today.
    r = issue(client, "G-003", "B-0101", "J-5501")
    assert r.status_code == 200, r.text
    # The historical seeded issue and return remain in audit history.
    history = client.get("/api/audit", params={"q": "G-003"}).json()["items"]
    assert len(history) == 3  # seeded issue, return, new issue
    returns = [a for a in history if a["action"] == "RETURN_GAUGE"]
    assert len(returns) == 1
    assert returns[0]["operator"] == "Karthik (B-0103)"
    assert returns[0]["reason"] == "Returned by operator after exit"


# ---------------------------------------------------------------------------
# Concurrency
# ---------------------------------------------------------------------------
def test_concurrent_issue_attempts_allow_exactly_one_winner(db_session):
    # Two clerks scan the same available gauge (G-005) for two different operators at the same time.
    import threading

    barrier = threading.Barrier(2)

    def attempt(employee_badge):
        session = SessionLocal()
        try:
            barrier.wait(timeout=5)
            req = IssueRequest(code="G-005", employee=employee_badge, job_no="J-5501", qty=1, actor=ACTOR)
            result = services.issue_item(session, req)
            return ("ok", result["transaction"]["id"])
        except HTTPException as exc:
            session.rollback()
            return ("error", exc.status_code, exc.detail)
        except Exception as exc:  # pragma: no cover
            session.rollback()
            return ("exception", repr(exc))
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["B-0101", "B-0102"]))

    oks = [r for r in results if r[0] == "ok"]
    errors = [r for r in results if r[0] == "error"]
    assert len(oks) == 1, results
    assert len(errors) == 1, results
    assert errors[0][1] == 409

    with SessionLocal() as check:
        g5 = check.scalar(select(Gauge).where(Gauge.gauge_id == "G-005"))
        assert g5.status == GAUGE_ISSUED
        issue_txns = check.scalars(
            select(Transaction).where(Transaction.gauge_id == g5.id, Transaction.txn_type == "ISSUE", Transaction.status == TXN_ACTIVE)
        ).all()
        assert len(issue_txns) == 1
        issue_audits = check.scalars(select(AuditLog).where(AuditLog.action == "ISSUE_GAUGE", AuditLog.item.like("G-005%"))).all()
        assert len(issue_audits) == 1


def test_concurrent_reservation_attempts_allow_exactly_one_winner(db_session):
    import threading

    barrier = threading.Barrier(2)

    def attempt(employee_badge):
        session = SessionLocal()
        try:
            barrier.wait(timeout=5)
            req = services.ReservationCreate(
                code="G-005", employee=employee_badge, job_no="J-5501", reserved_for_date=services.clock.today_ist(),
                actor=ACTOR,
            )
            return ("ok", services.create_reservation(session, req)["reservation"]["id"])
        except HTTPException as exc:
            session.rollback()
            return ("error", exc.status_code, exc.detail)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["B-0101", "B-0102"]))

    assert len([r for r in results if r[0] == "ok"]) == 1, results
    errors = [r for r in results if r[0] == "error"]
    assert len(errors) == 1 and errors[0][1] == 409, results

    with SessionLocal() as check:
        active = check.scalars(select(Reservation).where(Reservation.status == RES_ACTIVE)).all()
        assert len(active) == 2  # seeded G-002 reservation + exactly one new G-005 reservation
        g5 = check.scalar(select(Gauge).where(Gauge.gauge_id == "G-005"))
        assert g5.status == GAUGE_RESERVED
        assert check.scalar(select(func.count()).select_from(Reservation).where(Reservation.gauge_id == g5.id, Reservation.status == RES_ACTIVE)) == 1


def test_concurrent_tool_issue_never_oversells(db_session):
    import threading

    # T-104 has stock 3. Three concurrent requests for 2 units each: only one can succeed.
    barrier = threading.Barrier(3)

    def attempt(_i):
        session = SessionLocal()
        try:
            barrier.wait(timeout=5)
            req = IssueRequest(code="T-104", employee="B-0101", job_no="J-5501", qty=2, actor=ACTOR)
            return ("ok", services.issue_item(session, req)["transaction"]["id"])
        except HTTPException as exc:
            session.rollback()
            return ("error", exc.status_code)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(attempt, range(3)))

    assert len([r for r in results if r[0] == "ok"]) == 1, results
    assert all(r[1] == 409 for r in results if r[0] == "error"), results
    with SessionLocal() as check:
        t104 = check.scalar(select(CuttingTool).where(CuttingTool.tool_id == "T-104"))
        assert t104.stock == 1  # 3 - 2, never negative
