from fastapi.testclient import TestClient

from careeros_api.main import app, create_app
from careeros_api.settings import Settings


def test_health_returns_ok() -> None:
    response = TestClient(app).get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0"}


def test_openapi_is_served_under_api_v1() -> None:
    response = TestClient(create_app(Settings(env="dev"))).get("/api/v1/openapi.json")
    assert response.status_code == 200
    assert "/api/v1/health" in response.json()["paths"]
