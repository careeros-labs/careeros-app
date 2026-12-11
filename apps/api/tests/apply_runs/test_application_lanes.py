"""CO-APP-08 lanes (book: work/applying.md, lines 326-332 and 380-381): each application sits in one
lane, each lane has a "review before any run" switch (default on), and a run in a lane whose switch
is on starts only on the person's "start now". Also: the same company and title in another city is
not "already applied" (CO-APP-09 reviewer minor)."""

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.apply_runs import repo
from careeros_api.platform.db.session import scoped_tx
from tests.apply_runs.test_apply_run_guards import copy_job, first_job
from tests.apply_runs.test_apply_runs import application
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio
SETTINGS = "/api/v1/autopilot/settings"
OFF = {"review_direct": False, "review_vendor_submitted": False, "review_auto_prepared": False}


async def test_the_three_review_switches_default_to_on_and_can_be_saved(world: World) -> None:
    with signed_in_client("ravi.lane1@example.com") as client:
        first = client.get(SETTINGS).json()
        saved = client.put(SETTINGS, json={"mode": "off", "review_direct": False}).json()
        again = client.get(SETTINGS).json()
    assert [first[k] for k in OFF] == [True, True, True]
    assert (saved["review_direct"], saved["review_auto_prepared"]) == (False, True)
    assert again["review_direct"] is False


async def test_a_run_waits_for_start_now_while_the_lane_switch_is_on(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        url = f"/api/v1/applications/{app['id']}/runs"
        held = client.post(url)
        listed = client.get(url).json()["items"]
        now = client.post(url, json={"start_now": True})
    assert held.status_code == 409
    assert held.json()["error"]["code"] == "review_required"
    assert held.json()["error"]["details"]["lane"] == "direct"
    assert listed == []  # nothing was started
    assert now.status_code == 202


async def test_a_run_starts_alone_when_the_lane_switch_is_off(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        client.put(SETTINGS, json={"mode": "off", "review_direct": False})
        app = application(client, marker)
        made = client.post(f"/api/v1/applications/{app['id']}/runs")
        client.put(SETTINGS, json={"mode": "off"})  # back to the default: all on
    assert made.status_code == 202


async def test_an_application_with_an_autopilot_run_is_in_the_auto_prepared_lane(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        client.put(SETTINGS, json={"mode": "off", "review_direct": False})
        app = application(client, marker)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO autopilot_runs (workspace_id, user_id, job_id, state, reason,"
                " prepare_key) SELECT workspace_id, user_id, job_id, 'ready_for_you', 'ready',"
                " uuidv7() FROM applications WHERE id = %s",
                (app["id"],),
            )
        held = client.post(f"/api/v1/applications/{app['id']}/runs")
        client.put(SETTINGS, json={"mode": "off"})
    assert held.status_code == 409  # direct is off, but this one is auto-prepared: still on
    assert held.json()["error"]["details"]["lane"] == "auto_prepared"


async def test_a_vendor_submitted_application_is_in_the_vendor_lane(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE applications SET stage = 'submitted_by_vendor' WHERE id = %s", (app["id"],)
            )
    who = world.ravi
    async with scoped_tx(app_pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        assert await repo.lane_of(conn, who.user_id, app["id"]) == "vendor_submitted"  # type: ignore[arg-type]


async def test_same_company_and_title_in_another_city_is_not_already_applied(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        client.put(SETTINGS, json={"mode": "off", **OFF})
        job = first_job(client, marker)
        client.post("/api/v1/applications/submitted", json={"job_id": job})
        same_city = copy_job(admin_db, job)
        other_city = copy_job(admin_db, job)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE job_facts SET facts = jsonb_set(facts, '{location,value}',"
                " '[\"Seattle, WA\"]') WHERE job_id = %s",
                (other_city,),
            )
        twin = client.post("/api/v1/applications", json={"job_id": same_city}).json()
        far = client.post("/api/v1/applications", json={"job_id": other_city}).json()
        blocked = client.post(f"/api/v1/applications/{twin['id']}/runs")
        ok = client.post(f"/api/v1/applications/{far['id']}/runs")
        client.put(SETTINGS, json={"mode": "off"})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "already_applied"
    assert ok.status_code == 202
