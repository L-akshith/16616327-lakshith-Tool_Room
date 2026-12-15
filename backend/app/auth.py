"""Authentication, registration, sessions and role-based authorisation.

Security design
---------------
- Passwords: PBKDF2-HMAC-SHA256 with a per-user random 16-byte salt. The stored
  hash records its iteration count (`pbkdf2_sha256$<iterations>$<hex>`), so the
  cost factor can be raised later without invalidating existing passwords.
- Sessions: login creates an opaque random token (256 bits). Only its SHA-256
  hash is stored in `user_sessions`. The raw token is sent to the browser in an
  HttpOnly + SameSite=Strict cookie (`tr_session`), so JavaScript (and therefore
  XSS) cannot read it. API clients may instead send `Authorization: Bearer`.
- CSRF: cookie-authenticated requests with an unsafe method (POST/PATCH/...)
  must carry `X-CSRF-Protection: 1`. Browsers cannot add custom headers to
  cross-site requests without a CORS preflight, and CORS is disabled by default.
- Brute force: failed logins are recorded in `login_attempts`; 5 failures per
  username or 20 per IP within 15 minutes trigger HTTP 429 for the window.
  Unknown usernames still run a dummy hash to equalise response timing, and the
  error message is identical for unknown user and wrong password.
- Audit: LOGIN_SUCCESS, LOGIN_FAILED, LOGIN_BLOCKED, LOGOUT and USER_REGISTERED
  are written to the append-only audit log (never containing passwords).
- Registration: self-service accounts are ALWAYS created with the lowest role
  (CLERK); nobody can self-register as SUPERVISOR. Can be disabled with
  TOOLROOM_ALLOW_REGISTRATION=false.
"""
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import clock
from .database import get_db
from .models import (
    ROLE_CLERK,
    ROLE_SUPERVISOR,
    AuditLog,
    LoginAttempt,
    User,
    UserSession,
)

DEFAULT_ITERATIONS = 600_000
LEGACY_ITERATIONS = 200_000  # hashes created before the iteration count was stored
SESSION_HOURS = 12
COOKIE_NAME = "tr_session"
CSRF_HEADER = "x-csrf-protection"
MAX_FAILED_PER_USERNAME = 5
MAX_FAILED_PER_IP = 20
FAILURE_WINDOW_MINUTES = 15
MIN_PASSWORD_LENGTH = 8
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")

