"""CO-PROF-09: after 14 days with no card share and no "still looking" answer, auto-apply prepares
nothing new until the person answers (StopCode stays as it was; still_looking_due is the new,
optional field). Fictional people and jobs."""

from datetime import UTC, datetime, timedelta
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import (
    GOOD,
    SETTINGS,
    careful,
    fresh_email,
    post_jobs,
    prepare,
    wants,
)
from tests.conftest import World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio
SHARES = "/api/v1/me/bench-card/shares"


async def test_co_prof_09_still_looking_due_pauses_prepare_until_answered(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        share = client.post(
            SHARES, json={"grantee": "Apex Staffing", "how": "copy", "fields": ["name"]}
        ).json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE consents SET granted_at = %s WHERE id = %s",
                (datetime.now(UTC) - timedelta(days=15), share["id"]),
            )
        settings = client.get(SETTINGS).json()
        paused = prepare(client)
        client.post(f"{SHARES}/still-looking")
        after = client.get(SETTINGS).json()
        runs = prepare(client)
    assert settings["still_looking_due"] is True
    assert (paused["items"], paused["stopped"], paused["still_looking_due"]) == ([], "paused", True)
    assert "Still looking?" in paused["message"]
    assert after["still_looking_due"] is False
    assert runs["stopped"] is None
    assert runs["still_looking_due"] is False
    assert len(runs["items"]) == 2


def test_co_prof_09_a_new_person_has_no_check_in_due(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        assert client.get(SETTINGS).json()["still_looking_due"] is False
