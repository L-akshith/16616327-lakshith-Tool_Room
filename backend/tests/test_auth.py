"""Authentication, registration, session security and role-based authorisation tests."""
import hashlib
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import auth as auth_service
from app import clock
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog, LoginAttempt, User, UserSession

CLERK = {"username": "clerk", "password": "clerk@123"}
SUPERVISOR = {"username": "supervisor", "password": "super@123"}
CSRF = {"X-CSRF-Protection": "1"}


def login(client, creds=CLERK):
    return client.post("/api/auth/login", json=creds)


def make_bearer_token(username="clerk"):
    """Create a session directly in the DB and return the raw bearer token (for API-client tests)."""
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        token, _ = auth_service._start_session(db, user)
        db.commit()
    return token


# ---------------------------------------------------------------------------
# Gatekeeping
# ---------------------------------------------------------------------------
def test_health_is_public_but_business_endpoints_require_login(anon_client):
    assert anon_client.get("/api/health").status_code == 200
    assert anon_client.get("/api").status_code == 200
    for path in ("/api/dashboard", "/api/gauges", "/api/cutting-tools", "/api/audit", "/api/transactions", "/api/meta", "/api/employees", "/api/auth/me"):
        r = anon_client.get(path)
        assert r.status_code == 401, path
        assert "sign in" in r.json()["detail"].lower()
    for path, body in (
        ("/api/issue", {"code": "G-005", "employee": "B-0101", "job_no": "J-5501"}),
        ("/api/returns", {"items": [{"code": "G-004"}], "employee": "B-0101"}),
        ("/api/reservations", {"code": "G-005", "employee": "B-0101", "reserved_for_date": "2026-11-11"}),
        ("/api/transactions/1/undo", {"reason": "no auth attempt"}),
        ("/api/reservations/1/cancel", {"reason": "no auth attempt"}),
        ("/api/auth/logout", {}),
    ):
        r = anon_client.post(path, json=body)
        assert r.status_code == 401, (path, r.text)


def test_login_sets_httponly_cookie_and_never_exposes_token_in_body(anon_client):
    r = login(anon_client, CLERK)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "token" not in body  # raw token must not be readable by JavaScript
    assert body["user"] == {
        "id": body["user"]["id"],
        "username": "clerk",
        "name": "Priya Nair",
        "role": "CLERK",
        "role_label": "Tool Room Clerk",
        "can_manage": False,
    }
    assert body["expires_at"].endswith("+05:30")
    set_cookie = r.headers.get("set-cookie", "")
    assert "tr_session=" in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "samesite=strict" in set_cookie.lower()
    assert "path=/" in set_cookie.lower()

    # The cookie jar now authenticates subsequent requests.
    me = anon_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "clerk"
    assert anon_client.get("/api/dashboard").status_code == 200

    # Audit log records the successful login (without any password).
    with SessionLocal() as db:
        rows = db.scalars(select(AuditLog).where(AuditLog.action == "LOGIN_SUCCESS")).all()
        assert len(rows) == 1
        assert rows[0].user == "Priya Nair"
        assert "clerk" in rows[0].item
        assert all("clerk@123" not in (row.details or "") for row in rows)


