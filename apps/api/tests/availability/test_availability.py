"""Times a person can take calls: a few weekly windows and one-off dates, in their own time zone.
Scheduling replies offer only these. Fictional people only."""

import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.availability import Availability, next_slots
from careeros_api.identity import Principal
from tests.account.test_export_coverage import KEK
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

URL = "/api/v1/availability"
CHICAGO = ZoneInfo("America/Chicago")


def windows(**changes: object) -> Availability:
    return Availability.model_validate(
        {
            "time_zone": "America/Chicago",
            "weekly": [{"weekday": 0, "starts": "09:00", "ends": "11:00"}],
            "dates": [],
        }
        | changes
    )


def at(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=CHICAGO)


def test_co_ux_05_next_slots_are_the_weekly_windows_in_the_persons_zone() -> None:
    monday_early = at(2027, 3, 1, 8)
    slots = next_slots(windows(), monday_early, 2)
    assert slots == [
        (at(2027, 3, 1, 9), at(2027, 3, 1, 11)),
        (at(2027, 3, 8, 9), at(2027, 3, 8, 11)),
    ]


def test_co_ux_05_a_window_that_already_began_is_not_offered() -> None:
    monday_late = at(2027, 3, 1, 9, 30)
    assert next_slots(windows(), monday_late, 1) == [(at(2027, 3, 8, 9), at(2027, 3, 8, 11))]


def test_co_ux_05_the_clock_change_keeps_the_local_time() -> None:
    # Chicago moves to summer time on 14 Mar 2027: 9:00 is 15:00 UTC before and 14:00 UTC after.
    first, second = next_slots(windows(), at(2027, 3, 8, 8), 2)
    assert first[0].astimezone(UTC).hour == 15
    assert second[0].astimezone(UTC).hour == 14
    assert second[0].astimezone(CHICAGO).hour == 9


def test_co_ux_05_one_off_dates_count_only_on_their_day_and_twins_are_offered_once() -> None:
    plan = windows(
        weekly=[{"weekday": 0, "starts": "09:00", "ends": "11:00"}],
        dates=[
            {"on": "2027-03-03", "starts": "13:00", "ends": "14:00"},
            {"on": "2027-03-08", "starts": "09:00", "ends": "11:00"},
        ],
    )
    assert next_slots(plan, at(2027, 3, 1, 12), 5) == [
        (at(2027, 3, 3, 13), at(2027, 3, 3, 14)),
        (at(2027, 3, 8, 9), at(2027, 3, 8, 11)),
        (at(2027, 3, 15, 9), at(2027, 3, 15, 11)),
    ]


def test_co_ux_05_nothing_saved_offers_nothing() -> None:
    assert next_slots(windows(weekly=[]), at(2027, 3, 1, 8), 3) == []


def test_co_ux_05_saved_windows_are_the_persons_own(world: World) -> None:
    plan = {
        "time_zone": "America/Chicago",
        "weekly": [
            {"weekday": 1, "starts": "09:00", "ends": "11:30"},
            {"weekday": 3, "starts": "14:00", "ends": "16:00"},
        ],
        "dates": [{"on": "2027-03-06", "starts": "10:00", "ends": "12:00"}],
    }
    with signed_in_client(fresh_email()) as client:
        empty = client.get(URL).json()
        saved = client.put(URL, json=plan)
        again = client.get(URL).json()
        cleared = client.put(URL, json=plan | {"weekly": [], "dates": []}).json()
        client.put(URL, json=plan)
        client.cookies.clear()
        signed_out = client.get(URL)
    with signed_in_client("meera@example.com") as meera:
        hers = meera.get(URL).json()
    assert empty == {"time_zone": "UTC", "weekly": [], "dates": []}
    assert saved.status_code == 200, saved.text
    assert again["weekly"] == [
        {"weekday": 1, "starts": "09:00:00", "ends": "11:30:00"},
        {"weekday": 3, "starts": "14:00:00", "ends": "16:00:00"},
    ]
    assert again["dates"] == [{"on": "2027-03-06", "starts": "10:00:00", "ends": "12:00:00"}]
    assert again["time_zone"] == "America/Chicago"
    assert cleared["weekly"] == []
    assert signed_out.status_code == 401
    assert "2027-03-06" not in json.dumps(hers)


@pytest.mark.parametrize(
    "bad",
    [
        {"time_zone": "Mars/Olympus"},
        {"weekly": [{"weekday": 7, "starts": "09:00", "ends": "10:00"}]},
        {"weekly": [{"weekday": 0, "starts": "11:00", "ends": "10:00"}]},
        {"dates": [{"on": "2027-03-06", "starts": "10:00", "ends": "10:00"}]},
        {"weekly": [{"weekday": 0, "starts": "09:00", "ends": "10:00", "extra": 1}]},
    ],
)
def test_co_ux_05_a_wrong_window_is_refused(world: World, bad: dict[str, object]) -> None:
    plan = {"time_zone": "UTC", "weekly": [], "dates": []} | bad
    with signed_in_client(fresh_email()) as client:
        refused = client.put(URL, json=plan)
    assert refused.status_code == 422


@pytest.mark.anyio
async def test_co_ux_05_export_holds_your_windows(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    plan = {
        "time_zone": "Asia/Kolkata",
        "weekly": [{"weekday": 4, "starts": "18:00", "ends": "19:00"}],
        "dates": [],
    }
    with signed_in_client("ravi@example.com") as client:
        assert client.put(URL, json=plan).status_code == 200
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert data["availability"]["time_zone"] == "Asia/Kolkata"
    assert data["availability"]["weekly"] == [
        {"weekday": 4, "starts": "18:00:00", "ends": "19:00:00"}
    ]
