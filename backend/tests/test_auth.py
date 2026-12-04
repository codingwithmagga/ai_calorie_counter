import hashlib
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import accounts, security
from app.models import LoginFailure, User, UserSession
from tests.conftest import Clock
from tests.identities import TestUser


def login(client: TestClient, name: str, password: str, **kwargs: object) -> object:
    return client.post(
        "/auth/login",
        json={"login_name": name, "password": password},
        **kwargs,  # type: ignore[arg-type]
    )


def me(client: TestClient, user: TestUser) -> int:
    return client.get("/auth/me", headers=user.headers).status_code


# --- login ------------------------------------------------------------------


def test_login_returns_a_working_token(db_client: TestClient, user_a: TestUser) -> None:
    response = login(db_client, "alice", user_a.password)
    assert response.status_code == 200  # type: ignore[attr-defined]
    body = response.json()  # type: ignore[attr-defined]
    assert body["user"] == {"id": str(user_a.id), "login_name": "alice"}
    assert response.headers["cache-control"] == "no-store"  # type: ignore[attr-defined]
    fresh = db_client.get(
        "/auth/me", headers={"Authorization": f"Bearer {body['token']}"}
    )
    assert fresh.status_code == 200
    assert fresh.json()["login_name"] == "alice"


def test_login_name_is_case_and_space_insensitive(
    db_client: TestClient, user_a: TestUser
) -> None:
    assert login(db_client, "  ALICE ", user_a.password).status_code == 200  # type: ignore[attr-defined]


