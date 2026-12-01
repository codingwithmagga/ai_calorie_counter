from collections.abc import Iterator
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.database import get_db

# The app has no tables yet, so the tests use a table in a scratch schema. It is
# created outside the migrated public schema (and so outside the drift check)
# and removed after the module.


@pytest.fixture(scope="module")
def probe_table(db_engine: Engine) -> Iterator[None]:
    with db_engine.begin() as conn:
        # An aborted earlier run may have left it behind.
        conn.execute(text("DROP SCHEMA IF EXISTS scratch CASCADE"))
        conn.execute(text("CREATE SCHEMA scratch"))
        conn.execute(
            text("CREATE TABLE scratch.probe (id serial PRIMARY KEY, label text)")
        )
    yield
    with db_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA scratch CASCADE"))


def count_rows(session: Session) -> int:
    return int(session.execute(text("SELECT count(*) FROM scratch.probe")).scalar_one())


@pytest.mark.parametrize("run", ["first", "second"])
@pytest.mark.usefixtures("probe_table")
def test_committed_rows_do_not_leak_between_tests(
    db_session: Session, run: str
) -> None:
    # Both runs start empty even though each commits a row: whichever runs
    # second would see the first one's row if isolation were broken.
    assert count_rows(db_session) == 0
    db_session.execute(
        text("INSERT INTO scratch.probe (label) VALUES (:l)"), {"l": run}
    )
    db_session.commit()
    assert count_rows(db_session) == 1


@pytest.mark.usefixtures("probe_table")
def test_rollback_inside_a_test_keeps_the_outer_transaction(
    db_session: Session,
) -> None:
    db_session.execute(text("INSERT INTO scratch.probe (label) VALUES ('kept')"))
    db_session.commit()
    db_session.execute(text("INSERT INTO scratch.probe (label) VALUES ('undone')"))
    db_session.rollback()
    assert count_rows(db_session) == 1


@pytest.mark.usefixtures("probe_table")
def test_dependency_override_uses_the_test_session(db_session: Session) -> None:
    local = FastAPI()

    @local.post("/probe")
    def add(db: Annotated[Session, Depends(get_db)]) -> dict[str, int]:
        db.execute(text("INSERT INTO scratch.probe (label) VALUES ('via http')"))
        db.commit()
        return {"count": count_rows(db)}

    local.dependency_overrides[get_db] = lambda: db_session
    response = TestClient(local).post("/probe")
    assert response.json() == {"count": 1}
    assert count_rows(db_session) == 1  # visible to the test, rolled back afterwards


def test_real_app_override_fixture(db_client: TestClient) -> None:
    assert db_client.get("/health").status_code == 200
