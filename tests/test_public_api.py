import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from clvforge.api.main import create_app
from clvforge.core.config import Settings, settings
from clvforge.db.session import get_db


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "public_demo_enabled", True)
    return TestClient(create_app(), raise_server_exceptions=False)


def test_default_app_has_no_analytics(monkeypatch):
    monkeypatch.setattr(settings, "public_demo_enabled", False)
    app = create_app()
    assert not any(route.path.startswith("/api/v1") for route in app.routes)


@pytest.mark.parametrize("path", ["/api/v1/pipeline/run", "/api/v1/pipeline/run?api_key=test"])
def test_remote_pipeline_is_absent(client, path):
    assert client.post(path, json={"file_path": "C:/private/input.csv"}).status_code == 404


def test_public_frontend_and_read_only_routes(client):
    root = client.get("/")
    assert root.status_code == 200
    assert "CLVForge" in root.text
    assert client.get("/static/js/api.js").status_code == 200
    routes = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/analytics/portfolio-kpis" in routes
    assert all(set(operations) == {"get"} for operations in routes.values())


def test_server_and_validation_errors_are_sanitized(client):
    async def failed_database():
        raise RuntimeError("C:/private/database.txt")

    client.app.dependency_overrides[get_db] = failed_database
    response = client.get("/api/v1/analytics/portfolio-kpis")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    client.app.dependency_overrides.clear()

    response = client.get("/api/v1/analytics/clv-distribution", params={"bins": "C:/private/data"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid request parameters"}


def test_demo_requires_dedicated_database_and_reader():
    with pytest.raises(ValidationError, match="dedicated synthetic database"):
        Settings(_env_file=None, public_demo_enabled=True, postgres_db="private")
