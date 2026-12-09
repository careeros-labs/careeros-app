from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from careeros_api.main import create_app


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    (tmp_path / "index.html").write_text("<p>web app</p>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    return TestClient(create_app(web_dir=tmp_path))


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


def test_unknown_api_and_auth_paths_and_missing_files_stay_404(client: TestClient) -> None:
    for path in ("/api/v1/nope", "/auth/nope", "/assets/missing.js"):
        assert client.get(path).status_code == 404, path


def test_no_web_app_without_a_web_dir() -> None:
    assert TestClient(create_app(web_dir=None)).get("/").status_code == 404
