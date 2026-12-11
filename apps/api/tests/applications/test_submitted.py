"""After Apply: "Did you submit it?" Yes records the application as applied, with the date and the
resume version that was sent. Nothing is recorded without that click. The model is a fake."""

from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import KEY, setup
from tests.tailor.test_versions import Pools, approved, client_name, job

pytestmark = pytest.mark.anyio

SUBMITTED = "/api/v1/applications/submitted"


@pytest.fixture
def pools(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool
) -> Pools:
    return ingest_pool, app_pool, queue_pool


def email() -> str:
    return f"sent-{uuid7().hex[-10:]}@example.com"


def stage_events(client: TestClient, application_id: str) -> list[str]:
    timeline = client.get(f"/api/v1/applications/{application_id}/timeline").json()["items"]
    return [e["to_stage"] for e in timeline if e["type"] == "stage_changed"]


async def test_yes_without_an_application_records_it_as_applied_today(
    pools: Pools, world: World
) -> None:
    with signed_in_client(email(), **KEY) as client:
        s = await setup(client, pools[0])
        answer = client.post(SUBMITTED, json={"job_id": s.job_id})
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["application"]["stage"] == "applied"
        assert body["application"]["applied_at"] is not None
        assert body["resume_document_id"] is None  # no approved version for this job yet
        listed = client.get("/api/v1/applications").json()["items"]
    assert [a["id"] for a in listed] == [body["application"]["id"]]


async def test_yes_moves_a_saved_job_to_applied_once(pools: Pools, world: World) -> None:
    with signed_in_client(email(), **KEY) as client:
        s = await setup(client, pools[0])
        saved = client.post("/api/v1/applications", json={"job_id": s.job_id}).json()
        first = client.post(SUBMITTED, json={"job_id": s.job_id}).json()
        again = client.post(SUBMITTED, json={"job_id": s.job_id}).json()
        moves = stage_events(client, saved["id"])
    assert first["application"]["id"] == saved["id"]
    assert again["application"]["stage"] == "applied"
    assert moves.count("applied") == 1


async def test_yes_never_moves_a_later_stage_back(pools: Pools, world: World) -> None:
    with signed_in_client(email(), **KEY) as client:
        s = await setup(client, pools[0])
        app = client.post("/api/v1/applications", json={"job_id": s.job_id}).json()
        client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "interview"},
            headers={"If-Match": f'"{app["version"]}"'},
        )
        answer = client.post(SUBMITTED, json={"job_id": s.job_id}).json()
    assert answer["application"]["stage"] == "interview"


async def test_yes_marks_the_approved_version_for_this_job_as_sent(
    pools: Pools, world: World
) -> None:
    with signed_in_client(email(), **KEY) as client:
        s = await job(client, pools, client_name())
        document = await approved(client, pools, s)
        answer = client.post(SUBMITTED, json={"job_id": s.job_id}).json()
        after = client.get(f"/api/v1/documents/{document['id']}").json()
    assert answer["resume_document_id"] == document["id"]
    assert after["status"] == "sent"
    assert after["sent_at"] is not None


async def test_a_version_that_is_not_for_this_job_or_not_mine_is_refused(
    pools: Pools, world: World
) -> None:
    with signed_in_client(email(), **KEY) as client:
        s = await job(client, pools, client_name())
        mine = await approved(client, pools, s)
        other = await setup(client, pools[0])
        wrong_job = client.post(
            SUBMITTED, json={"job_id": other.job_id, "resume_document_id": mine["id"]}
        )
        assert wrong_job.status_code == 404
        # Nothing is recorded when the answer is refused.
        assert client.get("/api/v1/applications").json()["items"] == []
    with signed_in_client(email(), **KEY) as stranger:
        theirs = stranger.post(
            SUBMITTED, json={"job_id": s.job_id, "resume_document_id": mine["id"]}
        )
        assert theirs.status_code == 404


def test_an_unknown_job_is_404_and_a_sign_in_is_needed(world: World) -> None:
    with signed_in_client(email(), **KEY) as client:
        assert client.post(SUBMITTED, json={"job_id": str(uuid7())}).status_code == 404
        client.cookies.clear()
        assert client.post(SUBMITTED, json={"job_id": str(uuid7())}).status_code == 401
