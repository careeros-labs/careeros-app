"""Saved searches: filters kept as typed, at most 20 alerts, at most one Fast lane."""

import anyio
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs.saved import service
from careeros_api.jobs.saved.alerts import _job_filters
from careeros_api.jobs.saved.schemas import SavedSearchIn, SearchFilters
from careeros_api.platform.db import make_pool
from careeros_api.platform.errors import AlertCapReachedError
from tests.conftest import World, as_role
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

URL = "/api/v1/saved-searches"
FILTERS = {
    "q": "data engineer",
    "workplace": ["remote"],
    "tax_terms": ["c2c"],
    "posted_within": 3,
    "level": ["senior"],
}


def test_co_srch_06_saved_search_keeps_its_filters(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = client.post(URL, json={"name": "Remote C2C data", "filters": FILTERS})
        listed = client.get(URL).json()
    assert made.status_code == 201
    saved = made.json()
    assert saved["filters"]["tax_terms"] == ["c2c"]
    assert saved["filters"]["posted_within"] == 3
    assert saved["filters"]["level"] == ["senior"]
    assert _job_filters(SearchFilters(level=["senior"]), {"since": None}).level == ("senior",)
    assert (saved["frequency"], saved["notify"], saved["fast_lane"]) == ("daily", False, False)
    assert saved["id"] in [s["id"] for s in listed]


def test_co_srch_06_unknown_filter_is_refused(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.post(URL, json={"name": "Odd", "filters": {"salary_hack": 1}})
    assert response.status_code == 422


def test_co_srch_12_twenty_first_alert_is_refused(world: World) -> None:
    with signed_in_client("omar@example.com") as client:
        for n in range(20):
            made = client.post(URL, json={"name": f"Alert {n}", "filters": {}, "notify": True})
            assert made.status_code == 201
        over = client.post(URL, json={"name": "One more", "filters": {}, "notify": True})
        quiet = client.post(URL, json={"name": "No alert", "filters": {}})
        turn_on = client.patch(f"{URL}/{quiet.json()['id']}", json={"notify": True})
        renamed = client.patch(f"{URL}/{made.json()['id']}", json={"name": "Renamed alert"})
    assert over.status_code == 409
    assert over.json()["error"]["code"] == "alert_cap_reached"
    assert quiet.status_code == 201
    assert turn_on.json()["error"]["code"] == "alert_cap_reached"
    assert (renamed.status_code, renamed.json()["notify"]) == (200, True)


def test_co_ntf_07_only_one_fast_lane(world: World) -> None:
    with signed_in_client("nina@example.com") as client:
        fast = client.post(URL, json={"name": "Fast", "filters": {}, "fast_lane": True}).json()
        second = client.post(URL, json={"name": "Also fast", "filters": {}, "fast_lane": True})
        other = client.post(URL, json={"name": "Other", "filters": {}}).json()
        moved = client.patch(f"{URL}/{other['id']}", json={"fast_lane": True})
        paused = client.patch(f"{URL}/{fast['id']}", json={"notify": False}).json()
        moved_again = client.patch(f"{URL}/{other['id']}", json={"fast_lane": True}).json()
    assert (fast["fast_lane"], fast["notify"]) == (True, True)
    assert second.json()["error"]["code"] == "fast_lane_taken"
    assert moved.json()["error"]["code"] == "fast_lane_taken"
    assert (paused["notify"], paused["fast_lane"]) == (False, False)
    assert (moved_again["fast_lane"], moved_again["notify"]) == (True, True)


def test_co_srch_06_other_workspace_cannot_see_or_change(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        saved = ravi.post(URL, json={"name": "Ravi only", "filters": {}}).json()
    with signed_in_client("meera@example.com") as meera:
        listed = [s["id"] for s in meera.get(URL).json()]
        change = meera.patch(f"{URL}/{saved['id']}", json={"name": "Taken"})
        gone = meera.delete(f"{URL}/{saved['id']}")
    assert saved["id"] not in listed
    assert (change.status_code, gone.status_code) == (404, 404)


def test_co_srch_06_delete_then_gone(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        saved = client.post(URL, json={"name": "Short lived", "filters": {}}).json()
        first = client.delete(f"{URL}/{saved['id']}")
        again = client.delete(f"{URL}/{saved['id']}")
    assert (first.status_code, again.status_code) == (204, 404)


def test_co_srch_06_writes_need_the_csrf_token(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        del client.headers["X-CSRF-Token"]
        response = client.post(URL, json={"name": "No token", "filters": {}})
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_co_srch_12_cap_holds_when_requests_arrive_together(world: World) -> None:
    who = Principal(world.meera.user_id, world.meera.workspace_id, b"")
    alert = SavedSearchIn.model_validate({"name": "Alert", "filters": {}, "notify": True})
    outcomes: list[str] = []

    async def create(pool: AsyncConnectionPool) -> None:
        try:
            await service.create_search(pool, who, alert)
            outcomes.append("ok")
        except AlertCapReachedError:
            outcomes.append("cap")

    pool = make_pool(as_role("careeros_app"), max_size=12)
    await pool.open()
    try:
        for _ in range(15):
            await service.create_search(pool, who, alert)
        async with anyio.create_task_group() as group:
            for _ in range(10):
                group.start_soon(create, pool)
        total = len([s for s in await service.list_searches(pool, who) if s.notify])
    finally:
        await pool.close()
    assert sorted(outcomes) == ["cap"] * 5 + ["ok"] * 5
    assert total == 20
