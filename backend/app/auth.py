"""Authentication and role-based authorisation.

- Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes (stdlib only).
- Login creates an opaque random token; only its SHA-256 hash is stored in the
  `user_sessions` table, so a database leak does not reveal usable tokens.
- The signed-in user is resolved from `Authorization: Bearer <token>` on every
  request; the audit trail's `user` field is taken from this object on the
  server, never trusted from the request body.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock
from .database import get_db
from .models import ROLE_SUPERVISOR, User, UserSession

PBKDF2_ITERATIONS = 200_000
SESSION_HOURS = 12

bearer_scheme = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Password + token helpers
# ---------------------------------------------------------------------------
def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    """Return (hash_hex, salt_hex)."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return digest.hex(), salt.hex()


def verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    candidate, _ = hash_password(password, salt_hex)
    return hmac.compare_digest(candidate, expected_hash)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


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
# Login / logout
# ---------------------------------------------------------------------------
def login(db: Session, username: str, password: str) -> dict:
    username = (username or "").strip().lower()
    user = db.scalar(select(User).where(User.username == username)) if username else None
    # Same generic error for unknown user and wrong password (no account enumeration).
    if user is None or not verify_password(password or "", user.password_hash, user.password_salt):
        raise HTTPException(401, "Invalid username or password.")
    if not user.active:
        raise HTTPException(403, "This account is inactive. Contact the tool-room supervisor.")
    now = clock.now()
    expires = now + timedelta(hours=SESSION_HOURS)
    token = secrets.token_urlsafe(32)
    db.add(UserSession(token_hash=hash_token(token), user_id=user.id, created_at=now, expires_at=expires))
    db.commit()
    return {"token": token, "expires_at": clock.iso(expires), "user": user_public(user)}


def logout(db: Session, credentials: HTTPAuthorizationCredentials | None) -> None:
    if credentials is None or credentials.scheme.lower() != "bearer":
        return
    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(credentials.credentials)))
    if session is not None:
        db.delete(session)
        db.commit()


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------
def _unauthorised(message: str) -> HTTPException:
    return HTTPException(401, message, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _unauthorised("Not signed in. Please sign in to continue.")
    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(credentials.credentials)))
    if session is None:
        raise _unauthorised("Session is invalid or has been signed out. Please sign in again.")
    if clock.to_ist(session.expires_at) < clock.now():
        db.delete(session)
        db.commit()
        raise _unauthorised("Your session has expired after 12 hours. Please sign in again.")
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
