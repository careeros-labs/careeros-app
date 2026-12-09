"""Money items due: insurance expiring or expired, contracts ending soon, timesheets waiting too
long, invoices past due, soonest first, read only and private."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

from fastapi.testclient import TestClient

from careeros_api.offers import due
from tests.conftest import World
from tests.support.client import signed_in_client

TODAY = datetime.now(UTC).date()  # the app counts days in UTC
URL = "/api/v1/money/due"


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def contract(client: TestClient, **accept: Any) -> Any:
    offer = client.post(
        "/api/v1/offers",
        json={"tax_term": "c2c", "rate_amount": "85", "end_client": "Example Bank"},
    ).json()
    return client.post(
        f"/api/v1/offers/{offer['id']}/accept",
        json=accept,
        headers={"Idempotency-Key": str(uuid7())},
    ).json()


def test_co_ctr_02_lists_every_money_item_that_needs_the_person(world: World) -> None:
    with signed_in_client(f"priya+{uuid7().hex[-6:]}@example.com") as client:
        assert client.get(URL).json() == {"items": []}
        ending = contract(client, start_date=day(-100), end_date=day(20))
        contract(client, start_date=day(-100), end_date=day(90))  # too far away
        client.post(
            "/api/v1/insurance/policies",
            json={
                "kind": "general_liability",
                "insurer": "Example Mutual",
                "limit_amount": "1000000",
                "expires_on": day(5),
            },
        )
        monday = (TODAY - timedelta(days=TODAY.weekday() + 21)).isoformat()
        client.post(
            "/api/v1/timesheets",
            json={
                "contract_id": ending["id"],
                "week_start": monday,
                "hours": "40",
                "submitted_on": day(-10),
            },
        )
        client.post(
            "/api/v1/invoices",
            json={
                "contract_id": ending["id"],
                "number": "INV-1",
                "period_start": day(-60),
                "period_end": day(-31),
                "amount": "13600",
                "sent_on": day(-40),
                "net_days": 30,
            },
        )
        items = client.get(URL).json()["items"]
    kinds = [i["kind"] for i in items]
    assert sorted(kinds) == [
        "contract_ending",
        "insurance_expiring",
        "invoice_overdue",
        "timesheet_waiting",
    ]
    assert [i["due_on"] for i in items] == sorted(i["due_on"] for i in items)
    by_kind = {i["kind"]: i for i in items}
    assert by_kind["contract_ending"]["contract_id"] == ending["id"]
    assert "20 days" in by_kind["contract_ending"]["message"]
    assert "10 days" in by_kind["invoice_overdue"]["message"]
    assert by_kind["insurance_expiring"]["policy_id"] is not None
    assert by_kind["timesheet_waiting"]["timesheet_id"] is not None


def test_h7_another_workspace_sees_none_of_it(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        contract(ravi, start_date=day(-10), end_date=day(3))
        mine = {i["contract_id"] for i in ravi.get(URL).json()["items"]}
    with signed_in_client("meera@example.com") as meera:
        hers = {i["contract_id"] for i in meera.get(URL).json()["items"]}
    assert mine
    assert not (mine & hers)


def test_day_words_use_one_day_and_today() -> None:
    assert [due.ends_in(n) for n in (0, 1, 3)] == [
        "Ends today.",
        "Ends in 1 day.",
        "Ends in 3 days.",
    ]
    assert [due.days_late(n) for n in (1, 4)] == ["1 day late.", "4 days late."]
