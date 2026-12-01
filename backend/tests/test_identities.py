import dataclasses

import pytest

from tests.identities import FakeIdentity


def test_identities_are_distinct(user_a: FakeIdentity, user_b: FakeIdentity) -> None:
    assert user_a.id != user_b.id
    assert user_a.login_name != user_b.login_name


def test_identities_are_immutable(user_a: FakeIdentity) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        user_a.login_name = "mallory"  # type: ignore[misc]
