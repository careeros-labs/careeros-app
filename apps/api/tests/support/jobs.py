"""Three fictional public jobs on a fresh board, for API tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid7

from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.platform.db import scoped_tx


async def seed(
    ingest_pool: AsyncConnectionPool,
    java_text: str = "Spring Boot. C2C or W2.",
    analyst_text: str = "SQL.",
    java_title: str = "Java Developer",
) -> str:
    """Three public jobs on a fresh board; returns a word only these jobs contain."""
    marker = f"zq{uuid7().hex[-10:]}"
    now = datetime.now(UTC)
    jobs = [
        RawJob(
            source_job_id=f"{marker}-1",
            title=f"{java_title} {marker}",
            url=f"https://jobs.example.com/{marker}/1",
            apply_url=f"https://jobs.example.com/{marker}/1/apply",
            text=java_text,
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
            text=analyst_text,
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
