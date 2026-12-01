import pytest
from _pytest.outcomes import Failed

from app.database import get_engine
from tests.conftest import resolve_test_database_url

GOOD = "postgresql+psycopg://u:p@localhost:5432/nutrilog_test"


def test_missing_test_database_url_fails_with_clear_message() -> None:
    with pytest.raises(Failed, match="TEST_DATABASE_URL is not set"):
        resolve_test_database_url({})


@pytest.mark.parametrize("name", ["nutrilog", "nutrilog_test2", "test", ""])
def test_database_name_must_end_in_test(name: str) -> None:
    url = f"postgresql+psycopg://u:p@localhost:5432/{name}"
    with pytest.raises(Failed, match="does not end in '_test'"):
        resolve_test_database_url({"TEST_DATABASE_URL": url})


def test_test_database_name_is_accepted() -> None:
    assert resolve_test_database_url({"TEST_DATABASE_URL": GOOD}) == GOOD


def test_engine_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_engine.cache_clear()
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        get_engine()


def test_engine_is_created_lazily_and_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", GOOD)
    get_engine.cache_clear()
    try:
        # create_engine does not connect, so no database is needed here.
        assert get_engine() is get_engine()
    finally:
        get_engine.cache_clear()
