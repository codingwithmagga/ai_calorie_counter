from collections.abc import Callable, Iterator

import pytest
from sqlalchemy.orm import Session

from app import accounts, cli
from app.models import User
from tests.identities import TestUser


def scripted(*answers: str) -> Callable[[str], str]:
    queue: Iterator[str] = iter(answers)
    return lambda _prompt: next(queue)


def run(
    db: Session,
    *argv: str,
    passwords: tuple[str, ...] = (),
    answers: tuple[str, ...] = (),
) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = cli.run(
        argv, db, prompt=scripted(*passwords), ask=scripted(*answers), out=lines.append
    )
    return code, lines


def test_create_user(db_session: Session) -> None:
    code, lines = run(
        db_session,
        "create-user",
        "Anna",
        passwords=("a long password!", "a long password!"),
    )
    assert code == 0
    assert accounts.get_user_by_name(db_session, "anna") is not None
    assert "anna" in lines[0]


def test_create_user_refuses_a_short_password_and_a_mismatch(
    db_session: Session,
) -> None:
    code, lines = run(db_session, "create-user", "anna", passwords=("short", "short"))
    assert code == 1
    assert "at least 12" in lines[0]
    code, _ = run(
        db_session,
        "create-user",
        "anna",
        passwords=("a long password!", "different one!!"),
    )
    assert code == 1
    assert accounts.get_user_by_name(db_session, "anna") is None


def test_create_user_refuses_a_duplicate_ignoring_case(
    db_session: Session, user_a: TestUser
) -> None:
    code, lines = run(
        db_session,
        "create-user",
        "ALICE",
        passwords=("a long password!", "a long password!"),
    )
    assert code == 1
    assert "already exists" in lines[0]


def test_the_cli_never_prints_a_password(db_session: Session) -> None:
    password = "very-secret-password-1"
    _, lines = run(db_session, "create-user", "anna", passwords=(password, password))
    assert password not in " ".join(lines)


def test_passwords_cannot_be_passed_as_arguments(db_session: Session) -> None:
    with pytest.raises(SystemExit):
        cli.run(["create-user", "anna", "--password", "x"], db_session)


def test_reset_password_changes_it_and_signs_out(
    db_session: Session, user_a: TestUser
) -> None:
    new = "the new long password"
    code, _ = run(db_session, "reset-password", "alice", passwords=(new, new))
    assert code == 0
    assert accounts.find_valid_session(db_session, user_a.token) is None
    assert (
        accounts.authenticate(db_session, "alice", new, "127.0.0.1").login_name
        == "alice"
    )


def test_reset_password_for_an_unknown_user(db_session: Session) -> None:
    code, lines = run(
        db_session, "reset-password", "nobody", passwords=("x" * 12, "x" * 12)
    )
    assert code == 1
    assert "No user" in lines[0]


def test_delete_user_needs_the_name_typed(
    db_session: Session, user_a: TestUser
) -> None:
    code, _ = run(db_session, "delete-user", "alice", answers=("yes",))
    assert code == 1
    assert db_session.get(User, user_a.id) is not None
    code, lines = run(db_session, "delete-user", "alice", answers=("alice",))
    assert code == 0
    assert db_session.get(User, user_a.id) is None
    assert "backups" in lines[0]
