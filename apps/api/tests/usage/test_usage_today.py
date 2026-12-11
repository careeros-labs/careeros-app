"""Usage limits (CO-ADM-02) and "Usage left today" (CO-UX-06): every limit in rules/limits.json,
what was used today, a 429 usage_limit_reached with the reset time at the auto-apply limit."""

from datetime import UTC, datetime, time, timedelta
from typing import Any
from uuid import uuid4, uuid7
from zoneinfo import ZoneInfo

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import PREPARE, careful, fresh_email, post_jobs, prepare, wants
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import KEY, setup, start

pytestmark = pytest.mark.anyio

TODAY = "/api/v1/usage/today"


def _quiet_zone() -> str:
    """UTC or Tokyo, whichever is not within an hour of midnight right now (no flake at 00:00)."""
    for name in ("UTC", "Asia/Tokyo"):
        hour = datetime.now(ZoneInfo(name)).hour
        if 1 <= hour <= 22:
            return name
    raise AssertionError("unreachable: the two zones are 9 hours apart")


def _by_key(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in body["items"]}


def test_co_adm_02_every_limit_in_the_file_is_listed_with_its_label_and_number(
    admin_db: str,
) -> None:
    with signed_in_client(fresh_email(), limit_tailorings_per_day=5) as client:
        body = client.get(TODAY).json()
        client.cookies.clear()
        signed_out = client.get(TODAY)
    items = _by_key(body)
    assert list(items) == ["tailorings", "auto_applies", "screening_answers"]
    assert {k: items["tailorings"][k] for k in ("key", "label", "used", "limit")} == {
        "key": "tailorings",
        "label": "Tailorings",
        "used": 0,
        "limit": 5,
    }
    assert (items["auto_applies"]["label"], items["auto_applies"]["limit"]) == ("Auto-applies", 10)
    assert items["screening_answers"]["used"] == 0  # not built yet: the key is ready for #445
    assert signed_out.status_code == 401


def test_co_adm_02_reset_is_the_next_midnight_in_the_stored_zone_else_utc(admin_db: str) -> None:
    zone = _quiet_zone()
    with signed_in_client(fresh_email()) as client:
        before = client.get(TODAY).json()["items"][0]["resets_at"]
        saved = client.patch("/api/v1/me", json={"timezone": zone})
        after = client.get(TODAY).json()["items"][0]["resets_at"]
    assert saved.status_code == 200, saved.text
    now = datetime.now(UTC)
    utc_midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    tomorrow = now.astimezone(ZoneInfo(zone)).date() + timedelta(days=1)
    local_midnight = datetime.combine(tomorrow, time(0), tzinfo=ZoneInfo(zone))
    assert datetime.fromisoformat(before) == utc_midnight
    assert datetime.fromisoformat(after) == local_midnight.astimezone(UTC)


async def test_co_ux_06_a_tailoring_uses_one_of_the_days_five(pools: Any, world: Any) -> None:
    with signed_in_client(fresh_email(), limit_tailorings_per_day=5, **KEY) as client:
        s = await setup(client, pools[0])
        started = start(client, s)
        item = _by_key(client.get(TODAY).json())["tailorings"]
    assert started.status_code == 202
    assert (item["used"], item["limit"]) == (1, 5)


async def test_co_adm_02_prepare_at_the_auto_apply_limit_is_429_with_the_reset_time(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zu{uuid7().hex[-10:]}"
    for n in range(6):  # 6 companies x 2 jobs = 12 jobs; the limit is 10
        await post_jobs(ingest_pool, marker, f"Co{n}", {f"a{n}": "C2C only.", f"b{n}": "C2C only."})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, daily_cap=20, company_cap=2, tax_terms=["c2c"])
        first = prepare(client)
        left = _by_key(client.get(TODAY).json())["auto_applies"]
        refused = client.post(PREPARE, headers={"Idempotency-Key": str(uuid4())})
    assert len([i for i in first["items"] if i["state"] != "skipped"]) == 10
    assert (left["used"], left["limit"]) == (10, 10)
    assert (refused.status_code, refused.json()["error"]["code"]) == (429, "usage_limit_reached")
    details = refused.json()["error"]["details"]
    assert (details["key"], details["limit"]) == ("auto_applies", 10)
    assert datetime.fromisoformat(details["resets_at"]) == datetime.fromisoformat(left["resets_at"])
    assert int(refused.headers["Retry-After"]) > 0