def test_invalid_credentials_and_bad_tokens_are_rejected(anon_client):
    r = login(anon_client, {"username": "clerk", "password": "wrong-password"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid username or password."
    r = login(anon_client, {"username": "no-such-user", "password": "whatever"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid username or password."  # same message: no account enumeration
    assert anon_client.cookies.get("tr_session") is None

    assert anon_client.get("/api/dashboard", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401
    assert anon_client.get("/api/dashboard", headers={"Authorization": "Basic abc"}).status_code == 401

    # Failed attempts are audited.
    with SessionLocal() as db:
        failed = db.scalars(select(AuditLog).where(AuditLog.action == "LOGIN_FAILED")).all()
        assert len(failed) == 2
        assert all("wrong-password" not in (row.details or "") and "whatever" not in (row.details or "") for row in failed)


def test_inactive_account_cannot_sign_in(anon_client):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "clerk"))
        user.active = False
        db.commit()
    r = login(anon_client, CLERK)
    assert r.status_code == 403
    assert "inactive" in r.json()["detail"].lower()
    assert anon_client.cookies.get("tr_session") is None
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "LOGIN_BLOCKED")) is not None


# ---------------------------------------------------------------------------
# CSRF + logout
# ---------------------------------------------------------------------------
def test_csrf_header_is_required_for_cookie_authenticated_writes(anon_client):
    assert login(anon_client, CLERK).status_code == 200

    # Cookie present, but no X-CSRF-Protection header -> blocked before any business logic.
    r = anon_client.post("/api/issue", json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501"})
    assert r.status_code == 403
    assert "csrf" in r.json()["detail"].lower()
    g5 = next(g for g in anon_client.get("/api/gauges").json()["items"] if g["gauge_id"] == "G-005")
    assert g5["status"] == "AVAILABLE"

    # Same request with the header succeeds.
    r = anon_client.post("/api/issue", headers=CSRF, json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501"})
    assert r.status_code == 200, r.text

    # GET requests never need the header.
    assert anon_client.get("/api/dashboard").status_code == 200


def test_bearer_token_clients_do_not_need_csrf_header(anon_client):
    token = make_bearer_token("clerk")
    r = anon_client.post(
        "/api/issue",
        headers={"Authorization": f"Bearer {token}"},
        json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501"},
    )
    assert r.status_code == 200, r.text
    # A bearer token is validated even if a stale/invalid cookie is also present.
    anon_client.cookies.set("tr_session", "garbage")
    r = anon_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert anon_client.get("/api/auth/me").status_code == 401


def test_logout_revokes_session_server_side_and_clears_cookie(anon_client):
    r = login(anon_client, CLERK)
    assert r.status_code == 200
    stolen_cookie_value = anon_client.cookies.get("tr_session")
    assert anon_client.get("/api/auth/me").status_code == 200

    out = anon_client.post("/api/auth/logout", headers=CSRF)
    assert out.status_code == 200
    assert "Priya Nair" in out.json()["message"]
    assert anon_client.cookies.get("tr_session") is None  # cleared from the browser
    assert anon_client.get("/api/auth/me").status_code == 401

    # Replaying the old cookie value fails: the session row is deleted server-side.
    replay = TestClient(app)
    old_cookie = {"Cookie": f"tr_session={stolen_cookie_value}"}
    assert replay.get("/api/auth/me", headers=old_cookie).status_code == 401
    assert replay.get("/api/dashboard", headers=old_cookie).status_code == 401

    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "LOGOUT")) is not None


def test_multiple_sessions_are_independent(anon_client):
    clerk_client = TestClient(app)
    supervisor_client = TestClient(app)
    assert login(clerk_client, CLERK).status_code == 200
    assert login(supervisor_client, SUPERVISOR).status_code == 200
    assert clerk_client.get("/api/auth/me").json()["user"]["role"] == "CLERK"
    assert supervisor_client.get("/api/auth/me").json()["user"]["role"] == "SUPERVISOR"
    assert clerk_client.post("/api/auth/logout", headers=CSRF).status_code == 200
    assert clerk_client.get("/api/auth/me").status_code == 401
    assert supervisor_client.get("/api/auth/me").status_code == 200


def test_expired_session_is_rejected(client):
    with SessionLocal() as db:
        for s in db.scalars(select(UserSession)).all():
            s.expires_at = clock.now() - timedelta(minutes=1)
        db.commit()
    r = client.get("/api/dashboard")
    assert r.status_code == 401
    assert "expired" in r.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
def test_clerk_can_do_daily_operations_and_spoofed_actor_is_ignored(anon_client):
    assert login(anon_client, CLERK).status_code == 200
    headers = CSRF

    # Client tries to spoof the audit user in the body — the server must ignore it.
    r = anon_client.post(
        "/api/issue",
        headers=headers,
        json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501", "actor": "Spoofed User"},
    )
    assert r.status_code == 200, r.text
    audit = anon_client.get("/api/audit?action=ISSUE_GAUGE&q=G-005").json()["items"]
    assert len(audit) == 1
    assert audit[0]["user"] == "Priya Nair"
    ledger = anon_client.get("/api/transactions").json()["items"]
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
    ledger = anon_client.get("/api/transactions").json()["items"]
    some_txn = next(t for t in ledger if t["undoable"])
    res_id = r.json()["reservation"]["id"]
    gauges = {g["gauge_id"]: g for g in anon_client.get("/api/gauges").json()["items"]}
    tools = {t["tool_id"]: t for t in anon_client.get("/api/cutting-tools").json()["items"]}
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
    audits = anon_client.get("/api/audit").json()["items"]
    assert not any(a["action"].startswith("UNDO") or a["action"].startswith("CORRECTION") for a in audits)
    still = {g["gauge_id"]: g for g in anon_client.get("/api/gauges").json()["items"]}
    assert still["G-007"]["status"] == "CALIBRATION"
    assert "G-099" not in still
    res = next(x for x in anon_client.get("/api/reservations?status=ALL").json()["items"] if x["id"] == res_id)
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


# ---------------------------------------------------------------------------
# Self-registration
# ---------------------------------------------------------------------------
def test_registration_creates_clerk_account_and_signs_in(anon_client):
    r = anon_client.post(
        "/api/auth/register",
        json={"username": "Asha.Verma", "name": "  Asha   Verma ", "password": "Toolroom#2026"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert "token" not in body
    assert body["user"]["username"] == "asha.verma"  # normalised to lower case
    assert body["user"]["name"] == "Asha Verma"
    assert body["user"]["role"] == "CLERK"
    assert body["user"]["can_manage"] is False
    assert "tr_session" in anon_client.cookies

    me = anon_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "asha.verma"

    # A registered clerk can do daily operations and is recorded by name in the audit trail.
    r = anon_client.post("/api/issue", headers=CSRF, json={"code": "G-005", "employee": "B-0101", "job_no": "J-5501"})
    assert r.status_code == 200, r.text
    audit = anon_client.get("/api/audit?action=ISSUE_GAUGE&q=G-005").json()["items"]
    assert audit[0]["user"] == "Asha Verma"
    reg = anon_client.get("/api/audit?action=USER_REGISTERED").json()["items"]
    assert len(reg) == 1 and "asha.verma" in reg[0]["item"]

    # ...but cannot undo (still a clerk).
    txn_id = r.json()["transaction"]["id"]
    r = anon_client.post(f"/api/transactions/{txn_id}/undo", headers=CSRF, json={"reason": "Trying to undo"})
    assert r.status_code == 403

    # Password is stored hashed with the iteration count, never in plain text.
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "asha.verma"))
        assert user.password_hash.startswith("pbkdf2_sha256$600000$")
        assert "Toolroom#2026" not in user.password_hash
        assert user.password_salt and len(user.password_salt) == 32
        assert user.role == "CLERK"


def test_registration_cannot_escalate_role(anon_client):
    r = anon_client.post(
        "/api/auth/register",
        json={"username": "sneaky", "name": "Sneaky User", "password": "Secret1234", "role": "SUPERVISOR", "can_manage": True, "is_supervisor": True},
    )
    assert r.status_code == 201, r.text
    assert r.json()["user"]["role"] == "CLERK"
    assert r.json()["user"]["can_manage"] is False
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.username == "sneaky")).role == "CLERK"
    # Even with the escalation attempt, supervisor-only actions stay forbidden.
    r = anon_client.post("/api/reservations/1/cancel", headers=CSRF, json={"reason": "Attempt cancel"})
    assert r.status_code == 403


