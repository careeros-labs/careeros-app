"""Watchlists: companies and skills a person watches; matching jobs say so and can be the only
ones shown. Fictional data only.

Ported from careeros jobs/watchlists.py: a company matches the job's company, a technology matches
as a whole word in the title or posting; vendors and recruiters come later.
"""

from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.today.test_today import job_ids, post_jobs

WATCHES = "/api/v1/watches"
SEARCH = "/api/v1/jobs/search"


def new_email() -> str:
    return f"watch-{uuid7().hex[-10:]}@example.com"


def test_add_list_and_remove_watches(world: World) -> None:
    with signed_in_client(new_email()) as client:
        first = client.post(WATCHES, json={"kind": "company", "value": "  Example   Bank "})
        assert first.status_code == 201, first.text
        assert (first.json()["kind"], first.json()["value"]) == ("company", "Example Bank")
        again = client.post(WATCHES, json={"kind": "company", "value": "example bank"})
        assert again.status_code == 200
        assert again.json()["id"] == first.json()["id"]
        skill = client.post(WATCHES, json={"kind": "skill", "value": "Kafka"})
        assert skill.status_code == 201
        items = client.get(WATCHES).json()["items"]
        assert [(w["kind"], w["value"]) for w in items] == [
            ("company", "Example Bank"),
            ("skill", "Kafka"),
        ]
        gone = client.delete(f"{WATCHES}/{first.json()['id']}")
        assert gone.status_code == 204
        assert [w["value"] for w in client.get(WATCHES).json()["items"]] == ["Kafka"]
        assert client.delete(f"{WATCHES}/{first.json()['id']}").status_code == 404


def test_watch_input_is_checked(world: World) -> None:
    with signed_in_client(new_email()) as client:
        for body in (
            {"kind": "vendor", "value": "Apex"},
            {"kind": "company", "value": "   "},
            {"kind": "skill", "value": "x" * 101},
        ):
            response = client.post(WATCHES, json=body)
            assert response.status_code == 422, body
            assert response.json()["error"]["code"] == "validation_failed"
        for n in range(50):
            assert client.post(WATCHES, json={"kind": "skill", "value": f"s{n}"}).status_code == 201
        full = client.post(WATCHES, json={"kind": "skill", "value": "one more"})
    assert full.status_code == 422
    assert full.json()["error"]["code"] == "validation_failed"


def test_one_person_never_sees_or_removes_another_persons_watches(world: World) -> None:
    with signed_in_client(new_email()) as ravi:
        watch = ravi.post(WATCHES, json={"kind": "skill", "value": "Airflow"}).json()
    with signed_in_client(new_email()) as meera:
        assert meera.get(WATCHES).json()["items"] == []
        assert meera.delete(f"{WATCHES}/{watch['id']}").status_code == 404


@pytest.mark.anyio
async def test_h7_watches_are_isolated_by_row_level_security(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    ravi, meera = world.ravi, world.meera
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as conn:
        await conn.execute(
            "INSERT INTO watches (workspace_id, user_id, kind, value) VALUES (%s, %s, 'skill',"
            " 'rls-check') ON CONFLICT DO NOTHING",
            (ravi.workspace_id, ravi.user_id),
        )
    async with scoped_tx(app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id) as conn:
        cur = await conn.execute("SELECT count(*) FROM watches WHERE user_id = %s", (ravi.user_id,))
        assert await cur.fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute(
                "INSERT INTO watches (workspace_id, user_id, kind, value) VALUES (%s, %s,"
                " 'skill', 'x')",
                (ravi.workspace_id, ravi.user_id),
            )


@pytest.mark.anyio
async def test_matching_jobs_say_watching_and_only_watched_shows_just_them(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    watched, other = f"wa{uuid7().hex[-10:]}", f"wb{uuid7().hex[-10:]}"
    skill = f"kafka{uuid7().hex[-6:]}"
    await post_jobs(ingest_pool, watched, {"one": ({}, 2)})
    await post_jobs(ingest_pool, other, {"plain": ({}, 2), "streams": ({"text": skill}, 2)})
    q = f"{watched} OR {other}"
    with signed_in_client(new_email()) as client:
        ids = job_ids(client, other) | job_ids(client, watched)
        before = client.get(SEARCH, params={"q": q}).json()["items"]
        assert all(job["watching"] == [] for job in before)
        client.post(WATCHES, json={"kind": "company", "value": f"zebra park {watched}"})
        client.post(WATCHES, json={"kind": "skill", "value": skill.upper()})
        found = {
            j["id"]: j["watching"] for j in client.get(SEARCH, params={"q": q}).json()["items"]
        }
        only = client.get(SEARCH, params={"q": q, "watched": True}).json()
        detail = client.get(f"/api/v1/jobs/{ids['streams']}").json()
    assert found == {
        ids["one"]: [f"zebra park {watched}"],
        ids["plain"]: [],
        ids["streams"]: [skill.upper()],
    }
    assert {job["id"] for job in only["items"]} == {ids["one"], ids["streams"]}
    assert only["approx_total"] == 2
    assert detail["watching"] == [skill.upper()]


@pytest.mark.anyio
async def test_only_watched_with_no_watches_shows_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"wc{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 2)})
    with signed_in_client(new_email()) as client:
        body = client.get(SEARCH, params={"q": marker, "watched": True}).json()
    assert (body["items"], body["approx_total"]) == ([], 0)


def test_watches_need_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        for response in (
            client.get(WATCHES),
            client.post(WATCHES, json={"kind": "skill", "value": "x"}),
            client.delete(f"{WATCHES}/{uuid7()}"),
        ):
            assert response.status_code == 401
            assert response.json()["error"]["code"] == "unauthenticated"