def test_only_the_token_hash_is_stored(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    token = login(db_client, "alice", user_a.password).json()["token"]  # type: ignore[attr-defined]
    stored = db_session.scalars(select(UserSession.token_hash)).all()
    assert token not in stored
    assert hashlib.sha256(token.encode()).hexdigest() in stored
    hashes = db_session.scalars(select(User.password_hash)).all()
    assert all(h.startswith("$argon2id$") for h in hashes)
    assert user_a.password not in hashes


def test_wrong_password_and_unknown_user_look_the_same(
    db_client: TestClient, user_a: TestUser
) -> None:
    wrong = login(db_client, "alice", "this is not the password")
    unknown = login(db_client, "nobody", "this is not the password")
    assert wrong.status_code == unknown.status_code == 401  # type: ignore[attr-defined]
    assert wrong.json() == unknown.json()  # type: ignore[attr-defined]
    assert wrong.json()["error"]["code"] == "invalid_credentials"  # type: ignore[attr-defined]


def test_unknown_user_costs_a_password_check_too(
    db_client: TestClient, user_a: TestUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    real_hasher = security._hasher

    class CountingHasher:
        def verify(self, hash_: str, password: str) -> bool:
            calls.append(hash_)
            return real_hasher.verify(hash_, password)

        def hash(self, password: str) -> str:
            return real_hasher.hash(password)

    monkeypatch.setattr(security, "_hasher", CountingHasher())
    login(db_client, "alice", "this is not the password")
    login(db_client, "nobody", "this is not the password")
    assert len(calls) == 2


def test_validation_errors_do_not_echo_the_password(db_client: TestClient) -> None:
    secret = "my-secret-password-123"
    response = db_client.post("/auth/login", json={"password": secret})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert secret not in response.text


def test_unknown_routes_use_the_error_shape(db_client: TestClient) -> None:
    response = db_client.get("/nothing-here")
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Not found."}}


# --- rate limit -------------------------------------------------------------


def test_five_failures_block_the_account_even_for_the_right_password(
    db_client: TestClient, user_a: TestUser
) -> None:
    for _ in range(5):
        assert login(db_client, "alice", "wrong wrong wrong").status_code == 401  # type: ignore[attr-defined]
    blocked = login(db_client, "alice", user_a.password)
    assert blocked.status_code == 429  # type: ignore[attr-defined]
    assert blocked.json()["error"]["code"] == "rate_limited"  # type: ignore[attr-defined]
    assert int(blocked.headers["retry-after"]) > 0  # type: ignore[attr-defined]


def test_unknown_names_are_limited_the_same_way(db_client: TestClient) -> None:
    for _ in range(5):
        assert login(db_client, "ghost", "wrong wrong wrong").status_code == 401  # type: ignore[attr-defined]
    assert login(db_client, "ghost", "wrong wrong wrong").status_code == 429  # type: ignore[attr-defined]


def test_the_limit_is_per_account(
    db_client: TestClient, user_a: TestUser, user_b: TestUser
) -> None:
    for _ in range(5):
        login(db_client, "alice", "wrong wrong wrong")
    assert login(db_client, "bob", user_b.password).status_code == 200  # type: ignore[attr-defined]


def test_the_limit_ends_after_the_window(
    db_client: TestClient, clock: Clock, user_a: TestUser
) -> None:
    for _ in range(5):
        login(db_client, "alice", "wrong wrong wrong")
    assert login(db_client, "alice", user_a.password).status_code == 429  # type: ignore[attr-defined]
    clock.advance(minutes=16)
    assert login(db_client, "alice", user_a.password).status_code == 200  # type: ignore[attr-defined]


def test_twenty_failures_block_the_address_whatever_the_names(
    db_client: TestClient, user_a: TestUser
) -> None:
    for i in range(20):
        # A client-supplied forwarding header must not buy a fresh address.
        response = login(
            db_client,
            f"ghost{i}",
            "wrong wrong wrong",
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        )
        assert response.status_code == 401  # type: ignore[attr-defined]
    blocked = login(
        db_client, "alice", user_a.password, headers={"X-Forwarded-For": "10.9.9.9"}
    )
    assert blocked.status_code == 429  # type: ignore[attr-defined]


def test_success_clears_the_account_failures(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    for _ in range(4):
        login(db_client, "alice", "wrong wrong wrong")
    assert login(db_client, "alice", user_a.password).status_code == 200  # type: ignore[attr-defined]
    count = db_session.scalar(select(func.count()).select_from(LoginFailure))
    assert count == 0


# --- tokens -----------------------------------------------------------------


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "Bearer",
        "Bearer ",
        "Bearer not-a-real-token",
        "Basic dXNlcjpwYXNz",
        "bearer \x00\x01",
        "Bearer " + "x" * 5000,
    ],
)
def test_missing_or_malformed_tokens_are_rejected(
    db_client: TestClient, user_a: TestUser, header: str | None
) -> None:
    headers = {} if header is None else {"Authorization": header}
    try:
        response = db_client.get("/auth/me", headers=headers)
    except (UnicodeEncodeError, ValueError):  # the client refuses to send it at all
        return
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_an_expired_token_is_rejected(
    db_client: TestClient, clock: Clock, user_a: TestUser
) -> None:
    assert me(db_client, user_a) == 200
    clock.advance(days=91)
    assert me(db_client, user_a) == 401


def test_each_use_extends_the_session(
    db_client: TestClient, clock: Clock, user_a: TestUser
) -> None:
    for _ in range(4):  # 4 x 60 days is more than 90 days in total
        clock.advance(days=60)
        assert me(db_client, user_a) == 200


def test_a_session_ends_one_year_after_sign_in_however_often_used(
    db_client: TestClient, clock: Clock, user_a: TestUser
) -> None:
    for _ in range(6):
        clock.advance(days=60)
        assert me(db_client, user_a) == 200
    clock.advance(days=60)  # 420 days after sign-in
    assert me(db_client, user_a) == 401


def test_a_revoked_token_is_rejected(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    db_client.post("/auth/logout", headers=user_a.headers)
    assert me(db_client, user_a) == 401


def test_logout_only_ends_that_session(db_client: TestClient, user_a: TestUser) -> None:
    other = login(db_client, "alice", user_a.password).json()["token"]  # type: ignore[attr-defined]
    assert db_client.post("/auth/logout", headers=user_a.headers).status_code == 204
    assert me(db_client, user_a) == 401
    assert (
        db_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {other}"}
        ).status_code
        == 200
    )


def test_resetting_the_password_ends_all_sessions(
    db_client: TestClient, db_session: Session, user_a: TestUser, user_b: TestUser
) -> None:
    second = login(db_client, "alice", user_a.password).json()["token"]  # type: ignore[attr-defined]
    accounts.reset_password(db_session, "alice", "a brand new password")
    assert me(db_client, user_a) == 401
    assert (
        db_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {second}"}
        ).status_code
        == 401
    )
    assert me(db_client, user_b) == 200
    assert login(db_client, "alice", user_a.password).status_code == 401  # type: ignore[attr-defined]
    assert login(db_client, "alice", "a brand new password").status_code == 200  # type: ignore[attr-defined]