def test_registration_validation(anon_client):
    def reg(**overrides):
        payload = {"username": "newuser", "name": "New User", "password": "GoodPass123"}
        payload.update(overrides)
        return anon_client.post("/api/auth/register", json=payload)

    # Username rules.
    for bad in ("ab", "bad user", "bad@user", "x" * 31):
        r = reg(username=bad)
        assert r.status_code == 422, (bad, r.text)
    # Password policy.
    r = reg(password="short1")
    assert r.status_code == 422 and "at least 8" in r.json()["detail"]
    r = reg(password="alllettersonly")
    assert r.status_code == 422 and "letter and one number" in r.json()["detail"]
    r = reg(password="1234567890")
    assert r.status_code == 422 and "letter and one number" in r.json()["detail"]
    r = reg(username="samepass1", password="samepass1")
    assert r.status_code == 422 and "same as the username" in r.json()["detail"]
    # Name too short.
    r = reg(name="A")
    assert r.status_code == 422
    assert anon_client.cookies.get("tr_session") is None

    # Valid registration works, duplicate (case-insensitive) is rejected.
    assert reg().status_code == 201
    anon_client.post("/api/auth/logout", headers=CSRF)
    r = reg(username="NEWUSER", name="Copy Cat", password="AnotherPass123")
    assert r.status_code == 409
    assert "already taken" in r.json()["detail"]
    # Existing seeded usernames are also protected.
    r = reg(username="supervisor", password="AnotherPass123")
    assert r.status_code == 409


