"""The dependency that gives protected endpoints the signed-in user.

The identity comes only from the session token. Nothing else in a request
(body, query, headers) can name a user.
"""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.accounts import find_valid_session
from app.database import get_db
from app.errors import unauthenticated
from app.models import User, UserSession

_bearer = HTTPBearer(
    auto_error=False, description="Session token from POST /auth/login"
)


def current_session(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> UserSession:
    if credentials is None:
        raise unauthenticated()
    session = find_valid_session(db, credentials.credentials)
    if session is None:
        raise unauthenticated()
    return session


def current_user(
    session: Annotated[UserSession, Depends(current_session)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    user = db.get(User, session.user_id)
    if user is None:  # cannot happen: sessions are deleted with the user
        raise unauthenticated()
    return user


CurrentSession = Annotated[UserSession, Depends(current_session)]
CurrentUser = Annotated[User, Depends(current_user)]
