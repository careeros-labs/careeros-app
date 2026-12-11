"""CO-UX-02: which welcome steps a person has done, so they can stop and come back.
All fictional."""

from collections.abc import Iterator
from uuid import UUID, uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client

ONBOARDING = "/api/v1/onboarding"


@pytest.fixture
def newcomer(world: World) -> Iterator[TestClient]:
    with signed_in_client(f"steps-{uuid7().hex[-10:]}@example.com") as client:
        yield client


def test_co_ux_02_a_new_person_has_done_no_steps(newcomer: TestClient) -> None:
    answer = newcomer.get(ONBOARDING)
    assert answer.status_code == 200
    assert answer.json() == {"steps_done": []}


def test_co_ux_02_done_steps_are_kept_once_in_the_welcome_order(newcomer: TestClient) -> None:
    first = newcomer.patch(ONBOARDING, json={"done": ["work_status"]})
    assert first.status_code == 200
    assert first.json() == {"steps_done": ["work_status"]}
    # Sent out of order and again: kept once, in the order of the welcome steps.
    again = newcomer.patch(ONBOARDING, json={"done": ["titles", "path", "work_status"]})
    assert again.json() == {"steps_done": ["path", "work_status", "titles"]}
    assert newcomer.get(ONBOARDING).json() == {"steps_done": ["path", "work_status", "titles"]}


@pytest.mark.parametrize("body", [{"done": []}, {"done": ["resume_upload"]}, {}, {"done": "path"}])
def test_co_ux_02_unknown_or_empty_steps_are_refused(newcomer: TestClient, body: object) -> None:
    answer = newcomer.patch(ONBOARDING, json=body)
    assert answer.status_code == 422
    assert answer.json()["error"]["code"] == "validation_failed"
    assert newcomer.get(ONBOARDING).json() == {"steps_done": []}


def test_co_ux_02_steps_are_each_persons_own(world: World) -> None:
    with signed_in_client(f"steps-a-{uuid7().hex[-8:]}@example.com") as ann:
        ann.patch(ONBOARDING, json={"done": ["path", "work_status"]})
        with signed_in_client(f"steps-b-{uuid7().hex[-8:]}@example.com") as ben:
            assert ben.get(ONBOARDING).json() == {"steps_done": []}
        assert ann.get(ONBOARDING).json() == {"steps_done": ["path", "work_status"]}


@pytest.mark.anyio
async def test_co_ux_02_saving_steps_keeps_the_other_settings(
    newcomer: TestClient, app_pool: AsyncConnectionPool
) -> None:
    me = newcomer.get("/api/v1/me").json()
    user_id, workspace_id = UUID(me["id"]), UUID(me["workspace_id"])
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=workspace_id) as conn:
        await conn.execute(
            "UPDATE users SET settings = settings || '{\"mail_auto_move\": true}' WHERE id = %s",
            (user_id,),
        )
    newcomer.patch(ONBOARDING, json={"done": ["path"]})
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=workspace_id) as conn:
        cur = await conn.execute("SELECT settings FROM users WHERE id = %s", (user_id,))
        row = await cur.fetchone()
    assert row is not None
    assert row[0]["mail_auto_move"] is True
    assert row[0]["onboarding"] == {"done": ["path"]}


def test_co_ux_02_needs_a_sign_in(world: World) -> None:
    with signed_in_client(f"steps-c-{uuid7().hex[-8:]}@example.com") as client:
        client.cookies.clear()
        assert client.get(ONBOARDING).status_code == 401
