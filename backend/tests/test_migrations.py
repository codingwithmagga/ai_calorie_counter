import os
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Column, Engine, Integer, MetaData, Table, inspect, text

from app.database import Base
from tests.conftest import alembic_config


def test_upgrade_from_empty_reaches_head(db_engine: Engine) -> None:
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    with db_engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    # There are no revisions yet, so both are None; this keeps holding later.
    assert current == head
    with db_engine.connect() as conn:
        assert "alembic_version" in inspect(conn).get_table_names()


def test_models_match_migrations(
    db_engine: Engine, test_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`alembic check`: fails if the models need a migration that is missing."""
    monkeypatch.setitem(os.environ, "DATABASE_URL", test_database_url)
    command.check(alembic_config())


def drift(engine: Engine, metadata: MetaData) -> list[Any]:
    with engine.connect() as conn:
        return list(compare_metadata(MigrationContext.configure(conn), metadata))


def test_drift_check_is_clean_for_the_real_models(db_engine: Engine) -> None:
    assert drift(db_engine, Base.metadata) == []


def test_drift_check_catches_a_model_without_migration(db_engine: Engine) -> None:
    throwaway = MetaData()
    for table in Base.metadata.tables.values():
        table.to_metadata(throwaway)
    Table("throwaway_unmigrated", throwaway, Column("id", Integer, primary_key=True))
    changes = drift(db_engine, throwaway)
    assert [c[0] for c in changes] == ["add_table"]


def test_drift_check_catches_a_table_missing_from_the_models(db_engine: Engine) -> None:
    with db_engine.begin() as conn:
        conn.execute(text("CREATE TABLE only_in_db (id integer PRIMARY KEY)"))
    try:
        changes = drift(db_engine, Base.metadata)
        assert [c[0] for c in changes] == ["remove_table"]
    finally:
        with db_engine.begin() as conn:
            conn.execute(text("DROP TABLE only_in_db"))
