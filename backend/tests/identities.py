"""Real test users with sessions, replacing the placeholder identities.

Two users let a test express "another user must not see this".
"""

import uuid
from dataclasses import dataclass

PASSWORD_A = "correct horse battery"
PASSWORD_B = "another long passphrase"


@dataclass(frozen=True)
class TestUser:
    __test__ = False  # not a test class for pytest

    id: uuid.UUID
    login_name: str
    password: str
    token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}
