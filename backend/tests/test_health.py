import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


def test_health() -> None:
    response = TestClient(
        create_app(Settings(app_env="development", database_url=None))
    ).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_openapi_snapshot_is_current() -> None:
    snapshot = Path(__file__).resolve().parents[1] / "openapi.json"
    assert (
        json.loads(snapshot.read_text())
        == create_app(Settings(app_env="development", database_url=None)).openapi()
    )