def test_registration_can_be_disabled_by_administrator(anon_client, monkeypatch):
    monkeypatch.setenv("TOOLROOM_ALLOW_REGISTRATION", "false")
    r = anon_client.post("/api/auth/register", json={"username": "blocked", "name": "Blocked User", "password": "GoodPass123"})
    assert r.status_code == 403
    assert "disabled" in r.json()["detail"].lower()
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.username == "blocked")) is None


# ---------------------------------------------------------------------------
# Brute-force protection
# ---------------------------------------------------------------------------
def test_login_rate_limiting_locks_after_five_failures_and_recovers(anon_client):
    for i in range(5):
        r = login(anon_client, {"username": "clerk", "password": f"wrong-{i}"})
        assert r.status_code == 401, r.text

    # Sixth attempt is blocked even with the CORRECT password.
    r = login(anon_client, CLERK)
    assert r.status_code == 429
    assert "too many failed sign-in attempts" in r.json()["detail"].lower()
    assert r.headers.get("retry-after") == "900"
    assert anon_client.cookies.get("tr_session") is None

    # Another account is not locked out (per-username limit; IP limit is 20).
    other = TestClient(app)
    assert login(other, SUPERVISOR).status_code == 200

    # Every failed attempt is in the audit trail.
    with SessionLocal() as db:
        failed = db.scalars(select(AuditLog).where(AuditLog.action == "LOGIN_FAILED")).all()
        assert len(failed) == 5
        # Window passes (simulate 20 minutes later): the lock lifts.
        for attempt in db.scalars(select(LoginAttempt)).all():
            attempt.created_at = clock.now() - timedelta(minutes=20)
        db.commit()
    r = login(anon_client, CLERK)
    assert r.status_code == 200, r.text


def test_login_rate_limit_tracks_ip_across_usernames(anon_client):
    # 20 failures spread over different usernames from the same client IP -> IP limit trips.
    for i in range(20):
        r = login(anon_client, {"username": f"ghost{i}", "password": "Nope12345"})
        assert r.status_code == 401, (i, r.text)
    r = login(anon_client, CLERK)
    assert r.status_code == 429


# ---------------------------------------------------------------------------
# Hardening: headers, CORS, docs, body size, password storage
# ---------------------------------------------------------------------------
def test_security_headers_are_present(anon_client):
    for path in ("/api/health", "/api/dashboard"):
        r = anon_client.get(path)
        h = r.headers
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer"
        assert "camera=()" in h["permissions-policy"]
        assert "default-src 'self'" in h["content-security-policy"]
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert h["cache-control"] == "no-store"


def test_no_wildcard_cors_is_sent(anon_client):
    r = anon_client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    r = anon_client.options(
        "/api/issue",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"},
    )
    assert "access-control-allow-origin" not in r.headers


def test_interactive_docs_are_disabled_by_default(anon_client):
    assert anon_client.get("/docs").status_code == 404
    assert anon_client.get("/openapi.json").status_code == 404


def test_oversized_request_body_is_rejected(anon_client):
    r = anon_client.post("/api/auth/login", content=b"x" * 1_100_000, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_password_hashing_format_and_legacy_verification():
    encoded, salt = auth_service.hash_password("Secret123")
    assert encoded.startswith("pbkdf2_sha256$600000$")
    assert len(salt) == 32
    assert auth_service.verify_password("Secret123", encoded, salt) is True
    assert auth_service.verify_password("Secret124", encoded, salt) is False
    # Different salts mean the same password produces a different hash.
    encoded2, salt2 = auth_service.hash_password("Secret123")
    assert encoded != encoded2 and salt != salt2
    # Legacy format (plain hex digest at 200,000 iterations, as created by the previous version) still verifies.
    legacy_digest = hashlib.pbkdf2_hmac("sha256", b"Secret123", bytes.fromhex(salt), 200_000).hex()
    assert auth_service.verify_password("Secret123", legacy_digest, salt) is True
    assert auth_service.verify_password("wrong", legacy_digest, salt) is False
