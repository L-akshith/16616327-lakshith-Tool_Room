from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from .. import auth as auth_service
from ..auth import bearer_scheme, get_current_user
from ..database import get_db
from ..models import User
from ..schemas import LoginRequest, RegisterRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    result = auth_service.login(db, payload.username, payload.password, ip=_client_ip(request))
    # The raw token goes into an HttpOnly cookie only — it is never returned in the JSON body.
    auth_service.set_session_cookie(response, result.pop("token"))
    return {**result, "message": f"Signed in as {result['user']['name']}."}


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    result = auth_service.register(db, payload.username, payload.name, payload.password, ip=_client_ip(request))
    auth_service.set_session_cookie(response, result.pop("token"))
    return {**result, "message": f"Account created for {result['user']['name']}. You are signed in as a Tool Room Clerk."}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"user": auth_service.user_public(user)}


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bearer = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else None
    auth_service.logout(
        db,
        bearer_token=bearer,
        cookie_token=request.cookies.get(auth_service.COOKIE_NAME),
        user=user,
    )
    auth_service.clear_session_cookie(response)
    return {"message": f"Signed out {user.name}."}
