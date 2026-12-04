"""Password hashing, session tokens and login-name rules.

Nothing here logs. Passwords and tokens must never reach a log line.
"""

import hashlib
import re
import secrets
import unicodedata
from datetime import UTC, datetime

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256  # bounds the work an attacker can make us do
MAX_LOGIN_NAME_LENGTH = 32

_NAME = re.compile(rf"[\w.\-]{{2,{MAX_LOGIN_NAME_LENGTH}}}")
_hasher = PasswordHasher()
# Verified against when the login name is unknown, so that a missing user costs
# the same time as a wrong password.
_DUMMY_HASH = _hasher.hash("not-a-real-password-just-for-timing")


def now() -> datetime:
    """The current time. Tests replace this to move the clock."""
    return datetime.now(UTC)


def normalize_login_name(raw: str) -> str:
    """Lower case, Unicode NFKC, surrounding spaces removed."""
    return unicodedata.normalize("NFKC", raw).strip().lower()


def is_valid_login_name(normalized: str) -> bool:
    return _NAME.fullmatch(normalized) is not None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """True if the password matches. Takes the same time for no hash at all."""
    if password_hash is None:
        _verify_quietly(_DUMMY_HASH, password)
        return False
    return _verify_quietly(password_hash, password)


def _verify_quietly(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
