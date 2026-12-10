"""G1: a warning when two of a person's interview rounds overlap, or one starts less than 30
minutes after another ends, across all their applications and time zones (compared in UTC). It
warns, never blocks. Fictional people and jobs."""

from datetime import UTC, datetime, timedelta

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.interviews.clash import kind
from tests.conftest import World
from tests.interviews.test_rounds import add, applications
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

T = datetime(2027, 3, 16, 15, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ((T, T + HOUR), (T + timedelta(minutes=30), T + 2 * HOUR), "overlap"),
        ((T, T + HOUR), (T + HOUR, T + 2 * HOUR), "too_close"),  # back to back
        ((T, T + HOUR), (T + HOUR + timedelta(minutes=29), None), "too_close"),
        ((T, T + HOUR), (T + HOUR + timedelta(minutes=30), None), None),  # 30 minutes is enough
        ((T, None), (T + timedelta(minutes=45), None), "overlap"),  # no end: one hour
        ((T, T + HOUR), (T + timedelta(days=1), None), None),
        ((T + timedelta(days=1), None), (T, T + HOUR), None),
    ],
)
def test_g1_the_clash_rule(
    a: tuple[datetime, datetime | None], b: tuple[datetime, datetime | None], expected: str | None
) -> None:
    assert kind(a, b) == expected
    assert kind(b, a) == expected


@pytest.mark.anyio
async def test_g1_rounds_that_overlap_in_utc_warn_on_both_and_in_the_upcoming_list(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        first, second, third = applications(client, marker)
        # 10:00-11:00 in Chicago is 15:00-16:00 UTC; 11:30 in New York is 15:30 UTC.
        chicago = add(
            client,
            first["id"],
            starts_at="2027-03-16T10:00:00-05:00",
            ends_at="2027-03-16T11:00:00-05:00",
        )
        new_york = add(
            client,
            second["id"],
            starts_at="2027-03-16T11:30:00-04:00",
            ends_at=None,
            other_tz="America/New_York",
        )
        next_day = add(client, third["id"], starts_at="2027-03-17T10:00:00-05:00", ends_at=None)
        again = client.get(f"/api/v1/rounds/{chicago['id']}").json()
        upcoming = client.get("/api/v1/interviews", params={"upcoming": True}).json()["items"]
    assert [(c["round_id"], c["kind"]) for c in new_york["clashes"]] == [(chicago["id"], "overlap")]
    assert new_york["clashes"][0]["job_title"] == first["job"]["title"]
    assert [(c["round_id"], c["kind"]) for c in again["clashes"]] == [(new_york["id"], "overlap")]
    assert chicago["clashes"] == []  # nothing else existed when it was added
    assert next_day["clashes"] == []
    by_id = {r["id"]: r for r in upcoming}
    assert [c["round_id"] for c in by_id[chicago["id"]]["clashes"]] == [new_york["id"]]
    assert by_id[next_day["id"]]["clashes"] == []


@pytest.mark.anyio
async def test_g1_another_persons_rounds_never_clash(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as one:
        mine = applications(one, marker)[0]
        add(one, mine["id"], starts_at="2027-03-16T10:00:00-05:00", ends_at=None)
    with signed_in_client(fresh_email()) as other:
        theirs = applications(other, marker)[0]
        made = add(other, theirs["id"], starts_at="2027-03-16T10:00:00-05:00", ends_at=None)
    assert made["clashes"] == []
