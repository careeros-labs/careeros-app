"""CO-FND-05: the automated-decision log (careeros-architecture architecture/data.md
`decision_log`). Each job Autopilot prepares or skips keeps why, in words built by code, with the
rules version and the inputs; "Why?" reads it. Fictional people only."""

from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.matching.fit import weights
from tests.autopilot.test_runs import GOOD, careful, fresh_email, post_jobs, prepare, wants
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

FEED = "/api/v1/activity"


async def test_co_fnd_05_a_prepared_job_keeps_why_and_why_reads_it(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"why{uuid7().hex[-8:]}"
    await post_jobs(ingest_pool, marker, "Northwind", {"Alpha": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        prepared = prepare(client)
        prepare(client)  # a second Prepare adds no run, so no second decision
        feed = client.get(FEED).json()["items"]
        why = client.get(f"{FEED}/{feed[0]['decision_id']}/why")
        unknown = client.get(f"{FEED}/{uuid7()}/why")
    with signed_in_client(fresh_email()) as other:
        theirs = other.get(f"{FEED}/{feed[0]['decision_id']}/why")

    assert [item["state"] for item in prepared["items"]] != []
    assert [item["kind"] for item in feed] == ["run_prepared"]
    assert why.status_code == 200, why.text
    body = why.json()
    assert body["kind"] == "recommendation"
    assert body["subject_type"] == "autopilot_run"  # its own run, so a later job decision
    assert body["subject_id"] == prepared["items"][0]["id"]  # never replaces this reason
    assert body["rules_version"] == weights()["version"]
    assert body["text"].startswith("Prepared because it fits your rules")
    assert "fit" in body["text"].lower()
    assert body["reasons"]  # one line per fit reason, from the score itself
    # Each line says how it went, so a miss never reads like a plus.
    assert all(
        line.split(": ", 1)[0].endswith(("(matches)", "(does not match)", "(check this)"))
        for line in body["reasons"]
    ), body["reasons"]
    assert unknown.status_code == 404
    assert theirs.status_code == 404


def test_co_fnd_05_why_needs_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(f"{FEED}/{uuid7()}/why").status_code == 401
