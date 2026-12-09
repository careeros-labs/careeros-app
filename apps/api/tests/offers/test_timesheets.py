"""Weekly timesheets: one per contract and week, a status from the dates, and a flag when a
submitted week waits more than 3 working days for approval. Private to the workspace."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient

from careeros_api.offers import timesheets
from careeros_api.offers.timesheets import working_days_between
from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/timesheets"
TODAY = datetime.now(UTC).date()  # the app counts days in UTC


def contract(client: TestClient) -> Any:
    offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "85"}).json()
    return client.post(
        f"/api/v1/offers/{offer['id']}/accept", json={}, headers={"Idempotency-Key": str(uuid7())}
    ).json()


def monday(weeks_ago: int) -> str:
    this_week = TODAY - timedelta(days=TODAY.weekday())
    return (this_week - timedelta(weeks=weeks_ago)).isoformat()


def add(client: TestClient, contract_id: str, **fields: Any) -> Any:
    made = client.post(URL, json={"contract_id": contract_id, "hours": "40"} | fields)
    assert made.status_code == 201, made.text
    return made.json()


def test_co_ctr_05_working_days_skip_the_weekend() -> None:
    friday = date(2027, 3, 5)
    assert working_days_between(friday, date(2027, 3, 8)) == 1  # Monday
    assert working_days_between(friday, date(2027, 3, 10)) == 3  # Wednesday: still fine
    assert working_days_between(friday, date(2027, 3, 11)) == 4  # Thursday: waiting too long
    assert working_days_between(friday, friday) == 0


def test_co_ctr_05_status_from_the_dates(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        draft = add(client, c["id"], week_start=monday(0))
        fresh = add(client, c["id"], week_start=monday(1), submitted_on=TODAY.isoformat())
        waiting = add(
            client,
            c["id"],
            week_start=monday(3),
            submitted_on=(TODAY - timedelta(days=10)).isoformat(),
        )
        done = add(
            client,
            c["id"],
            week_start=monday(2),
            submitted_on=(TODAY - timedelta(days=10)).isoformat(),
        )
        approved = client.patch(
            f"{URL}/{done['id']}", json={"approved_on": TODAY.isoformat()}
        ).json()
        listed = [
            t["week_start"]
            for t in client.get(URL, params={"contract_id": c["id"]}).json()["items"]
        ]
    assert (draft["status"], fresh["status"]) == ("draft", "submitted")
    assert waiting["status"] == "waiting_too_long"
    assert waiting["working_days_waiting"] >= 6
    assert (approved["status"], approved["working_days_waiting"]) == ("approved", 0)
    assert listed == [monday(0), monday(1), monday(2), monday(3)]


def test_co_ctr_05_refuses_bad_weeks_and_dates(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        first = add(client, c["id"], week_start="2027-03-01")
        again = client.post(
            URL, json={"contract_id": c["id"], "week_start": "2027-03-01", "hours": "8"}
        )
        tuesday = client.post(
            URL, json={"contract_id": c["id"], "week_start": "2027-03-02", "hours": "8"}
        )
        unsent = client.patch(f"{URL}/{first['id']}", json={"approved_on": "2027-03-08"})
        client.patch(f"{URL}/{first['id']}", json={"submitted_on": "2027-03-05"})
        before = client.patch(f"{URL}/{first['id']}", json={"approved_on": "2027-03-04"})
        gone = client.delete(f"{URL}/{first['id']}")
    assert again.status_code == 409
    assert tuesday.status_code == 422
    assert unsent.json()["error"]["details"]["fields"][0]["loc"] == ["body", "approved_on"]
    assert before.status_code == 422
    assert gone.status_code == 204


def test_h7_another_workspace_cannot_add_see_or_change(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        c = contract(ravi)
        sheet = add(ravi, c["id"], week_start="2027-03-08")
    with signed_in_client("meera@example.com") as meera:
        on_his = meera.post(
            URL, json={"contract_id": c["id"], "week_start": "2027-03-15", "hours": "8"}
        )
        listed = meera.get(URL, params={"contract_id": c["id"]})
        change = meera.patch(f"{URL}/{sheet['id']}", json={"hours": "1"})
        gone = meera.delete(f"{URL}/{sheet['id']}")
    assert {on_his.status_code, listed.status_code, change.status_code, gone.status_code} == {404}


def test_co_ctr_05_dates_cannot_be_before_the_week_or_in_the_future(world: World) -> None:
    # Two days ahead is the future everywhere on Earth (one day ahead is "today" east of UTC).
    later_day = (TODAY + timedelta(days=2)).isoformat()
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        early = client.post(
            URL,
            json={
                "contract_id": c["id"],
                "week_start": monday(0),
                "hours": "8",
                "submitted_on": (date.fromisoformat(monday(0)) - timedelta(days=1)).isoformat(),
            },
        )
        future = client.post(
            URL,
            json={
                "contract_id": c["id"],
                "week_start": monday(1),
                "hours": "8",
                "submitted_on": later_day,
            },
        )
        sheet = add(client, c["id"], week_start=monday(2), submitted_on=TODAY.isoformat())
        approved_later = client.patch(f"{URL}/{sheet['id']}", json={"approved_on": later_day})
    for answer, field in (
        (early, "submitted_on"),
        (future, "submitted_on"),
        (approved_later, "approved_on"),
    ):
        assert answer.status_code == 422, answer.text
        assert answer.json()["error"]["details"]["fields"][0]["loc"] == ["body", field]


def test_co_ctr_05_today_east_of_utc_is_not_the_future(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 20:00 UTC on Wed 10 Mar 2027 is already Thursday 11 Mar in India and in Kiribati (UTC+14).
    monkeypatch.setattr(timesheets, "utc_now", lambda: datetime(2027, 3, 10, 20, tzinfo=UTC))
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        east = client.post(
            URL,
            json={
                "contract_id": c["id"],
                "week_start": "2027-03-08",
                "hours": "8",
                "submitted_on": "2027-03-11",
            },
        )
        too_far = client.post(
            URL,
            json={
                "contract_id": c["id"],
                "week_start": "2027-03-01",
                "hours": "8",
                "submitted_on": "2027-03-12",
            },
        )
    assert east.status_code == 201, east.text
    assert too_far.status_code == 422
