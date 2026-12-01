import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


def client(**overrides: object) -> TestClient:
    settings = Settings(app_env="development", database_url=None, **overrides)  # type: ignore[arg-type]
    return TestClient(create_app(settings))


def test_app_info_defaults_are_safe() -> None:
    response = client().get("/app-info")
    assert response.status_code == 200
    assert response.json() == {"min_app_version": "0.0.0", "apk_url": None}


def test_app_info_reports_configured_values() -> None:
    response = client(
        min_app_version="1.4.0", apk_url="https://example.invalid/n.apk"
    ).get("/app-info")
    assert response.json() == {
        "min_app_version": "1.4.0",
        "apk_url": "https://example.invalid/n.apk",
    }


def test_app_info_needs_no_authentication_or_database() -> None:
    # No DATABASE_URL and no credentials: the endpoint is public by design.
    assert client().get("/app-info").status_code == 200


def test_health_still_works() -> None:
    assert client().get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_docs_are_on_in_development(path: str) -> None:
    assert client().get(path).status_code == 200


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_docs_are_off_in_production(path: str) -> None:
    settings = Settings(
        app_env="production",
        database_url="postgresql+psycopg://u:pw@db/n",
    )
    assert TestClient(create_app(settings)).get(path).status_code == 404
