"""Placeholder test identities.

There is no authentication yet. Issue #9 (accounts and sessions) replaces these
with real users and sessions; until then they only let tests express "two
different users" without any external service.
"""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class FakeIdentity:
    id: uuid.UUID
    login_name: str


ALICE = FakeIdentity(uuid.UUID("00000000-0000-4000-8000-00000000000a"), "alice")
BOB = FakeIdentity(uuid.UUID("00000000-0000-4000-8000-00000000000b"), "bob")
