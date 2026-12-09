"""Job search and detail: filters, paging, facts with proof, private jobs staying private."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

Params = dict[str, str | int | list[str]]


async def seed(ingest_pool: AsyncConnectionPool) -> str:
    """Three public jobs on a fresh board; returns a word only these jobs contain."""
    marker = f"zq{uuid7().hex[-10:]}"
    now = datetime.now(UTC)
    jobs = [
        RawJob(
            source_job_id=f"{marker}-1",
            title=f"Java Developer {marker}",
            url=f"https://jobs.example.com/{marker}/1",
            text="Spring Boot. C2C or W2.",
            locations=("Dallas, TX",),
            workplace="hybrid",
            employment="Contract",
            pay=Pay(Decimal(70), Decimal(85), "USD", "hour", "70-85 USD per-hour-wage"),
            posted_at=now - timedelta(days=10),
        ),
        RawJob(
            source_job_id=f"{marker}-2",
            title=f"React Engineer {marker}",
            url=f"https://jobs.example.com/{marker}/2",
            text="TypeScript.",
            locations=("Remote - United States",),
            employment="Full Time",
            posted_at=now - timedelta(days=2),
        ),
        RawJob(
            source_job_id=f"{marker}-3",
            title=f"Data Analyst {marker}",
            url=f"https://jobs.example.com/{marker}/3",
            text="SQL.",
            posted_at=now - timedelta(hours=3),
        ),
    ]
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company = await repo.ensure_company(conn, f"Example Health {marker}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host)"
            " VALUES (%s, 'lever', %s, 'x') RETURNING id",
            (company, f"https://jobs.lever.co/{marker}"),
        )
        board = await cur.fetchone()
        assert board is not None
        await repo.upsert_postings(conn, (board[0], company, f"lever-{marker}"), jobs, now)
    return marker


def titles(body: dict[str, object]) -> list[str]:
    items = body["items"]
    assert isinstance(items, list)
    return [item["title"].split(" zq")[0] for item in items]


async def test_co_srch_01_search_is_newest_first_with_facts_and_proof(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        body = client.get("/api/v1/jobs/search", params={"q": marker}).json()
    assert titles(body) == ["Data Analyst", "React Engineer", "Java Developer"]
    assert body["approx_total"] == 3
    java = body["items"][2]
    assert java["workplace"] == "hybrid"
    assert java["employment_type"]["value"] == ["contract"]
    assert java["employment_type"]["quote"] == "Contract"
    assert java["pay"]["min"] == {"amount": "70", "currency": "USD", "period": "hour"}
    assert java["tax_terms"] == {
        "value": ["c2c", "w2"],
        "quote": "C2C or W2.",
        "source": "rules",
        "confidence": 0.9,
    }
    assert body["items"][0]["workplace"] is None
    assert body["items"][0]["closed"] is False


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"workplace": "remote"}, ["React Engineer"]),
        ({"workplace": ["remote", "hybrid"]}, ["React Engineer", "Java Developer"]),
        ({"employment_type": "contract"}, ["Java Developer"]),
        ({"location": "dallas"}, ["Java Developer"]),
        ({"posted_within": 3}, ["Data Analyst", "React Engineer"]),
        ({"tax_terms": "c2c"}, ["Java Developer"]),
        ({"tax_terms": "1099"}, []),
    ],
)
async def test_co_srch_02_filters(
    ingest_pool: AsyncConnectionPool, world: World, params: Params, expected: list[str]
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        body = client.get("/api/v1/jobs/search", params={"q": marker, **params}).json()
    assert titles(body) == expected


async def test_co_srch_01_pages_with_a_cursor(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    seen: list[str] = []
    with signed_in_client("ravi@example.com") as client:
        params: Params = {"q": marker, "limit": 2}
        while True:
            body = client.get("/api/v1/jobs/search", params=params).json()
            seen += titles(body)
            if body["next_cursor"] is None:
                break
            params["cursor"] = body["next_cursor"]
        broken = client.get("/api/v1/jobs/search", params={"cursor": "not-a-cursor"})
    assert seen == ["Data Analyst", "React Engineer", "Java Developer"]
    assert broken.status_code == 422
    assert broken.json()["error"]["code"] == "validation_failed"


async def test_co_srch_02_unknown_filter_values_are_refused(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.get("/api/v1/jobs/search", params={"posted_within": 5})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


async def test_co_tax_01_job_detail_has_text_source_and_days_open(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job_id = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][2]["id"]
        detail = client.get(f"/api/v1/jobs/{job_id}").json()
        missing = client.get(f"/api/v1/jobs/{uuid7()}")
    assert detail["description"] == "Spring Boot. C2C or W2."
    assert detail["source"]["url"].endswith("/1")
    assert detail["activity"]["days_open"] == 10
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


async def test_h7_another_workspaces_private_job_is_never_shown(
    world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, owner_workspace_id)"
            " VALUES ('paste', %s, 'https://x.example', %s, 't', '{}', '\\x00', now(), now(), %s)"
            " RETURNING id",
            (marker, f"Pasted {marker}", world.meera.workspace_id),
        ).fetchone()
    assert row is not None
    private_id: UUID = row[0]
    with signed_in_client("ravi@example.com") as client:
        assert client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"] == []
        assert client.get(f"/api/v1/jobs/{private_id}").status_code == 404
    with signed_in_client("meera@example.com") as client:
        assert titles(client.get("/api/v1/jobs/search", params={"q": marker}).json()) == ["Pasted"]
        assert client.get(f"/api/v1/jobs/{private_id}").status_code == 200


async def test_co_srch_01_percent_and_underscore_are_plain_characters(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        percent = client.get("/api/v1/jobs/search", params={"q": f"{marker}%"}).json()
        underscore = client.get("/api/v1/jobs/search", params={"q": f"{marker[:3]}_{marker[4:]}"})
    assert percent["items"] == []
    assert underscore.json()["items"] == []
