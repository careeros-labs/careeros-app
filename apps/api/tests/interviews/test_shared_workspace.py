"""In a workspace two people share, each person sees and changes only their own interview rounds:
a round is sealed with its owner's key, which only the owner may read. Every workspace is personal
today, so the teammate's application and round are made by the database admin. Fictional data."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.interviews.test_rounds import ROUND, add, applications
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


@contextmanager
def meeras_round_in_ravis_workspace(
    admin_db: str, world: World, job_id: str
) -> Iterator[tuple[str, str]]:
    """(application id, round id) owned by Meera inside Ravi's workspace; removed afterwards."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        app = conn.execute(
            "INSERT INTO applications (workspace_id, user_id, job_id) VALUES (%s, %s, %s)"
            " RETURNING id",
            (world.ravi.workspace_id, world.meera.user_id, job_id),
        ).fetchone()
        assert app is not None
        made = conn.execute(
            "INSERT INTO interview_rounds (workspace_id, user_id, application_id, round_type,"
            " starts_at, other_tz, private_enc) VALUES (%s, %s, %s, 'other',"
            " now() + interval '400 days', 'UTC', '') RETURNING id",
            (world.ravi.workspace_id, world.meera.user_id, app[0]),
        ).fetchone()
        assert made is not None
        try:
            yield str(app[0]), str(made[0])
        finally:
            conn.execute("DELETE FROM applications WHERE id = %s", (app[0],))


async def test_h7_a_teammates_rounds_are_never_listed_or_opened(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker, spare = await seed(ingest_pool), await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        mine = add(ravi, applications(ravi, marker)[0]["id"])
        job = ravi.get("/api/v1/jobs/search", params={"q": spare}).json()["items"][0]
    with (
        meeras_round_in_ravis_workspace(admin_db, world, job["id"]) as (app_id, hers),
        signed_in_client("ravi@example.com") as ravi,
    ):
        upcoming = ravi.get("/api/v1/interviews", params={"limit": 100})
        past = ravi.get("/api/v1/interviews", params={"upcoming": "false", "limit": 100})
        opened = ravi.get(f"/api/v1/rounds/{hers}")
        changed = ravi.patch(
            f"/api/v1/rounds/{hers}", json={"outcome": "passed"}, headers={"If-Match": "1"}
        )
        removed = ravi.delete(f"/api/v1/rounds/{hers}", headers={"If-Match": "1"})
        listed = ravi.get(f"/api/v1/applications/{app_id}/rounds")
        added = ravi.post(f"/api/v1/applications/{app_id}/rounds", json=ROUND)
        prep = ravi.get(f"/api/v1/rounds/{hers}/prep", params={"minutes": 30})
    assert (upcoming.status_code, past.status_code) == (200, 200), upcoming.text
    ids = [r["id"] for r in upcoming.json()["items"]]
    assert mine["id"] in ids
    assert hers not in ids
    assert hers not in [r["id"] for r in past.json()["items"]]
    # Not found, never "forbidden": Ravi learns nothing about Meera's rounds.
    codes: list[Any] = [r.status_code for r in (opened, changed, removed, listed, added, prep)]
    assert codes == [404, 404, 404, 404, 404, 404]
