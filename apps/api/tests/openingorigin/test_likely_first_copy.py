"""N4: which vendor copy of one opening is likely closest to the client, a guess from stored
data (arrival, text the other copies repeat, the highest rate per tax term). Fictional data."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.openingorigin.origin import VendorCopy, likely_first
from careeros_api.openingorigin.schemas import OpeningOriginTerm
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, Person, World, as_role
from tests.mail.test_mail_sync import (
    FakeGmail,
    connected,  # noqa: F401 (fixture)
    gmail,  # noqa: F401 (fixture)
    mail_cards,
    run_sync,
    vendor_mail,
)
from tests.support.client import signed_in_client
from tests.support.timing import best_cpu_seconds

pytestmark = pytest.mark.anyio

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
COMMON = "Role: Java Developer\nEnd client: Example Bank\nDuration: 12 months on site\n"
FULL = COMMON + "Skills: Java Spring Kafka\nMust have banking domain experience\n"


def copy(
    vendor: str,
    minutes: int,
    text: str | None = COMMON,
    rate: str | None = None,
    term: OpeningOriginTerm | None = "c2c",
) -> VendorCopy:
    return VendorCopy(
        job_id=uuid7(),
        vendor=vendor,
        arrived_at=T0 + timedelta(minutes=minutes),
        text=text,
        rate=Decimal(rate) if rate else None,
        currency="USD",
        term=term,
    )


def test_n4_all_three_signals_name_the_same_first_copy() -> None:
    first = copy("Apex Staffing", 0, FULL, "72")
    found = likely_first(
        [
            copy("Quickhire", 90, COMMON + "Skills: Java Spring Kafka\n", "65"),
            first,
            copy("Northstar IT", 180, COMMON + "Must have banking domain experience\n", "60"),
        ]
    )
    assert found.copies == 3
    assert found.likely_first is not None
    assert (found.likely_first.job_id, found.likely_first.vendor) == (first.job_id, "Apex Staffing")
    assert found.reasons == [
        "arrived first",
        "most complete text: 5 lines other copies repeat",
        "highest rate seen: $72/hr C2C",
    ]
    [rate] = found.highest_rates
    assert (rate.tax_term, rate.amount, rate.currency, rate.vendor) == (
        "c2c",
        "72",
        "USD",
        "Apex Staffing",
    )
    assert "guess" in found.note


def test_n4_signals_that_disagree_give_no_clear_first_copy() -> None:
    found = likely_first([copy("Apex Staffing", 0, rate="60"), copy("Quickhire", 120, rate="72")])
    assert found.likely_first is None
    assert found.reasons == []
    assert [(r.amount, r.vendor) for r in found.highest_rates] == [("72", "Quickhire")]


def test_n4_one_signal_alone_is_too_weak() -> None:
    # Two texts alone never show who copied whom: what they share, both have.
    found = likely_first([copy("Apex Staffing", 0, FULL), copy("Quickhire", 120)])
    assert found.likely_first is None


def test_n4_mail_minutes_apart_is_a_tie_not_a_first() -> None:
    found = likely_first([copy("Apex Staffing", 0, rate="72"), copy("Quickhire", 5, rate="65")])
    assert found.likely_first is None


def test_n4_w2_and_c2c_rates_are_never_compared() -> None:
    first = copy("Quickhire", 0, FULL, "65", "c2c")
    found = likely_first(
        [
            copy("Apex Staffing", 120, COMMON + "Skills: Java Spring Kafka\n", "80", "w2"),
            first,
            copy("Northstar IT", 180, COMMON + "Must have banking domain experience\n", None),
        ]
    )
    # Arrival and text name Quickhire; Apex's higher W2 number does not count against it.
    assert found.likely_first is not None
    assert found.likely_first.vendor == "Quickhire"
    assert not any("rate" in r for r in found.reasons)
    assert {(r.tax_term, r.amount) for r in found.highest_rates} == {("c2c", "65"), ("w2", "80")}


def test_n4_a_single_copy_has_nothing_to_compare() -> None:
    found = likely_first([copy("Apex Staffing", 0, FULL, "72")])
    assert found.copies == 1
    assert found.likely_first is None
    assert found.highest_rates == []
    assert likely_first([]).copies == 0


def test_n4_copies_without_readable_text_still_count_by_arrival_and_rate() -> None:
    found = likely_first([copy("Apex Staffing", 0, None, "72"), copy("Quickhire", 120, None, "65")])
    assert found.likely_first is not None
    assert found.likely_first.vendor == "Apex Staffing"


def test_n4_hostile_long_text_stays_fast() -> None:
    huge = "\n".join(f"line {i} " + "x" * 400 for i in range(20_000)) + "|" * 100_000
    copies = [copy(f"Vendor {i}", i * 60, huge, str(60 + i)) for i in range(20)]
    assert best_cpu_seconds(lambda: likely_first(copies), limit=0.5) < 0.5


async def test_n4_the_api_names_the_vendor_that_came_first(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    client = f"Example Bank {uuid7().hex[-8:]}"
    skills = "| Skills: Java Spring Kafka"
    banking = "| Must have banking domain experience"
    req = "| Req ID: JR-4521 "
    gmail.add(
        vendor_mail(
            "Arjun Rao <arjun@talentbridge.example>",
            client,
            "$65/hr C2C",
            30,
            req + skills + banking,
        )
    )
    gmail.add(
        vendor_mail("Lina Park <lina@northstar-it.example>", client, "$58/hr C2C", 10, req + skills)
    )
    gmail.add(vendor_mail("Sam Lee <sam@quickhire.example>", client, "$50/hr W2", 5, req + banking))
    await run_sync(app_pool, gmail, connected)

    with signed_in_client("ravi@example.com") as ravi:
        cards = {card["pay"]["min"]["amount"]: card for card in mail_cards(ravi)}
        answer = ravi.get(f"/api/v1/jobs/{cards['58']['id']}/likely-first-copy")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["copies"] == 3
    assert body["likely_first"]["vendor"] == "Arjun Rao"
    assert body["likely_first"]["job_id"] == cards["65"]["id"]
    assert body["reasons"][0] == "arrived first"
    assert body["reasons"][1].startswith("most complete text: ")
    assert body["reasons"][2] == "highest rate seen: $65/hr C2C"
    rates = {(r["tax_term"], r["amount"], r["vendor"]) for r in body["highest_rates"]}
    assert rates == {("c2c", "65", "Arjun Rao"), ("w2", "50", "Sam Lee")}


async def test_n4_a_copy_matched_only_by_title_client_and_length_names_no_vendor(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    # No Req ID: the two mails may be two openings at one client, so neither is compared.
    client = f"Example Bank {uuid7().hex[-8:]}"
    gmail.add(vendor_mail("Arjun Rao <arjun@talentbridge.example>", client, "$65/hr C2C", 30, ""))
    gmail.add(vendor_mail("Lina Park <lina@northstar-it.example>", client, "$58/hr C2C", 10, ""))
    await run_sync(app_pool, gmail, connected)

    with signed_in_client("ravi@example.com") as ravi:
        cards = {card["pay"]["min"]["amount"]: card for card in mail_cards(ravi)}
        [copy] = ravi.get(f"/api/v1/jobs/{cards['58']['id']}").json()["same_opening"]
        answer = ravi.get(f"/api/v1/jobs/{cards['58']['id']}/likely-first-copy").json()
    assert copy["match"] == "likely"
    assert (answer["copies"], answer["likely_first"], answer["highest_rates"]) == (1, None, [])


async def test_h7_meera_cannot_read_the_first_copy_of_ravis_mail_job(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    world: World,
) -> None:
    gmail.add(vendor_mail("Arjun Rao <arjun@talentbridge.example>", "Example Bank", "$65/hr", 30))
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as ravi:
        [card] = mail_cards(ravi)
        mine = ravi.get(f"/api/v1/jobs/{card['id']}/likely-first-copy")
    with signed_in_client("meera@example.com") as meera:
        hers = meera.get(f"/api/v1/jobs/{card['id']}/likely-first-copy")
        missing = meera.get(f"/api/v1/jobs/{UUID(int=7)}/likely-first-copy")
    assert mine.status_code == 200
    assert (mine.json()["copies"], mine.json()["likely_first"]) == (1, None)
    assert hers.status_code == 404
    assert missing.status_code == 404


def test_n4_likely_first_copy_needs_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get("/api/v1/jobs/0193b0a0-0000-7000-8000-000000000101/likely-first-copy")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