bearer_scheme = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Password + token helpers
# ---------------------------------------------------------------------------
def hash_password(password: str, salt_hex: str | None = None, iterations: int = DEFAULT_ITERATIONS) -> tuple[str, str]:
    """Return (encoded_hash, salt_hex). encoded_hash = 'pbkdf2_sha256$<iterations>$<digest_hex>'."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${digest.hex()}", salt.hex()


def verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    if expected_hash.startswith("pbkdf2_sha256$"):
        try:
            _, iterations_text, digest_hex = expected_hash.split("$", 2)
            iterations = int(iterations_text)
        except ValueError:
            return False
    else:  # legacy rows stored only the hex digest
        digest_hex, iterations = expected_hash, LEGACY_ITERATIONS
    candidate, _ = hash_password(password, salt_hex, iterations)
    candidate_digest = candidate.split("$", 2)[2]
    return hmac.compare_digest(candidate_digest, digest_hex)


# Used to equalise timing when the username does not exist (prevents user enumeration by timing).
_DUMMY_HASH, _DUMMY_SALT = hash_password(secrets.token_urlsafe(24))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def validate_password(password: str, username: str = "") -> None:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(422, f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    if len(password) > 200:
        raise HTTPException(422, "Password must be at most 200 characters long.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise HTTPException(422, "Password must contain at least one letter and one number.")
    if username and password.lower() == username.lower():
        raise HTTPException(422, "Password must not be the same as the username.")


def user_public(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "name": user.name,
        "role": user.role,
        "role_label": "Supervisor" if user.role == ROLE_SUPERVISOR else "Tool Room Clerk",
        "can_manage": user.role == ROLE_SUPERVISOR,
    }


# ---------------------------------------------------------------------------
# Configuration helpers
# ---------------------------------------------------------------------------
def registration_enabled() -> bool:
    return os.getenv("TOOLROOM_ALLOW_REGISTRATION", "true").strip().lower() not in ("0", "false", "no", "off")


def cookie_secure() -> bool:
    """Set TOOLROOM_COOKIE_SECURE=true when serving over HTTPS (e.g. behind a TLS reverse proxy)."""
    return os.getenv("TOOLROOM_COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes")


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        samesite="strict",
        secure=cookie_secure(),
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/", httponly=True, samesite="strict", secure=cookie_secure())


# ---------------------------------------------------------------------------
# Audit helper (kept local to avoid a circular import with services.py)
# ---------------------------------------------------------------------------
def _audit(db: Session, *, action: str, user: str, item: str, details: str, timestamp: datetime | None = None, operator: str = "—") -> None:
    db.add(
        AuditLog(
            timestamp=timestamp or clock.now(),
            user=user,
            operator=operator,
            item=item,
            action=action,
            reason=None,
            details=details,
        )
    )


# ---------------------------------------------------------------------------
# Session lifecycle
# ---------------------------------------------------------------------------
def _start_session(db: Session, user: User) -> tuple[str, datetime]:
    now = clock.now()
    expires = now + timedelta(hours=SESSION_HOURS)
    token = secrets.token_urlsafe(32)
    db.add(UserSession(token_hash=hash_token(token), user_id=user.id, created_at=now, expires_at=expires))
    return token, expires


def _cleanup(db: Session, now: datetime) -> None:
    """Drop expired sessions and stale failed-login records."""
    db.execute(delete(UserSession).where(UserSession.expires_at < now))
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < now - timedelta(minutes=FAILURE_WINDOW_MINUTES)))


def _too_many_failures(db: Session, username: str, ip: str, now: datetime) -> bool:
    window_start = now - timedelta(minutes=FAILURE_WINDOW_MINUTES)
    by_user = db.scalar(
        select(func.count()).select_from(LoginAttempt).where(LoginAttempt.username == username, LoginAttempt.created_at >= window_start)
    ) or 0
    by_ip = db.scalar(
        select(func.count()).select_from(LoginAttempt).where(LoginAttempt.ip_address == ip, LoginAttempt.created_at >= window_start)
    ) or 0
    return by_user >= MAX_FAILED_PER_USERNAME or by_ip >= MAX_FAILED_PER_IP


# ---------------------------------------------------------------------------
# Login / registration / logout
# ---------------------------------------------------------------------------
def login(db: Session, username: str, password: str, ip: str = "unknown") -> dict:
    username = (username or "").strip().lower()
    now = clock.now()
    _cleanup(db, now)

    if _too_many_failures(db, username, ip, now):
        db.commit()  # persist the cleanup
        raise HTTPException(
            429,
            f"Too many failed sign-in attempts. Please wait {FAILURE_WINDOW_MINUTES} minutes and try again.",
            headers={"Retry-After": str(FAILURE_WINDOW_MINUTES * 60)},
        )

    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        # Run a dummy hash so unknown usernames take as long as wrong passwords.
        verify_password(password or "", _DUMMY_HASH, _DUMMY_SALT)
        ok = False
    else:
        ok = verify_password(password or "", user.password_hash, user.password_salt)
    # Same generic error for unknown user and wrong password (no account enumeration).
    if not ok:
        label = username or "(blank)"
        db.add(LoginAttempt(username=label, ip_address=ip[:64], created_at=now))
        _audit(
            db,
            action="LOGIN_FAILED",
            user="—",
            item=f"username '{label}'",
            details=f"Failed sign-in attempt from {ip} (wrong username or password)",
            timestamp=now,
        )
        db.commit()
        raise HTTPException(401, "Invalid username or password.")

    if not user.active:
        _audit(
            db,
            action="LOGIN_BLOCKED",
            user=user.name,
            item=f"username '{username}'",
            details=f"Inactive account sign-in attempt from {ip}",
            timestamp=now,
        )
        db.commit()
        raise HTTPException(403, "This account is inactive. Contact the tool-room supervisor.")

    db.execute(delete(LoginAttempt).where(LoginAttempt.username == username))
    token, expires = _start_session(db, user)
    _audit(
        db,
        action="LOGIN_SUCCESS",
        user=user.name,
        item=f"username '{username}'",
        details=f"Signed in from {ip}",
        timestamp=now,
    )
    db.commit()
    return {"token": token, "expires_at": clock.iso(expires), "user": user_public(user)}


def register(db: Session, username: str, name: str, password: str, ip: str = "unknown") -> dict:
    """Self-registration. Always creates a CLERK account and signs the new user in."""
    if not registration_enabled():
        raise HTTPException(403, "Self-registration is disabled. Contact the tool-room supervisor to create an account.")
    username = (username or "").strip().lower()
    name = " ".join((name or "").split())
    if not USERNAME_PATTERN.match(username):
        raise HTTPException(422, "Username must be 3–30 characters and may contain only letters, numbers, dot, dash or underscore.")
    if len(name) < 2:
        raise HTTPException(422, "Full name must be at least 2 characters.")
    validate_password(password, username=username)
    if db.scalar(select(User).where(User.username == username)) is not None:
        raise HTTPException(409, f"Username '{username}' is already taken. Choose another or sign in instead.")

    now = clock.now()
    pw_hash, salt = hash_password(password)
    user = User(
        username=username,
        name=name[:80],
        role=ROLE_CLERK,  # never allow self-registration as supervisor
        password_hash=pw_hash,
        password_salt=salt,
        active=True,
        created_at=now,
    )
    db.add(user)
    db.flush()
    _audit(
        db,
        action="USER_REGISTERED",
        user=user.name,
        item=f"user '{username}'",
        details=f"Self-registered account created with role CLERK from {ip}",
        timestamp=now,
    )
    token, expires = _start_session(db, user)
    _audit(
        db,
        action="LOGIN_SUCCESS",
        user=user.name,
        item=f"username '{username}'",
        details=f"Signed in from {ip} (after registration)",
        timestamp=now,
    )
    db.commit()
    return {"token": token, "expires_at": clock.iso(expires), "user": user_public(user)}


def logout(db: Session, *, bearer_token: str | None, cookie_token: str | None, user: User) -> None:
    for raw in (bearer_token, cookie_token):
        if not raw:
            continue
        session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(raw)))
        if session is not None:
            db.delete(session)
    _audit(
        db,
        action="LOGOUT",
        user=user.name,
        item=f"username '{user.username}'",
        details="Signed out; session revoked",
    )
    db.commit()


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------
def _unauthorised(message: str) -> HTTPException:
    return HTTPException(401, message, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token: str | None = None
    from_cookie = False
    if credentials is not None and credentials.scheme.lower() == "bearer" and credentials.credentials:
        token = credentials.credentials
    else:
        token = request.cookies.get(COOKIE_NAME)
        from_cookie = bool(token)

    if not token:
        raise _unauthorised("Not signed in. Please sign in to continue.")

    # CSRF defence for cookie-authenticated state-changing requests.
    if from_cookie and request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get(CSRF_HEADER) != "1":
            raise HTTPException(403, "CSRF protection check failed: missing X-CSRF-Protection header.")

    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if session is None:
        raise _unauthorised("Session is invalid or has been signed out. Please sign in again.")
    if clock.to_ist(session.expires_at) < clock.now():
        db.delete(session)
        db.commit()
        raise _unauthorised(f"Your session has expired after {SESSION_HOURS} hours. Please sign in again.")
    user = db.get(User, session.user_id)
    if user is None or not user.active:
        raise _unauthorised("This account is no longer active. Contact the tool-room supervisor.")
    return user


def require_supervisor(user: User = Depends(get_current_user)) -> User:
    if user.role != ROLE_SUPERVISOR:
        raise HTTPException(
            403,
            f"This action requires the Supervisor role. You are signed in as {user.name} ({user.username}), "
            "Tool Room Clerk. Ask a supervisor to sign in for undo, corrections, master-data changes or "
            "cancelling reservations.",
        )
    return user
