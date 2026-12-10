"""Early hiring signals (R-070, R-071): the contract comes first, so the web app can be built on it.
Every route needs a sign-in, and answers 501 not_built until the tables and the reader land."""

from uuid import uuid7

import pytest
from fastapi.testclient import TestClient

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

URL = "/api/v1/signals"
MINE = {"company": "Example Bank", "summary": "Won a 3-year cloud contract", "happened_on": None}
CALLS = [
    ("GET", URL, None),
    ("POST", URL, MINE),
    ("DELETE", f"{URL}/{uuid7()}", None),
]


@pytest.mark.parametrize(("method", "url", "body"), CALLS)
def test_r_070_signals_need_sign_in(
    world: World, method: str, url: str, body: dict[str, object] | None
) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.request(method, url, json=body)
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "url", "body"), CALLS)
def test_r_070_signals_answer_not_built_until_they_are(
    world: World, method: str, url: str, body: dict[str, object] | None
) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.request(method, url, json=body)
    assert response.status_code == 501, response.text
    assert response.json()["error"]["code"] == "not_built"


def test_r_071_signals_are_their_own_list_never_mixed_with_jobs(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    spec = create_app(settings, MemoryMailer()).openapi()
    out = spec["components"]["schemas"]["HiringSignalOut"]["properties"]
    assert out["kind"]["enum"] == ["award", "mine"]
    assert "job_id" not in out
    assert spec["paths"][URL]["get"]["operationId"] == "listSignals"


def test_r_070_a_signal_of_your_own_is_checked(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        no_company = client.post(URL, json={**MINE, "company": " "})
        bad_link = client.post(URL, json={**MINE, "source_url": "ftp://example.com/x"})
        extra = client.post(URL, json={**MINE, "job_id": str(uuid7())})
    assert [r.status_code for r in (no_company, bad_link, extra)] == [422, 422, 422]
