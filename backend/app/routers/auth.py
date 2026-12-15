from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from .. import auth as auth_service
from ..auth import bearer_scheme, get_current_user
from ..database import get_db
from ..models import User
from ..schemas import LoginRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    return auth_service.login(db, payload.username, payload.password)


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"user": auth_service.user_public(user)}


@router.post("/logout")
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    auth_service.logout(db, credentials)
    return {"message": f"Signed out {user.name}."}