# --- account deletion -------------------------------------------------------


def delete_account(
    client: TestClient, user: TestUser, password: str, **extra: object
) -> object:
    return client.request(
        "DELETE", "/account", headers=user.headers, json={"password": password, **extra}
    )


def test_deleting_an_account_removes_user_and_sessions_only_for_that_user(
    db_client: TestClient, db_session: Session, user_a: TestUser, user_b: TestUser
) -> None:
    response = delete_account(db_client, user_a, user_a.password)
    assert response.status_code == 204  # type: ignore[attr-defined]
    assert me(db_client, user_a) == 401
    assert me(db_client, user_b) == 200
    assert db_session.get(User, user_a.id) is None
    sessions_of_a = db_session.scalar(
        select(func.count())
        .select_from(UserSession)
        .where(UserSession.user_id == user_a.id)
    )
    assert sessions_of_a == 0
    assert db_session.get(User, user_b.id) is not None


def test_deleting_needs_the_right_password(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    response = delete_account(db_client, user_a, "this is not the password")
    assert response.status_code == 401  # type: ignore[attr-defined]
    assert response.json()["error"]["code"] == "invalid_credentials"  # type: ignore[attr-defined]
    assert db_session.get(User, user_a.id) is not None


def test_deleting_needs_a_session(db_client: TestClient, user_a: TestUser) -> None:
    response = db_client.request(
        "DELETE", "/account", json={"password": user_a.password}
    )
    assert response.status_code == 401


def test_password_guessing_through_delete_is_limited(
    db_client: TestClient, user_a: TestUser
) -> None:
    for _ in range(5):
        delete_account(db_client, user_a, "wrong wrong wrong")
    assert delete_account(db_client, user_a, user_a.password).status_code == 429  # type: ignore[attr-defined]


def test_a_client_supplied_user_id_has_no_effect(
    db_client: TestClient, db_session: Session, user_a: TestUser, user_b: TestUser
) -> None:
    other = {"X-User-Id": str(user_b.id)}
    me_response = db_client.get(
        f"/auth/me?user_id={user_b.id}", headers={**user_a.headers, **other}
    )
    assert me_response.json()["login_name"] == "alice"
    delete_account(db_client, user_a, user_a.password, user_id=str(user_b.id))
    assert db_session.get(User, user_b.id) is not None
    assert db_session.get(User, user_a.id) is None


# --- logs -------------------------------------------------------------------


def test_passwords_and_tokens_never_reach_the_logs(
    db_client: TestClient, user_a: TestUser, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    login(db_client, "alice", "wrong wrong wrong")
    token = login(db_client, "alice", user_a.password).json()["token"]  # type: ignore[attr-defined]
    db_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    db_client.post("/auth/logout", headers={"Authorization": f"Bearer {token}"})
    delete_account(db_client, user_a, user_a.password)
    for secret in (user_a.password, "wrong wrong wrong", token, user_a.token):
        assert secret not in caplog.text
