"""CO-SRCH-01: filters for years of experience, education, clearance, who posted and the place
(city / state / country). A job whose fact is unknown stays unless the person ticks hide_unknown.
Fictional companies and jobs."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio
SEARCH = "/api/v1/jobs/search"
# name -> (text, places)
JOBS: dict[str, tuple[str, tuple[str, ...]]] = {
    "austin": (
        "Required: 2 years of experience. Bachelor's degree required.",
        ("Austin, TX, United States",),
    ),
    "dallas": (
        "Required: 8+ years of experience. Master's degree required. Secret clearance required.",
        ("Dallas, Texas",),
    ),
    "berlin": ("Build things.", ("Berlin, Germany",)),
    "nowhere": ("We are a staffing agency hiring for a client.", ()),
}


async def jobs(ingest_pool: AsyncConnectionPool) -> str:
    marker = f"zr{uuid7().hex[-10:]}"
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await repo.ensure_company(conn, f"Example Bank {marker}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host)"
            " VALUES (%s, 'lever', %s, 'x') RETURNING id",
            (company_id, f"https://jobs.lever.co/{marker}"),
        )
        board = await cur.fetchone()
        assert board is not None
        raw = [
            RawJob(
                source_job_id=f"{marker}-{name}",
                title=f"{marker} Keeper {name}",
                url=f"https://jobs.example.com/{marker}/{name}",
                apply_url=f"https://jobs.example.com/{marker}/{name}/apply",
                text=f"{marker}. {text}",
                locations=places,
            )
            for name, (text, places) in JOBS.items()
        ]
        await repo.upsert_postings(
            conn, (board[0], company_id, f"lever-{marker}"), raw, datetime.now(UTC)
        )
    return marker


def names(client: TestClient, marker: str, **filters: Any) -> list[str]:
    reply = client.get(SEARCH, params={"q": marker, "limit": 50, **filters})
    assert reply.status_code == 200, reply.text
    return sorted(item["title"].split()[-1] for item in reply.json()["items"])


async def test_co_srch_01_years_and_education_keep_unknown_unless_hidden(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await jobs(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        assert names(client, marker, max_years=3) == ["austin", "berlin", "nowhere"]
        assert names(client, marker, max_years=3, hide_unknown=True) == ["austin"]
        assert names(client, marker, max_years=10) == ["austin", "berlin", "dallas", "nowhere"]
        assert names(client, marker, max_education="bachelor") == ["austin", "berlin", "nowhere"]
        assert names(client, marker, max_education="bachelor", hide_unknown=True) == ["austin"]
        assert names(client, marker, max_education="master", hide_unknown=True) == [
            "austin",
            "dallas",
        ]


async def test_co_srch_01_clearance_and_company_kind(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await jobs(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        assert names(client, marker, no_clearance=True) == ["austin", "berlin", "nowhere"]
        assert names(client, marker, company_kind="staffing_agency") == ["nowhere"]
        assert names(client, marker, company_kind="employer") == ["austin", "berlin", "dallas"]


async def test_co_srch_01_place_city_state_country(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await jobs(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        assert names(client, marker, city="Austin") == ["austin", "nowhere"]
        assert names(client, marker, city="Austin", hide_unknown=True) == ["austin"]
        assert names(client, marker, state="TX", hide_unknown=True) == ["austin", "dallas"]
        assert names(client, marker, state="texas", hide_unknown=True) == ["austin", "dallas"]
        assert names(client, marker, country="Germany", hide_unknown=True) == ["berlin"]
        assert names(client, marker, country="US", hide_unknown=True) == ["austin"]
        assert client.get(SEARCH, params={"state": "T%"}).status_code == 422
