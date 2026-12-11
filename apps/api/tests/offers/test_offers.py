"""Offer cards: keep each offer with the assumptions of the day it was added, compare up to 4 by
yearly value and contract value, flag risky terms, and keep them private."""

from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient

from careeros_api.profile import service as profile_service
from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/offers"


def add(client: TestClient, **fields: Any) -> Any:
    made = client.post(URL, json={"tax_term": "c2c", **fields})
    assert made.status_code == 201, made.text
    return made.json()


def compare(client: TestClient, *offers: Any) -> Any:
    return client.get(f"{URL}/compare", params={"ids": [o["id"] for o in offers]})


def test_co_ofr_03_an_offer_card_is_kept_and_read_back(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = add(
            client,
            vendor_chain=["Apex Staffing", "Prime One"],
            end_client="Example Bank",
            rate_amount="85.00",
            net_days=30,
            duration_months=12,
            reply_by="2026-12-15",
            notes="Recruiter said the rate can move to 88.",
        )
        one = client.get(f"{URL}/{made['id']}").json()
        listed = [o["id"] for o in client.get(URL).json()["items"]]
    assert (made["layers"], made["client_unknown"], made["rate_period"]) == (2, False, "hour")
    assert made["status"] == "open"
    assert one == made
    assert listed[0] == made["id"]


def test_co_ofr_04_compare_by_contract_length_and_flag_risky_terms(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        short = add(client, rate_amount="95", duration_months=6, end_client="Example Bank")
        long = add(
            client,
            rate_amount="85",
            duration_months=12,
            net_days=60,
            pay_when_paid=True,
            vendor_chain=["A", "B", "C"],
        )
        plain = add(client, rate_amount="75")
        answer = compare(client, short, long, plain)
    assert answer.status_code == 200, answer.text
    items = {i["offer"]["id"]: i for i in answer.json()["items"]}
    first, second, third = items[short["id"]], items[long["id"]], items[plain["id"]]
    assert float(first["values"][1]["yearly_value"]) > float(second["values"][1]["yearly_value"])
    assert float(second["contract_value"]) > float(first["contract_value"])  # 12 months beat 6
    assert [v["bench_weeks"] for v in third["values"]] == [0, 4, 8]
    assert third["values"][1]["yearly_value"] == "117877"  # the book's $75/h C2C example
    assert third["contract_value"] is None
    assert first["flags"] == []
    assert set(second["flags"]) == {
        "pay_when_paid",
        "net_60_or_more",
        "three_or_more_layers",
        "client_unknown",
    }
    assert "not tax advice" in answer.json()["note"].lower()


def test_co_ofr_04_more_than_four_is_refused(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        offers = [add(client, rate_amount="80") for _ in range(5)]
        answer = compare(client, *offers)
    assert answer.status_code == 422


def test_co_ofr_04_a_saved_offer_keeps_its_own_assumptions(admin_db: str, world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        offer = add(client, rate_amount="75")
        before = compare(client, offer).json()["items"][0]["values"][1]["yearly_value"]
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE offers SET assumptions_snapshot = assumptions_snapshot"
                ' || \'{"business_costs": "0"}\' WHERE id = %s',
                (offer["id"],),
            )
        after = compare(client, offer).json()["items"][0]["values"][1]["yearly_value"]
    assert before == "117877"
    assert int(after) > int(before)  # the stored copy is what counts, not today's defaults


def test_co_ofr_03_change_decline_and_delete(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        offer = add(client, rate_amount="80", end_client="Example Bank", notes="First call.")
        changed = client.patch(
            f"{URL}/{offer['id']}",
            json={"status": "declined", "end_client": None, "notes": "Said no."},
        ).json()
        kept = client.patch(f"{URL}/{offer['id']}", json={"rate_amount": None}).json()
        gone = client.delete(f"{URL}/{offer['id']}")
        again = client.get(f"{URL}/{offer['id']}")
    assert (changed["status"], changed["client_unknown"], changed["notes"]) == (
        "declined",
        True,
        "Said no.",
    )
    assert kept["rate_amount"] == "80.00"  # a required field is never cleared
    assert (gone.status_code, again.status_code) == (204, 404)


def test_co_ofr_03_notes_are_stored_sealed(admin_db: str, world: World) -> None:
    secret = f"Walk away below 82 {uuid7().hex}"
    with signed_in_client("ravi@example.com") as client:
        offer = add(client, rate_amount="85", notes=secret)
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT t::text FROM offers t WHERE id = %s", (offer["id"],)).fetchone()
    assert row is not None
    assert secret[-32:] not in row[0]
    assert offer["notes"] == secret


def test_h7_another_workspace_cannot_see_compare_or_link(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        offer = add(ravi, rate_amount="85")
        rtr = ravi.post(
            "/api/v1/rtr",
            json={"vendor": "Apex", "title": "SRE"},
            headers={"Idempotency-Key": str(uuid7())},
        ).json()
    with signed_in_client("meera@example.com") as meera:
        listed = [o["id"] for o in meera.get(URL).json()["items"]]
        read = meera.get(f"{URL}/{offer['id']}")
        compared = compare(meera, offer)
        change = meera.patch(f"{URL}/{offer['id']}", json={"status": "declined"})
        gone = meera.delete(f"{URL}/{offer['id']}")
        linked = meera.post(URL, json={"tax_term": "c2c", "rate_amount": "80", "rtr_id": rtr["id"]})
        orphan = meera.post(
            URL, json={"tax_term": "c2c", "rate_amount": "80", "application_id": str(uuid7())}
        )
    assert offer["id"] not in listed
    assert {read.status_code, compared.status_code, change.status_code, gone.status_code} == {404}
    assert (linked.status_code, orphan.status_code) == (404, 404)


def test_co_ofr_03_writes_need_sign_in_and_the_csrf_token(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        del client.headers["X-CSRF-Token"]
        no_csrf = client.post(URL, json={"tax_term": "c2c", "rate_amount": "80"})
        client.cookies.clear()
        signed_out = client.get(URL)
    assert no_csrf.json()["error"]["code"] == "csrf_failed"
    assert signed_out.status_code == 401


def test_co_ofr_03_switching_salary_and_hourly_needs_a_new_rate(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        salary = add(client, tax_term="salary", rate_amount="130000")
        unit_only = client.patch(f"{URL}/{salary['id']}", json={"tax_term": "c2c"})
        with_rate = client.patch(
            f"{URL}/{salary['id']}", json={"tax_term": "c2c", "rate_amount": "90"}
        )
        same_unit = client.patch(f"{URL}/{salary['id']}", json={"tax_term": "w2"})
    assert unit_only.status_code == 422
    assert unit_only.json()["error"]["details"]["fields"][0]["loc"] == ["body", "rate_amount"]
    assert (with_rate.json()["tax_term"], with_rate.json()["rate_period"]) == ("c2c", "hour")
    assert same_unit.json()["rate_amount"] == "90.00"


def test_co_ofr_04_compare_refuses_a_snapshot_with_too_few_hours(
    admin_db: str, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        offer = add(client, rate_amount="75")
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE offers SET assumptions_snapshot = assumptions_snapshot"
                ' || \'{"hours_per_week": "5"}\' WHERE id = %s',
                (offer["id"],),
            )
        answer = compare(client, offer)
    assert answer.status_code == 422
    assert answer.json()["error"]["code"] == "validation_failed"


def test_co_ofr_04_an_offer_under_my_own_floor_is_flagged(world: World) -> None:
    floors = [
        {"tax_term": "c2c", "amount": "90.00", "currency": "USD", "period": "hour"},
        {"tax_term": "full_time", "amount": "150000.00", "currency": "USD", "period": "year"},
    ]
    with signed_in_client("sam@example.com") as client:
        profile = client.post("/api/v1/profiles", json={"name": "Contracts"}).json()
        saved = client.put(
            f"/api/v1/profiles/{profile['id']}/preferences", json={"rate_floors": floors}
        )
        assert saved.status_code == 200, saved.text
        low = add(client, rate_amount="85", end_client="Example Bank")
        fine = add(client, rate_amount="95", end_client="Example Bank")
        salary = add(client, tax_term="salary", rate_amount="140000")
        no_floor = add(client, tax_term="w2", rate_amount="40", end_client="Example Bank")
        items = {
            i["offer"]["id"]: i["flags"]
            for i in compare(client, low, fine, salary, no_floor).json()["items"]
        }
    assert items[low["id"]] == ["below_rate_floor"]
    assert items[fine["id"]] == []
    assert items[salary["id"]] == ["below_rate_floor"]
    assert items[no_floor["id"]] == []  # no W2 floor set: nothing is guessed


def test_co_ofr_04_compare_opens_only_the_rate_floors(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    real = profile_service._open_facts

    async def spy(*args: Any) -> Any:
        opened.append(args[-1])
        return await real(*args)

    monkeypatch.setattr(profile_service, "_open_facts", spy)
    with signed_in_client("sam@example.com") as client:
        offer = add(client, rate_amount="85")
        compare(client, offer)
    assert opened == ["pref.rate_floors"]  # never the sealed work status


def test_co_ofr_09_cash_needed_before_the_first_payment(world: World) -> None:
    """$90/h net-45: 1,744 paid hours (4 bench weeks) x 90 x (15 + 5 + 45) / 365 = about $27,953."""
    with signed_in_client("ravi@example.com") as client:
        c2c = add(client, rate_amount="90", net_days=45)
        w2 = add(client, tax_term="w2", rate_amount="60", net_days=45)
        salary = add(client, tax_term="salary", rate_amount="130000")
        items = compare(client, c2c, w2, salary).json()["items"]
    assert items[0]["cash_gap"] == "27952"
    assert (items[1]["cash_gap"], items[2]["cash_gap"]) == (None, None)  # paid by payroll


def test_co_ofr_09_cash_gap_waits_for_net_days(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        # No net days on the card: the saved default (45) is not a number the person gave.
        offer = add(client, rate_amount="90")
        item = compare(client, offer).json()["items"][0]
    assert item["cash_gap"] is None
