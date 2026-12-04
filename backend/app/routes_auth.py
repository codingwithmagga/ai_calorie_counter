import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import accounts, security
from app.auth import CurrentSession, CurrentUser
from app.database import get_db
from app.errors import ErrorResponse, invalid_credentials

router = APIRouter()

_AUTH_ERRORS: dict[int | str, dict[str, Any]] = {401: {"model": ErrorResponse}}


class LoginRequest(BaseModel):
    login_name: Annotated[str, Field(max_length=128)]
    password: Annotated[str, Field(max_length=1024, repr=False)]


class UserOut(BaseModel):
    id: uuid.UUID
    login_name: str


class LoginResponse(BaseModel):
    token: str
    expires_at: datetime
    user: UserOut


class DeleteAccountRequest(BaseModel):
    password: Annotated[str, Field(max_length=1024, repr=False)]


def _client_ip(request: Request) -> str:
    # Only the address of the connection. The proxy's forwarded address is
    # applied by the server (uvicorn, trusted proxies only), never read here.
    return request.client.host if request.client else "unknown"


@router.post(
    "/auth/login",
    response_model=LoginResponse,
    responses={**_AUTH_ERRORS, 429: {"model": ErrorResponse}},
    tags=["auth"],
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> LoginResponse:
    user = accounts.authenticate(
        db, body.login_name, body.password, _client_ip(request)
    )
    token, session = accounts.start_session(db, user)
    response.headers["Cache-Control"] = "no-store"
    return LoginResponse(
        token=token,
        expires_at=session.expires_at,
        user=UserOut(id=user.id, login_name=user.login_name),
    )


@router.post("/auth/logout", status_code=204, responses=_AUTH_ERRORS, tags=["auth"])
def logout(
    session: CurrentSession, db: Annotated[Session, Depends(get_db)]
) -> Response:
    """Ends only this session; other devices stay signed in."""
    accounts.end_session(db, session)
    return Response(status_code=204)


@router.get("/auth/me", response_model=UserOut, responses=_AUTH_ERRORS, tags=["auth"])
def me(user: CurrentUser) -> UserOut:
    return UserOut(id=user.id, login_name=user.login_name)


@router.delete(
    "/account",
    status_code=204,
    responses={**_AUTH_ERRORS, 429: {"model": ErrorResponse}},
    tags=["auth"],
)
def delete_account(
    body: DeleteAccountRequest,
    request: Request,
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Delete the signed-in account and all its sessions. Needs the password."""
    ip = _client_ip(request)
    accounts.check_login_allowed(db, user.login_name, ip)
    if not security.verify_password(user.password_hash, body.password):
        accounts.record_failure(db, user.login_name, ip)
        raise invalid_credentials()
    accounts.delete_user(db, user)
    return Response(status_code=204)
