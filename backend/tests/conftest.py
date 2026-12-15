"""Test configuration.

The test database is a throw-away SQLite file in a temp directory. Environment
variables must be set BEFORE importing the app modules.
"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="toolroom_tests_"))
os.environ["TOOLROOM_DB"] = str(_TMP / "test.db")
os.environ["TOOLROOM_BUSINESS_DATE"] = "2026-11-10"

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import seed as seed_module  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402


def _fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_module.seed(db)


@pytest.fixture()
def client():
    """Signed-in TestClient (Supervisor) using the HttpOnly session cookie.

    The TestClient cookie jar keeps `tr_session` after login; the custom CSRF header is
    sent by default because the frontend does the same on every request.
    """
    _fresh_db()
    with TestClient(app) as c:
        login = c.post("/api/auth/login", json={"username": "supervisor", "password": "super@123"})
        assert login.status_code == 200, login.text
        assert c.cookies.get("tr_session")
        c.headers.update({"X-CSRF-Protection": "1"})
        yield c


@pytest.fixture()
def anon_client():
    """Unauthenticated TestClient with a fresh database (for auth tests)."""
    _fresh_db()
    yield TestClient(app)


@pytest.fixture()
def db_session():
    _fresh_db()
    with SessionLocal() as db:
        yield db
