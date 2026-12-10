import importlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from careeros_api import main
from careeros_api.settings import Settings, get_settings

# A full URL: the test client would read "//api/..." alone as a host name, not a path.
DOUBLE_SLASH = ("http://testserver//api/v1/nope", "http://testserver//auth/nope")


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    (tmp_path / "index.html").write_text("<p>web app</p>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    app = FastAPI()
    app.include_router(main.router)
    main.mount_web(app, tmp_path)
    return TestClient(app)


def test_health_still_answers_next_to_the_web_app(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_root_and_unknown_page_get_index_html(client: TestClient) -> None:
    for path in ("/", "/jobs/123"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.text == "<p>web app</p>"


def test_built_files_are_served(client: TestClient) -> None:
    assert client.get("/assets/app.js").text == "console.log(1)"


def test_install_files_are_served_with_their_types(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "manifest.webmanifest").write_text('{"name": "CareerOS"}')
    (tmp_path / "sw.js").write_text("self.addEventListener('fetch', () => {});")
    assert client.get("/manifest.webmanifest").headers["content-type"] == (
        "application/manifest+json"
    )
    assert client.get("/sw.js").headers["content-type"].startswith("text/javascript")


def test_unknown_api_and_auth_paths_and_missing_files_stay_404(client: TestClient) -> None:
    for path in ("/api/v1/nope", "/auth/nope", "/assets/missing.js", *DOUBLE_SLASH):
        response = client.get(path)
        assert response.status_code == 404, path
        assert response.headers["content-type"] == "application/json", path


def test_no_web_app_without_a_web_dir() -> None:
    assert TestClient(main.app).get("/").status_code == 404


@pytest.fixture
def production_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    monkeypatch.setenv("CAREEROS_ENV", "production")
    get_settings.cache_clear()
    yield importlib.reload(main).app
    monkeypatch.undo()
    get_settings.cache_clear()
    importlib.reload(main)


def test_api_docs_are_off_outside_dev(production_app: FastAPI) -> None:
    client = TestClient(production_app)
    for path in ("/docs", "/redoc", "/api/v1/openapi.json"):
        assert client.get(path).status_code == 404, path
    assert client.get("/api/v1/health").status_code == 200
    assert "/api/v1/health" in production_app.openapi()["paths"]  # make gen still works


def test_api_docs_are_on_in_dev() -> None:
    client = TestClient(main.create_app(Settings(env="dev")))
    for path in ("/docs", "/redoc", "/api/v1/openapi.json"):
        assert client.get(path).status_code == 200, path
