"""CO-ANS-09: a stale legal core stops auto-apply (Needs you) until the person taps "still true";
StopCode stays as it was, legal_reconfirm_due is the new, optional field. Fictional people."""

from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import GOOD, careful, fresh_email, post_jobs, prepare, wants
from tests.conftest import World
from tests.profile.test_answers import answers_url
from tests.profile.test_legal_reconfirm import age
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio


async def test_co_ans_09_a_stale_legal_core_pauses_prepare_until_still_true(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        [profile] = client.get("/api/v1/profiles").json()
        saved = client.put(
            answers_url(profile["id"], "us_citizen"), json={"answer": False, "consent": True}
        )
        assert saved.status_code == 200, saved.text
        age(admin_db, profile["id"], 91)
        paused = prepare(client)
        client.post("/api/v1/me/legal/confirm")
        runs = prepare(client)
    assert (paused["items"], paused["stopped"], paused["legal_reconfirm_due"]) == (
        [],
        "paused",
        True,
    )
    assert "still true" in paused["message"]
    assert (runs["stopped"], runs["legal_reconfirm_due"], len(runs["items"])) == (None, False, 2)
