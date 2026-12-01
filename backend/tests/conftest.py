import os
from collections.abc import Iterator, Mapping
from pathlib import Path

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.database import get_db
from app.main import app
from tests.fakes.off import FakeOff
from tests.identities import ALICE, BOB, FakeIdentity

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


def resolve_test_database_url(environ: Mapping[str, str]) -> str:
    """Return TEST_DATABASE_URL, failing loudly if it is missing or unsafe.

    Tests that need the database must never be skipped silently: a skipped
    test in CI looks like a passing one.
    """
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail(
            "TEST_DATABASE_URL is not set. Point it at a database whose name ends in "
            "'_test', e.g. postgresql+psycopg://nutrilog:localdev@localhost:5432/nutrilog_test "
            "(see docs/development.md).",
            pytrace=False,
        )
    name = make_url(url).database or ""
    if not name.endswith("_test"):
        pytest.fail(
            f"Refusing to run: TEST_DATABASE_URL database {name!r} does not end in '_test'. "
            "The test run drops and recreates the schema.",
            pytrace=False,
        )
    return url


@pytest.fixture(scope="session")
def test_database_url() -> str:
    return resolve_test_database_url(os.environ)


@pytest.fixture(scope="session")
def db_engine(test_database_url: str) -> Iterator[Engine]:
    """Engine on a database migrated from an empty schema once per session."""
    engine = create_engine(test_database_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = test_database_url  # read by migrations/env.py
    try:
        command.upgrade(alembic_config(), "head")
    finally:
        if previous is None:
            del os.environ["DATABASE_URL"]
        else:
            os.environ["DATABASE_URL"] = previous
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    """Session whose work is rolled back after each test.

    The outer transaction is never committed. Because the session joins it with
    a savepoint, code under test may call commit() or rollback().
    """
    connection = db_engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def db_client(db_session: Session) -> Iterator[TestClient]:
    """Client for the real app with the DB dependency bound to the test session."""
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def user_a() -> FakeIdentity:
    return ALICE


@pytest.fixture
def user_b() -> FakeIdentity:
    return BOB


@pytest.fixture
def fake_off() -> FakeOff:
    return FakeOff()


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any httpx2 request that is not served by a mock transport fails the test."""

    def refuse(self: httpx2.HTTPTransport, request: httpx2.Request) -> httpx2.Response:
        raise AssertionError(
            f"Real network access attempted: {request.method} {request.url}"
        )

    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", refuse)
