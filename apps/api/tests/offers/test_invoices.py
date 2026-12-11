"""The invoice tracker: due dates from net days, overdue and short-paid flags, totals per month, a
formula-safe export, and a reminder draft that is never sent. Private to the workspace."""

import csv
import io
from datetime import date, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.offers import invoices
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/invoices"
# A fixed day, and the app's own "today" is pinned to it by the fixture below. Never the clock at
# import: a long run can cross midnight UTC before a test starts.
TODAY = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def _pin_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(invoices, "_today", lambda: TODAY)


def contract(client: TestClient, net_days: int | None = 30) -> Any:
    offer = client.post(
        "/api/v1/offers",
        json={
            "tax_term": "c2c",
            "rate_amount": "85",
            "end_client": "Example Bank",
            "net_days": net_days,
        },
    ).json()
    made = client.post(
        f"/api/v1/offers/{offer['id']}/accept", json={}, headers={"Idempotency-Key": str(uuid7())}
    )
    return made.json()


def add(client: TestClient, contract_id: str, **fields: Any) -> Any:
    body = {
        "contract_id": contract_id,
        "number": f"INV-{uuid7().hex[-6:]}",
        "period_start": "2027-02-01",
        "period_end": "2027-02-28",
        "amount": "13600.00",
    } | fields
    made = client.post(URL, json=body)
    assert made.status_code == 201, made.text
    return made.json()


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


def test_co_ctr_06_due_date_and_status_from_net_days(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        late = add(client, c["id"], sent_on=ago(40), hours="160")
        fresh = add(client, c["id"], sent_on=ago(1))
        unsent = add(client, c["id"])
        own_terms = add(client, c["id"], sent_on=ago(40), net_days=60)
        overdue = client.get(URL, params={"contract_id": c["id"], "status": "overdue"}).json()
    assert (late["status"], late["due_on"], late["days_late"]) == ("overdue", ago(10), 10)
    assert (late["client"], late["net_days"], late["hours"]) == ("Example Bank", 30, "160.00")
    assert (fresh["status"], unsent["status"], unsent["due_on"]) == ("open", "draft", None)
    assert (own_terms["status"], own_terms["net_days"]) == ("open", 60)
    assert [i["id"] for i in overdue["items"]] == [late["id"]]


def test_co_ctr_06_paid_late_and_short_paid(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        one = add(client, c["id"], sent_on=ago(40))
        two = add(client, c["id"], sent_on=ago(40))
        paid = client.patch(f"{URL}/{one['id']}", json={"paid_on": ago(5)}).json()
        short = client.patch(
            f"{URL}/{two['id']}", json={"paid_on": ago(5), "paid_amount": "13000.00"}
        ).json()
    assert (paid["status"], paid["paid_amount"], paid["days_late"]) == ("paid", "13600.00", 5)
    assert short["status"] == "short_paid"


def test_co_ctr_06_refuses_bad_input(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        first = add(client, c["id"], number="INV-7")
        again = client.post(
            URL,
            json={
                "contract_id": c["id"],
                "number": "inv-7",
                "period_start": "2027-02-01",
                "period_end": "2027-02-28",
                "amount": "1.00",
            },
        )
        backwards = client.post(
            URL,
            json={
                "contract_id": c["id"],
                "number": "INV-8",
                "period_start": "2027-03-01",
                "period_end": "2027-02-01",
                "amount": "1.00",
            },
        )
        overpaid = client.patch(f"{URL}/{first['id']}", json={"paid_amount": "5.00"})
    assert again.status_code == 409
    assert backwards.status_code == 422
    assert overpaid.status_code == 422  # a paid amount needs a paid date


def test_co_ctr_06_totals_per_month_of_work(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        month = {"period_start": "2099-03-01", "period_end": "2099-03-31"}
        paid = add(client, c["id"], amount="1000.00", sent_on=ago(3), **month)
        add(client, c["id"], amount="500.00", sent_on=ago(3), **month)
        add(client, c["id"], amount="250.00", **month)  # not sent: invoiced, not owed yet
        client.patch(f"{URL}/{paid['id']}", json={"paid_on": ago(1)})
        months = client.get(f"{URL}/summary").json()["months"]
    march = next(m for m in months if m["month"] == "2099-03")
    assert (march["invoiced"], march["paid"], march["owed"]) == ("1750.00", "1000.00", "500.00")
    assert months[0]["month"] >= "2099-03"


def test_co_ctr_06_export_is_formula_safe_and_the_reminder_is_only_a_draft(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        tricky = add(client, c["id"], number="=1+1", sent_on=ago(45))
        open_one = add(client, c["id"], sent_on=ago(1))
        exported = client.get(f"{URL}/export.csv")
        draft = client.get(f"{URL}/{tricky['id']}/reminder-draft")
        not_due = client.get(f"{URL}/{open_one['id']}/reminder-draft")
    assert exported.headers["cache-control"] == "no-store"
    rows = list(csv.reader(io.StringIO(exported.text.lstrip("﻿"))))
    assert "'=1+1" in [r[1] for r in rows[1:]]
    body = draft.json()
    assert "=1+1" in body["subject"]
    assert "13,600.00 USD" in body["body"]
    assert "15 days" in body["body"]
    assert "never sends" in body["note"]
    assert not_due.status_code == 422


def test_h7_another_workspace_cannot_add_see_or_change(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        c = contract(ravi)
        invoice = add(ravi, c["id"])
    with signed_in_client("meera@example.com") as meera:
        on_his = meera.post(
            URL,
            json={
                "contract_id": c["id"],
                "number": "X",
                "period_start": "2027-02-01",
                "period_end": "2027-02-28",
                "amount": "1.00",
            },
        )
        listed = [i["id"] for i in meera.get(URL).json()["items"]]
        change = meera.patch(f"{URL}/{invoice['id']}", json={"paid_on": ago(1)})
        gone = meera.delete(f"{URL}/{invoice['id']}")
        draft = meera.get(f"{URL}/{invoice['id']}/reminder-draft")
    assert on_his.status_code == 404
    assert invoice["id"] not in listed
    assert {change.status_code, gone.status_code, draft.status_code} == {404}


@pytest.mark.anyio
async def test_h7_the_database_refuses_an_invoice_on_another_workspace_contract(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        c = contract(ravi)
    meera = world.meera
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        async with scoped_tx(
            app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id
        ) as conn:
            await conn.execute(
                "INSERT INTO invoices (workspace_id, user_id, contract_id, number, period_start,"
                " period_end, amount) VALUES (%s, %s, %s, 'X', '2027-02-01', '2027-02-28', 1)",
                (meera.workspace_id, meera.user_id, c["id"]),
            )


def test_co_ctr_06_an_invoice_number_has_no_control_characters(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        line_break = client.post(
            URL,
            json={
                "contract_id": c["id"],
                "number": "INV-1\r\nBcc: someone@example.com",
                "period_start": "2027-02-01",
                "period_end": "2027-02-28",
                "amount": "1.00",
            },
        )
        ok = add(client, c["id"], number="INV 2027/02-#7")
        renamed = client.patch(f"{URL}/{ok['id']}", json={"number": "A\tB"})
    assert line_break.status_code == 422
    assert renamed.status_code == 422
