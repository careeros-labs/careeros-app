"""Contract life: extensions kept as rows with the rate history, status changes, and reminders
60, 45 and 30 days before the end and on the last day."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client


def contract(client: TestClient, **accept: Any) -> Any:
    offer = client.post(
        "/api/v1/offers",
        json={
            "tax_term": "c2c",
            "rate_amount": "85",
            "end_client": "Example Bank",
            "start_date": "2027-01-31",
            "duration_months": 6,
        },
    ).json()
    made = client.post(
        f"/api/v1/offers/{offer['id']}/accept",
        json=accept,
        headers={"Idempotency-Key": str(uuid7())},
    )
    assert made.status_code == 201, made.text
    return made.json()


def mine(client: TestClient, contract_id: str, **params: Any) -> list[Any]:
    items = client.get("/api/v1/reminders", params=params).json()["items"]
    return [r for r in items if r["contract_id"] == contract_id]


def test_co_ctr_01_an_extension_moves_the_end_and_keeps_the_rate_history(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        url = f"/api/v1/contracts/{made['id']}/extensions"
        raised = client.post(
            url, json={"end_date": "2027-12-31", "rate_amount": "90", "from_date": "2027-08-01"}
        )
        longer = client.post(url, json={"end_date": "2028-03-31"})
        earlier = client.post(url, json={"end_date": "2027-06-30"})
    assert raised.status_code == 201, raised.text
    body = longer.json()
    assert (body["end_date"], body["status"]) == ("2028-03-31", "extended")
    assert [r["amount"] for r in body["rate_history"]] == ["85.00", "90.00"]
    assert body["rate_history"][1] == {
        "amount": "90.00",
        "currency": "USD",
        "period": "hour",
        "tax_term": "c2c",
        "from_date": "2027-08-01",
    }
    assert [e["end_date"] for e in body["extensions"]] == ["2027-12-31", "2028-03-31"]
    assert earlier.status_code == 422
    assert earlier.json()["error"]["details"]["fields"][0]["loc"] == ["body", "end_date"]


def test_co_ctr_01_an_ended_contract_cannot_be_extended(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        ended = client.patch(
            f"/api/v1/contracts/{made['id']}",
            json={"status": "cut_early", "end_reason": "Budget cut."},
        ).json()
        extended = client.post(
            f"/api/v1/contracts/{made['id']}/extensions", json={"end_date": "2028-01-31"}
        )
    assert (ended["status"], ended["end_reason"]) == ("cut_early", "Budget cut.")
    assert extended.status_code == 422


def test_co_ctr_02_reminders_at_60_45_30_days_and_the_last_day(world: World) -> None:
    today = datetime.now(UTC).date()
    end = today + timedelta(days=50)
    with signed_in_client("ravi@example.com") as client:
        made = contract(client, start_date=today.isoformat(), end_date=end.isoformat())
        coming = mine(client, made["id"])
        soon = mine(client, made["id"], before=(today + timedelta(days=10)).isoformat())
        client.post(
            f"/api/v1/contracts/{made['id']}/extensions",
            json={"end_date": (end + timedelta(days=5)).isoformat()},
        )
        after_extension = mine(client, made["id"])
        client.patch(f"/api/v1/contracts/{made['id']}", json={"status": "ended"})
        after_end = mine(client, made["id"])
    assert [(r["days_before"], r["due_on"]) for r in coming] == [
        (45, (end - timedelta(days=45)).isoformat()),
        (30, (end - timedelta(days=30)).isoformat()),
        (0, end.isoformat()),
    ]  # the 60-day one was already in the past
    assert coming[0]["no_extension"] is True
    assert "extension" in coming[0]["message"].lower()
    assert [r["days_before"] for r in soon] == [45]
    assert all(r["no_extension"] is False for r in after_extension)
    assert after_end == []


def test_co_ctr_02_the_book_example_dates() -> None:
    from careeros_api.offers.contracts import reminder_dates

    assert reminder_dates(date(2027, 3, 31)) == [
        (60, date(2027, 1, 30)),
        (45, date(2027, 2, 14)),
        (30, date(2027, 3, 1)),
        (0, date(2027, 3, 31)),
    ]


def test_h7_another_workspace_cannot_extend_change_or_see_reminders(world: World) -> None:
    today = datetime.now(UTC).date()
    with signed_in_client("ravi@example.com") as ravi:
        made = contract(
            ravi, start_date=today.isoformat(), end_date=(today + timedelta(days=20)).isoformat()
        )
    with signed_in_client("meera@example.com") as meera:
        extended = meera.post(
            f"/api/v1/contracts/{made['id']}/extensions", json={"end_date": "2030-01-01"}
        )
        changed = meera.patch(f"/api/v1/contracts/{made['id']}", json={"status": "ended"})
        seen = mine(meera, made["id"])
    assert (extended.status_code, changed.status_code) == (404, 404)
    assert seen == []


@pytest.mark.anyio
async def test_h7_the_database_refuses_an_extension_on_another_workspace_contract(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = contract(ravi)
    meera = world.meera
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        async with scoped_tx(
            app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id
        ) as conn:
            await conn.execute(
                "INSERT INTO contract_extensions (workspace_id, user_id, contract_id, end_date)"
                " VALUES (%s, %s, %s, '2030-01-01')",
                (meera.workspace_id, meera.user_id, made["id"]),
            )


def test_co_ctr_01_extension_dates_stay_inside_the_contract(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        offer = client.post(
            "/api/v1/offers",
            json={"tax_term": "c2c", "rate_amount": "85", "start_date": "2027-03-01"},
        ).json()
        made = client.post(
            f"/api/v1/offers/{offer['id']}/accept",
            json={},
            headers={"Idempotency-Key": str(uuid7())},
        ).json()  # a start date, no end date yet
        url = f"/api/v1/contracts/{made['id']}/extensions"
        before_start = client.post(url, json={"end_date": "2027-02-01"})
        rate_too_early = client.post(
            url, json={"end_date": "2027-12-31", "rate_amount": "90", "from_date": "2027-01-01"}
        )
        rate_too_late = client.post(
            url, json={"end_date": "2027-12-31", "rate_amount": "90", "from_date": "2028-01-15"}
        )
        fine = client.post(
            url, json={"end_date": "2027-12-31", "rate_amount": "90", "from_date": "2027-09-01"}
        )
    assert before_start.status_code == 422
    assert before_start.json()["error"]["details"]["fields"][0]["loc"] == ["body", "end_date"]
    for refused in (rate_too_early, rate_too_late):
        assert refused.status_code == 422
        assert refused.json()["error"]["details"]["fields"][0]["loc"] == ["body", "from_date"]
    assert fine.status_code == 201, fine.text
