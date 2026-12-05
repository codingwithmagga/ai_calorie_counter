"""Accounts, sessions and the login rate limit.

Functions commit themselves when they change something that must survive an
error response (failed logins are counted even though the request then fails).
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import diary, security
from app.errors import invalid_credentials, rate_limited
from app.models import LoginFailure, User, UserSession

RATE_WINDOW = timedelta(minutes=15)
MAX_FAILURES_PER_NAME = 5
MAX_FAILURES_PER_IP = 20
SESSION_SLIDING = timedelta(days=90)  # each use extends the session by this
SESSION_ABSOLUTE = timedelta(days=365)  # but never beyond this after sign-in
_NAME_COLUMN_LENGTH = 64


class AccountError(ValueError):
    """An operator mistake (bad name, short password, duplicate). Safe to print."""


def check_password_rules(password: str) -> None:
    if len(password) < security.MIN_PASSWORD_LENGTH:
        raise AccountError(
            f"The password must have at least {security.MIN_PASSWORD_LENGTH} characters."
        )
    if len(password) > security.MAX_PASSWORD_LENGTH:
        raise AccountError(
            f"The password must have at most {security.MAX_PASSWORD_LENGTH} characters."
        )


def get_user_by_name(db: Session, login_name: str) -> User | None:
    name = security.normalize_login_name(login_name)
    return db.scalar(select(User).where(User.login_name == name))


def create_user(db: Session, login_name: str, password: str) -> User:
    name = security.normalize_login_name(login_name)
    if not security.is_valid_login_name(name):
        raise AccountError(
            f"The login name must have 2 to {security.MAX_LOGIN_NAME_LENGTH} "
            "characters: letters, digits, dot, dash, underscore."
        )
    check_password_rules(password)
    if get_user_by_name(db, name) is not None:
        raise AccountError("A user with this login name already exists.")
    user = User(login_name=name, password_hash=security.hash_password(password))
    db.add(user)
    db.commit()
    return user


def revoke_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=security.now())
    )


def reset_password(db: Session, login_name: str, password: str) -> None:
    """Set a new password and sign the user out everywhere."""
    check_password_rules(password)
    user = get_user_by_name(db, login_name)
    if user is None:
        raise AccountError("No user with this login name.")
    user.password_hash = security.hash_password(password)
    revoke_all_sessions(db, user.id)
    db.execute(delete(LoginFailure).where(LoginFailure.login_name == user.login_name))
    db.commit()


def delete_user(db: Session, user: User) -> None:
    """Delete the user with the diary. Sessions go by ON DELETE CASCADE.

    Diary entries would cascade too; they are deleted explicitly so that the
    rule does not depend on the schema alone. Later issues that add user-owned
    data extend this and its test.
    """
    diary.delete_all_entries(db, user.id)
    db.execute(delete(LoginFailure).where(LoginFailure.login_name == user.login_name))
    db.execute(delete(User).where(User.id == user.id))
    db.commit()


# --- login rate limit --------------------------------------------------------


def _retry_after(db: Session, column: str, value: str, now: datetime) -> int:
    col = LoginFailure.login_name if column == "name" else LoginFailure.client_ip
    oldest = db.scalar(
        select(func.min(LoginFailure.created_at)).where(
            col == value, LoginFailure.created_at > now - RATE_WINDOW
        )
    )
    if oldest is None:
        return int(RATE_WINDOW.total_seconds())
    return int((oldest + RATE_WINDOW - now).total_seconds()) + 1


def _count_failures(db: Session, column: str, value: str, now: datetime) -> int:
    col = LoginFailure.login_name if column == "name" else LoginFailure.client_ip
    return (
        db.scalar(
            select(func.count())
            .select_from(LoginFailure)
            .where(col == value, LoginFailure.created_at > now - RATE_WINDOW)
        )
        or 0
    )


def check_login_allowed(db: Session, name: str, client_ip: str) -> None:
    """Raise rate_limited when the account or the address has failed too often."""
    now = security.now()
    db.execute(delete(LoginFailure).where(LoginFailure.created_at <= now - RATE_WINDOW))
    waits: list[int] = []
    if _count_failures(db, "name", name, now) >= MAX_FAILURES_PER_NAME:
        waits.append(_retry_after(db, "name", name, now))
    if _count_failures(db, "ip", client_ip, now) >= MAX_FAILURES_PER_IP:
        waits.append(_retry_after(db, "ip", client_ip, now))
    if waits:
        db.commit()
        raise rate_limited(max(waits))


def record_failure(db: Session, name: str, client_ip: str) -> None:
    db.add(
        LoginFailure(
            login_name=name[:_NAME_COLUMN_LENGTH],
            client_ip=client_ip[:_NAME_COLUMN_LENGTH],
            created_at=security.now(),
        )
    )
    db.commit()


def authenticate(db: Session, login_name: str, password: str, client_ip: str) -> User:
    """Check name and password. One error, one cost, for unknown name and wrong password."""
    name = security.normalize_login_name(login_name)[:_NAME_COLUMN_LENGTH]
    check_login_allowed(db, name, client_ip)
    user = db.scalar(select(User).where(User.login_name == name))
    ok = security.verify_password(user.password_hash if user else None, password)
    if user is None or not ok:
        record_failure(db, name, client_ip)
        raise invalid_credentials()
    db.execute(delete(LoginFailure).where(LoginFailure.login_name == name))
    db.commit()
    return user


# --- sessions ---------------------------------------------------------------


def start_session(db: Session, user: User) -> tuple[str, UserSession]:
    """Create a session. Returns the token (shown once) and the stored row."""
    token = security.new_token()
    now = security.now()
    session = UserSession(
        user_id=user.id,
        token_hash=security.hash_token(token),
        created_at=now,
        last_used_at=now,
        expires_at=now + SESSION_SLIDING,
    )
    db.add(session)
    db.commit()
    return token, session


def find_valid_session(db: Session, token: str) -> UserSession | None:
    """The session for this token, extended by one use; None if it is not valid."""
    session = db.scalar(
        select(UserSession).where(UserSession.token_hash == security.hash_token(token))
    )
    now = security.now()
    if (
        session is None
        or session.revoked_at is not None
        or session.expires_at <= now
        or session.created_at + SESSION_ABSOLUTE <= now
    ):
        return None
    session.last_used_at = now
    session.expires_at = min(
        now + SESSION_SLIDING, session.created_at + SESSION_ABSOLUTE
    )
    db.commit()
    return session


def end_session(db: Session, session: UserSession) -> None:
    session.revoked_at = security.now()
    db.commit()
