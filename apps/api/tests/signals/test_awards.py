"""Public contract-award signals (R-070, R-071): one list for everyone, apart from jobs and from
the signals a person notes. Fictional companies only; dates far ahead keep these rows on top."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.signals.awards import Award, store
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio

URL = "/api/v1/signals"


def award(key: str, company: str, on: date, amount: str | None = "250000.00") -> Award:
    return Award(
        key=key,
        company=company,
        summary=f"Department of Examples: cloud support for {company}",
        source_url=f"https://www.usaspending.gov/award/{key}",
        amount_usd=Decimal(amount) if amount else None,
        awarded_on=on,
    )


@contextmanager
def removed_after(admin_db: str, *keys: str) -> Iterator[None]:
    """Award rows are public, so they are taken away again for the other tests."""
    try:
        yield
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM award_signals WHERE award_key = ANY(%s)", (list(keys),))


async def test_r_070_awards_are_one_public_list_newest_first(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    keys = ("CONT_AWD_T1_A", "CONT_AWD_T1_B", "CONT_AWD_T1_C")
    with removed_after(admin_db, *keys):
        await store(
            ingest_pool,
            [
                award(keys[0], "Example Bank Systems", date(2099, 1, 1)),
                award(keys[1], "Lina Cloud", date(2099, 3, 1), "1056442.63"),
                award(keys[2], "Priya Data", date(2099, 2, 1), None),
            ],
        )
        with signed_in_client(fresh_email()) as ravi:
            page = ravi.get(URL, params={"kind": "award", "limit": 2}).json()
            rest = ravi.get(
                URL, params={"kind": "award", "limit": 1, "cursor": page["next_cursor"]}
            ).json()
            mine = ravi.get(URL).json()["items"]
            remove = ravi.delete(f"{URL}/{page['items'][0]['id']}")
        with signed_in_client(fresh_email()) as meera:
            hers = meera.get(URL, params={"kind": "award", "limit": 3}).json()["items"]
    first = page["items"][0]
    assert [s["company"] for s in page["items"]] == ["Lina Cloud", "Priya Data"]
    assert [s["company"] for s in rest["items"]] == ["Example Bank Systems"]
    assert first["kind"] == "award"
    assert first["amount_usd"] == "1056442.63"
    assert first["happened_on"] == "2099-03-01"
    assert first["source_url"] == f"https://www.usaspending.gov/award/{keys[1]}"
    assert page["items"][1]["amount_usd"] is None
    assert [s["company"] for s in hers] == ["Lina Cloud", "Priya Data", "Example Bank Systems"]
    assert mine == []  # never mixed into the signals you noted
    assert remove.status_code == 404  # a public award is nobody's to remove


async def test_r_070_reading_an_award_again_updates_it_in_place(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    key = "CONT_AWD_T2_A"
    with removed_after(admin_db, key):
        await store(ingest_pool, [award(key, "Sam Software", date(2098, 6, 1))])
        await store(ingest_pool, [award(key, "Sam Software", date(2098, 6, 1), "300000.00")])
        with psycopg.connect(admin_db) as conn:
            rows = conn.execute(
                "SELECT amount_usd FROM award_signals WHERE award_key = %s", (key,)
            ).fetchall()
    assert rows == [(Decimal("300000.00"),)]


async def test_r_070_an_award_that_does_not_fit_is_dropped_or_cut(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    keys = ("CONT_AWD_T3_A", "CONT_AWD_T3_B", "CONT_AWD_T3_C", "CONT_AWD_T3_D")
    on = date(2097, 1, 1)
    long = replace(award(keys[0], "E" * 300, on), summary="S" * 600)
    elsewhere = replace(award(keys[1], "Ravi Labs", on), source_url="https://evil.example.com/x")
    plain_http = replace(
        award(keys[2], "Meera Labs", on),
        source_url=f"http://www.usaspending.gov/award/{keys[2]}",
    )
    blank = award(keys[3], "   ", on)
    with removed_after(admin_db, *keys):
        await store(ingest_pool, [long, elsewhere, plain_http, blank])
        with psycopg.connect(admin_db) as conn:
            rows = conn.execute(
                "SELECT award_key, length(company), length(summary) FROM award_signals"
                " WHERE award_key = ANY(%s)",
                (list(keys),),
            ).fetchall()
    assert rows == [(keys[0], 200, 500)]
