"""Authentication and role-based authorisation tests."""
from fastapi.testclient import TestClient

from app.main import app

CLERK = {"username": "clerk", "password": "clerk@123"}
SUPERVISOR = {"username": "supervisor", "password": "super@123"}


def login(client, creds):
    return client.post("/api/auth/login", json=creds)


def test_health_is_public_but_business_endpoints_require_login(anon_client):
    assert anon_client.get("/api/health").status_code == 200
    for path in ("/api/dashboard", "/api/gauges", "/api/cutting-tools", "/api/audit", "/api/transactions", "/api/meta"):
        r = anon_client.get(path)
        assert r.status_code == 401, path
        assert "sign in" in r.json()["detail"].lower()
    for path, body in (
        ("/api/issue", {"code": "G-005", "employee": "B-0101", "job_no": "J-5501"}),
        ("/api/returns", {"items": [{"code": "G-004"}], "employee": "B-0101"}),
        ("/api/reservations", {"code": "G-005", "employee": "B-0101", "reserved_for_date": "2026-11-11"}),
        ("/api/transactions/1/undo", {"reason": "no auth attempt"}),
    ):
        r = anon_client.post(path, json=body)
        assert r.status_code == 401, path


def test_invalid_credentials_and_bad_tokens_are_rejected(anon_client):
    r = login(anon_client, {"username": "clerk", "password": "wrong-password"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid username or password."
    r = login(anon_client, {"username": "no-such-user", "password": "whatever"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid username or password."  # same message: no account enumeration
    assert anon_client.get("/api/dashboard", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401
    assert anon_client.get("/api/dashboard", headers={"Authorization": "Basic abc"}).status_code == 401


def test_login_me_and_logout_flow(anon_client):
    r = login(anon_client, CLERK)
    assert r.status_code == 200, r.text
    body = r.json()
    token = body["token"]
    assert body["user"] == {
        "id": body["user"]["id"],
        "username": "clerk",
        "name": "Priya Nair",
        "role": "CLERK",
        "role_label": "Tool Room Clerk",
        "can_manage": False,
    }
    assert body["expires_at"].endswith("+05:30")
    headers = {"Authorization": f"Bearer {token}"}

    me = anon_client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["user"]["role"] == "CLERK"
    assert anon_client.get("/api/dashboard", headers=headers).status_code == 200

    out = anon_client.post("/api/auth/logout", headers=headers)
    assert out.status_code == 200
    assert "Priya Nair" in out.json()["message"]
    # Token is revoked server-side.
    assert anon_client.get("/api/auth/me", headers=headers).status_code == 401
    assert anon_client.get("/api/dashboard", headers=headers).status_code == 401


def test_clerk_can_do_daily_operations_but_audit_user_comes_from_session(anon_client):
    r = login(anon_client, CLERK)
    token = r.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Client tries to spoof the audit user in the body — the server must ignore it.
    r = anon_client.post(
        "/api/issue",
        headers=headers,
        json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501", "actor": "Spoofed User"},
    )
    assert r.status_code == 200, r.text
    audit = anon_client.get("/api/audit?action=ISSUE_GAUGE&q=G-005", headers=headers).json()["items"]
    assert len(audit) == 1
    assert audit[0]["user"] == "Priya Nair"
    ledger = anon_client.get("/api/transactions", headers=headers).json()["items"]
    assert next(t for t in ledger if t["item_code"] == "G-005" and t["txn_type"] == "ISSUE")["actor"] == "Priya Nair"

    # Returns and creating a reservation are allowed for a clerk.
    r = anon_client.post("/api/returns", headers=headers, json={"items": [{"code": "G-005"}], "employee": "B-0101"})
    assert r.status_code == 200, r.text
    r = anon_client.post(
        "/api/reservations",
        headers=headers,
        json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501", "reserved_for_date": "2026-11-11"},
    )
    assert r.status_code == 201, r.text

    # Clerk cannot undo, correct master data, add gauges/tools or cancel a reservation.
    ledger = anon_client.get("/api/transactions", headers=headers).json()["items"]
    some_txn = next(t for t in ledger if t["undoable"])
    res_id = r.json()["reservation"]["id"]
    gauges = {g["gauge_id"]: g for g in anon_client.get("/api/gauges", headers=headers).json()["items"]}
    tools = {t["tool_id"]: t for t in anon_client.get("/api/cutting-tools", headers=headers).json()["items"]}
    forbidden = [
        ("POST", f"/api/transactions/{some_txn['id']}/undo", {"reason": "Clerk tries to undo"}),
        ("POST", f"/api/reservations/{res_id}/cancel", {"reason": "Clerk tries to cancel"}),
        ("PATCH", f"/api/gauges/{gauges['G-007']['id']}", {"status": "AVAILABLE", "calibration_expiry": "2027-01-01", "reason": "Clerk edit attempt"}),
        ("PATCH", f"/api/cutting-tools/{tools['T-102']['id']}", {"min_stock": 5, "reason": "Clerk edit attempt"}),
        ("POST", "/api/gauges", {"gauge_id": "G-099", "description": "x", "serial_number": "X-1", "calibration_expiry": "2027-01-01"}),
        ("POST", "/api/cutting-tools", {"tool_id": "T-199", "description": "x", "stock": 1, "min_stock": 1}),
    ]
    for method, path, body in forbidden:
        r = anon_client.request(method, path, headers=headers, json=body)
        assert r.status_code == 403, (method, path, r.text)
        assert "supervisor role" in r.json()["detail"].lower()

    # Nothing changed because of the forbidden attempts.
    audits = anon_client.get("/api/audit", headers=headers).json()["items"]
    assert not any(a["action"].startswith("UNDO") or a["action"].startswith("CORRECTION") for a in audits)
    still = {g["gauge_id"]: g for g in anon_client.get("/api/gauges", headers=headers).json()["items"]}
    assert still["G-007"]["status"] == "CALIBRATION"
    assert "G-099" not in still
    res = next(x for x in anon_client.get("/api/reservations?status=ALL", headers=headers).json()["items"] if x["id"] == res_id)
    assert res["status"] == "ACTIVE"


def test_supervisor_can_undo_correct_and_cancel_and_is_recorded_in_audit(client):
    # `client` fixture is signed in as supervisor (Vikram Rao).
    r = client.post("/api/issue", json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501"})
    assert r.status_code == 200
    txn_id = r.json()["transaction"]["id"]
    r = client.post(f"/api/transactions/{txn_id}/undo", json={"reason": "Supervisor correction"})
    assert r.status_code == 200, r.text
    audit = client.get("/api/audit?action=UNDO_ISSUE_GAUGE").json()["items"]
    assert len(audit) == 1
    assert audit[0]["user"] == "Vikram Rao"

    gauges = {g["gauge_id"]: g for g in client.get("/api/gauges").json()["items"]}
    r = client.patch(
        f"/api/gauges/{gauges['G-007']['id']}",
        json={"status": "AVAILABLE", "calibration_expiry": "2027-05-10", "reason": "Calibration certificate #12345"},
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/audit?action=CORRECTION_GAUGE").json()["items"][0]["user"] == "Vikram Rao"

    r = client.post("/api/reservations/1/cancel", json={"reason": "Job postponed"})
    assert r.status_code == 200, r.text
    assert client.get("/api/audit?action=CANCEL_RESERVATION").json()["items"][0]["user"] == "Vikram Rao"


def test_multiple_sessions_have_independent_tokens(anon_client):
    clerk = login(anon_client, CLERK).json()
    supervisor = login(anon_client, SUPERVISOR).json()
    clerk_h = {"Authorization": f"Bearer {clerk['token']}"}
    sup_h = {"Authorization": f"Bearer {supervisor['token']}"}
    assert anon_client.get("/api/auth/me", headers=clerk_h).json()["user"]["role"] == "CLERK"
    assert anon_client.get("/api/auth/me", headers=sup_h).json()["user"]["role"] == "SUPERVISOR"
    # Signing out one session does not affect the other.
    assert anon_client.post("/api/auth/logout", headers=clerk_h).status_code == 200
    assert anon_client.get("/api/auth/me", headers=clerk_h).status_code == 401
    assert anon_client.get("/api/auth/me", headers=sup_h).status_code == 200


def test_expired_session_is_rejected(client):
    from datetime import timedelta

    from app import clock
    from app.database import SessionLocal
    from app.models import UserSession

    # Force all sessions to be expired, then call an authenticated endpoint.
    with SessionLocal() as db:
        for s in db.query(UserSession).all():
            s.expires_at = clock.now() - timedelta(minutes=1)
        db.commit()
    r = client.get("/api/dashboard")
    assert r.status_code == 401
    assert "expired" in r.json()["detail"].lower()
