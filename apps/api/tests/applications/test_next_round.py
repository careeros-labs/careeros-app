"""An application says when its next interview round starts and how many rounds it has."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def add_round(client: TestClient, application_id: str, starts: datetime, kind: str) -> None:
    response = client.post(
        f"/api/v1/applications/{application_id}/rounds",
        json={"round_type": kind, "starts_at": starts.isoformat(), "other_tz": "America/Chicago"},
    )
    assert response.status_code == 201, response.text


def listed(client: TestClient, application_id: str) -> dict[str, Any]:
    items = client.get("/api/v1/applications").json()["items"]
    found: dict[str, Any] = next(a for a in items if a["id"] == application_id)
    return found


async def test_f3_next_round_is_the_soonest_one_still_ahead_and_all_rounds_count(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    now = datetime.now(UTC).replace(microsecond=0)
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
        assert (app["next_round_at"], app["round_count"]) == (None, 0)
        add_round(client, app["id"], now - timedelta(days=2), "vendor_screen")  # already over
        add_round(client, app["id"], now + timedelta(days=5), "client_manager")
        add_round(client, app["id"], now + timedelta(days=1), "client_technical")
        one = client.get(f"/api/v1/applications/{app['id']}").json()
        row = listed(client, app["id"])
    for got in (one, row):
        assert datetime.fromisoformat(got["next_round_at"]) == now + timedelta(days=1)
        assert got["round_count"] == 3


async def test_f3_rounds_all_in_the_past_give_no_next_round(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
        add_round(client, app["id"], datetime.now(UTC) - timedelta(hours=3), "vendor_screen")
        row = listed(client, app["id"])
    assert (row["next_round_at"], row["round_count"]) == (None, 1)
