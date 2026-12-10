"""CO-OFR-06: a counter-offer draft from the person's own numbers and confirmed stories. Rules only,
no AI; it never mentions another offer; nothing is sent. Fictional people, jobs and offers."""

from decimal import Decimal
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.offers import counter
from careeros_api.offers.rates import convert
from careeros_api.offers.schemas import OfferOut, RateConvertIn
from tests.conftest import World
from tests.interviews.test_rounds import applications
from tests.offers.test_offers import add
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

URL = "/api/v1/offers/{}/counter-draft"


def floors(client: TestClient, *items: dict[str, Any]) -> None:
    profile = client.post("/api/v1/profiles", json={"name": "Contracts"}).json()
    saved = client.put(
        f"/api/v1/profiles/{profile['id']}/preferences", json={"rate_floors": list(items)}
    )
    assert saved.status_code == 200, saved.text


def hourly(term: str, amount: str) -> dict[str, Any]:
    return {"tax_term": term, "amount": amount, "currency": "USD", "period": "hour"}


@pytest.mark.anyio
async def test_co_ofr_06_below_the_floor_asks_for_the_floor_with_proven_reasons(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text="Spark pipelines on the data lake. C2C or W2.")
    with signed_in_client(fresh_email()) as client:
        floors(client, hourly("c2c", "90.00"))
        java = next(a for a in applications(client, marker) if "Java" in a["job"]["title"])
        client.post(
            "/api/v1/evidence",
            json={
                "action": "Rewrote the nightly Spark joins.",
                "result": "Loads finish in 40 minutes. Reports by 7 am.",
                "skills": ["Spark"],
            },
        )
        draft = client.post(
            "/api/v1/evidence", json={"action": "Led a Spark team.", "skills": ["Spark"]}
        ).json()
        client.patch(
            f"/api/v1/evidence/{draft['id']}",
            json={"verified": False},
            headers={"If-Match": f'"{draft["version"]}"'},
        )
        offer = add(client, rate_amount="80", end_client="Example Bank", application_id=java["id"])
        body = client.get(URL.format(offer["id"])).json()
    assert (Decimal(body["ask"]), body["tax_term"], body["period"]) == (Decimal(90), "c2c", "hour")
    assert (Decimal(body["floor"]), body["floor_worked_out"]) == (Decimal("90.00"), False)
    assert body["reasons"] == ["Rewrote the nightly Spark joins. Loads finish in 40 minutes."]
    assert "$90/hr C2C" in body["text"]
    assert "Rewrote the nightly Spark joins." in body["text"]
    assert "Led a Spark team" not in body["text"]  # a draft story proves nothing yet
    assert "another offer" not in body["text"].lower()
    assert "90" in body["walk_away"]
    assert body["walk_away"] not in body["text"]  # private: never in the message


def test_co_ofr_06_at_or_above_the_floor_asks_5_percent_more_or_the_persons_number(
    world: World,
) -> None:
    with signed_in_client(fresh_email()) as client:
        floors(client, hourly("c2c", "90.00"))
        offer = add(client, rate_amount="95", end_client="Example Bank")
        body = client.get(URL.format(offer["id"])).json()
        mine = client.get(URL.format(offer["id"]), params={"ask": "120"}).json()
        bad = client.get(URL.format(offer["id"]), params={"ask": "0"})
    assert Decimal(body["ask"]) == Decimal(100)  # 95 x 1.05 = 99.75, rounded up to a dollar
    assert Decimal(mine["ask"]) == Decimal(120)
    assert "$120/hr C2C" in mine["text"]
    assert bad.status_code == 422


def test_co_ofr_06_a_floor_in_another_tax_term_is_worked_out_and_marked(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        floors(client, hourly("w2", "70.00"))
        offer = add(client, rate_amount="80", end_client="Example Bank")
        body = client.get(URL.format(offer["id"])).json()
    case = convert(RateConvertIn(amount=Decimal(70), from_tax_type="w2")).cases[0]
    c2c = next(e.amount for e in case.equivalents if e.tax_type == "c2c")
    assert body["floor_worked_out"] is True
    assert Decimal(body["floor"]) == c2c


def test_co_ofr_06_another_persons_offer_is_not_found(world: World) -> None:
    with signed_in_client(fresh_email()) as owner:
        offer = add(owner, rate_amount="80", end_client="Example Bank")
    with signed_in_client(fresh_email()) as other:
        assert other.get(URL.format(offer["id"])).status_code == 404


def _offer(tax_term: str, amount: str, period: str) -> OfferOut:
    # model_construct: a yearly C2C or W2 offer the API never makes today, to prove the rule holds.
    return OfferOut.model_construct(
        id=uuid7(),
        application_id=None,
        end_client="Example Bank",
        rate_amount=Decimal(amount),
        rate_period=period,
        tax_term=tax_term,
    )


def test_co_ofr_06_a_yearly_offer_never_gets_an_hourly_floor() -> None:
    floors = {"c2c": hourly("c2c", "80.00")}
    c2c = counter.draft(_offer("c2c", "150000", "year"), floors, [], None, None, None)
    w2 = counter.draft(_offer("w2", "120000", "year"), floors, [], None, None, None)
    assert (c2c.floor, c2c.walk_away) == (None, None)
    assert c2c.ask == Decimal(158000)  # 157,500 rounded up to $1,000
    assert (w2.floor, w2.walk_away) == (None, None)  # never an hourly number as a yearly floor


def test_co_ofr_06_a_salary_offer_with_only_an_hourly_floor_has_no_floor(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        floors(client, hourly("c2c", "80.00"))
        offer = add(client, tax_term="salary", rate_amount="140000")
        body = client.get(URL.format(offer["id"]))
    assert body.status_code == 200, body.text
    assert (body.json()["floor"], body.json()["period"]) == (None, "year")


def test_co_ofr_06_a_typed_ask_must_be_more_than_the_offer(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        offer = add(client, rate_amount="95", end_client="Example Bank")
        same = client.get(URL.format(offer["id"]), params={"ask": "95"})
        lower = client.get(URL.format(offer["id"]), params={"ask": "80"})
    assert (same.status_code, lower.status_code) == (422, 422)
    assert same.json()["error"]["code"] == "ask_not_higher"
