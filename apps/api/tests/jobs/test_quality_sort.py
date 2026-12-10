"""Quality sort (CO-ING-06): search can list jobs best quality first. The SQL keeps its own copy of
the rules in jobs/quality_score.py, so these tests check on many generated jobs that the SQL score
equals the Python score for every job, and that paging gives each job once, in order."""

import json
import random
from datetime import UTC, datetime
from typing import Any, get_args
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.repo import JobFilters
from careeros_api.jobs.schemas import QualityPart, RawJob
from careeros_api.jobs.service import job_card
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

N = 48


def _flag(code: str, level: str) -> dict[str, str]:
    return {"code": code, "level": level, "reason": "A sign.", "quote": "the words"}


FLAGS = [
    _flag("asks_fee", "high"),
    _flag("chat_app", "high"),
    _flag("early_id_request", "check"),
    _flag("sender_mismatch", "check"),
    _flag("ghost_evergreen", "check"),
    _flag("a_code_from_a_newer_version", "high"),  # left out by both, never an error
    _flag("asks_fee", "medium"),  # an unknown level, left out too
]
PAYS = [
    None,
    {"value": "unknown"},
    {"value": {"min": "70", "max": None, "currency": "USD", "period": "hour"}, "quote": "$70"},
    {"value": {"min": None, "max": "140000", "currency": "USD", "period": "year"}, "quote": "x"},
    {"value": {"min": None, "max": None, "currency": "USD", "period": "hour"}, "quote": "x"},
    {"value": {"min": "0", "max": 0, "currency": "USD", "period": "hour"}, "quote": "x"},
]
PLACES: list[dict[str, Any] | None] = [
    None,
    {"value": ["Austin, TX"]},
    {"value": []},
    {"value": "unknown"},
]
WORKPLACES = [None, {"value": "remote"}, {"value": "unknown"}, {"value": "on_the_moon"}]
KINDS = [
    "employer",
    "staffing_agency",
    "prime_vendor",
    "implementation_partner",
    "consulting",
    "unknown",
]
# Day counts near each limit; the extra 12 hours keep a job off a day boundary while tests run.
DAYS = [0, 10, 30, 31, 45, 60, 61, 90]


async def many_jobs(
    ingest_pool: AsyncConnectionPool, admin_db: str, mailed_to: tuple[Any, Any] | None = None
) -> str:
    """N public jobs with every kind of fact, mixed by a fixed seed; returns their marker word.
    With `mailed_to` (user, workspace), three of them also came by a vendor's mail to that person
    (CO-FIX-02): a prime vendor's, a staffing agency's, and one whose company is not known."""
    marker = f"zq{uuid7().hex[-10:]}"
    now = datetime.now(UTC)
    jobs = [
        RawJob(
            source_job_id=f"{marker}-{i}",
            title=f"Engineer {i} {marker}",
            url=f"https://jobs.example.com/{marker}/{i}",
            text="placeholder",
            posted_at=now,
        )
        for i in range(N)
    ]
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company = await repo.ensure_company(conn, f"Example Works {marker}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host)"
            " VALUES (%s, 'lever', %s, 'x') RETURNING id",
            (company, f"https://jobs.lever.co/{marker}"),
        )
        board = await cur.fetchone()
        assert board is not None
        await repo.upsert_postings(conn, (board[0], company, f"lever-{marker}"), jobs, now)
    rng = random.Random(6)  # noqa: S311 - a fixed seed for repeatable mixed jobs, not secrets
    with psycopg.connect(admin_db, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT id, requisition_id FROM jobs WHERE title LIKE %s ORDER BY first_seen_at, id",
            (f"%{marker}",),
        ).fetchall()
        assert len(rows) == N
        shared = rows[0][1]
        for i, (job_id, requisition_id) in enumerate(rows):
            facts: dict[str, Any] = {
                "quality_flags": rng.sample(FLAGS, rng.randint(0, 3)),
                "pay": rng.choice(PAYS),
                "location": rng.choice(PLACES),
                "workplace": rng.choice(WORKPLACES),
                "poster_kind": {"value": rng.choice(KINDS)},
            }
            words = rng.choice([0, 5, 79, 80, 120])
            text = "".join(f"w{n}{rng.choice([' ', '  ', '\n', '\t'])}" for n in range(words))
            conn.execute(
                "UPDATE job_facts SET facts = (facts - %s::text[]) || %s::jsonb WHERE job_id = %s",
                (
                    list(facts),
                    json.dumps({k: v for k, v in facts.items() if v is not None}),
                    job_id,
                ),
            )
            conn.execute(
                "UPDATE jobs SET raw_text = %s, posted_at = CASE WHEN %s THEN NULL"
                " ELSE now() - make_interval(days => %s, hours => 12) END,"
                " first_seen_at = now() - make_interval(days => %s, hours => 12),"
                " company_id = CASE WHEN %s THEN NULL ELSE company_id END,"
                " requisition_id = CASE WHEN %s THEN NULL WHEN %s THEN %s"
                " ELSE requisition_id END WHERE id = %s",
                (
                    text,
                    rng.random() < 0.2,
                    rng.choice(DAYS),
                    rng.choice(DAYS),
                    rng.random() < 0.1,
                    rng.random() < 0.15,
                    i < 5,  # five copies of one opening
                    shared,
                    job_id,
                ),
            )
            conn.execute(
                "UPDATE requisitions SET repost_count = %s,"
                " first_seen_at = now() - make_interval(days => %s, hours => 12) WHERE id = %s",
                (rng.choice([0, 1, 2, 3, 5]), rng.choice(DAYS), requisition_id),
            )
        if mailed_to is not None:
            user_id, workspace_id = mailed_to
            for (job_id, _), kind, known in zip(
                rows[5:8],
                ("prime_vendor", "staffing_agency", "prime_vendor"),
                (True, True, False),
                strict=True,
            ):
                conn.execute(
                    "UPDATE job_facts SET facts = facts || %s::jsonb WHERE job_id = %s",
                    (json.dumps({"poster_kind": {"value": kind}}), job_id),
                )
                conn.execute(
                    "UPDATE jobs SET company_id = CASE WHEN %s THEN %s ELSE NULL END WHERE id = %s",
                    (known, company, job_id),
                )
                conn.execute(
                    "INSERT INTO mail_job_sources (job_id, provider_id, workspace_id, user_id,"
                    " kind, sender_name, sender_email, arrived_at)"
                    " VALUES (%s, %s, %s, %s, 'vendor_requirement', 'Lina Park',"
                    " 'lina@vendor.example', now())",
                    (job_id, f"m-{uuid7().hex[-12:]}", workspace_id, user_id),
                )
    return marker


async def test_co_ing_06_the_sql_score_equals_the_python_score_for_every_job(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    # A person of its own: mail jobs on a shared fixture person would change other tests' counts.
    with psycopg.connect(admin_db, autocommit=True) as conn:
        space = conn.execute(
            "INSERT INTO workspaces (kind, name) VALUES ('personal', 'Sort') RETURNING id"
        ).fetchone()
        user = conn.execute(
            "INSERT INTO users (email, name) VALUES (%s, 'Sort') RETURNING id",
            (f"sort.{uuid7().hex}@example.com",),
        ).fetchone()
        assert space is not None
        assert user is not None
        conn.execute(
            "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'owner')",
            (space[0], user[0]),
        )
    marker = await many_jobs(ingest_pool, admin_db, mailed_to=(user[0], space[0]))
    try:
        async with scoped_tx(app_pool, user_id=user[0], workspace_id=space[0]) as conn:
            rows, total = await repo.search_jobs(
                conn, JobFilters(q=marker), None, N, sort="quality"
            )
    finally:
        # The mail tests count every mail_job_sources row in the shared database.
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM mail_job_sources WHERE workspace_id = %s", (space[0],))
    assert total == len(rows) == N
    cards = [job_card(row, None, None) for row in rows]
    sql = [row["quality_score"] for row in rows]
    assert sql == [card.quality.score for card in cards if card.quality]
    assert sql == sorted(sql, reverse=True)
    assert len(set(sql)) > 8  # the jobs are really mixed
    # The stored word count (a generated column, so never stale) counts words as str.split() does.
    assert [row["description_words"] for row in rows] == [
        len(row["raw_text"].split()) for row in rows
    ]
    # Every rule took points from some job, so the test reaches each branch of the SQL copy.
    took = {p.code for card in cards if card.quality for p in card.quality.parts if p.points}
    assert took == set(get_args(QualityPart))
    # The vendor-mail branch is reached too: two by mail, one prime vendor's (CO-FIX-02).
    reasons = {p.reason for card in cards if card.quality for p in card.quality.parts}
    assert any(r.startswith("Sent by a vendor by mail") for r in reasons)
    assert sum(bool(card.from_mail) for card in cards) == 3


def pages(client: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cursor = None
    while True:
        answer = client.get(
            "/api/v1/jobs/search", params={**params, **({"cursor": cursor} if cursor else {})}
        )
        assert answer.status_code == 200, answer.text
        items += answer.json()["items"]
        cursor = answer.json()["next_cursor"]
        if cursor is None:
            return items


def when(item: dict[str, Any]) -> str:
    return str(item["posted_at"] or item["first_seen_at"])


async def test_co_ing_06_quality_sort_pages_each_job_once_best_first(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    marker = await many_jobs(ingest_pool, admin_db)
    with signed_in_client("ravi@example.com") as client:
        best = pages(client, {"q": marker, "sort": "quality", "limit": 7})
        newest = pages(client, {"q": marker, "limit": 7})
        default_cursor = client.get("/api/v1/jobs/search", params={"q": marker, "limit": 1}).json()[
            "next_cursor"
        ]
        mixed = client.get(
            "/api/v1/jobs/search", params={"q": marker, "sort": "quality", "cursor": default_cursor}
        )
    assert len({item["id"] for item in best}) == len(best) == N
    keys = [(item["quality"]["score"], when(item), item["id"]) for item in best]
    assert keys == sorted(keys, reverse=True)
    # The default order is unchanged: newest first.
    assert [when(item) for item in newest] == sorted((when(item) for item in newest), reverse=True)
    assert {item["id"] for item in newest} == {item["id"] for item in best}
    # A newest-first page link does not carry a score, so the quality sort refuses it.
    assert mixed.status_code == 422
    assert mixed.json()["error"]["code"] == "validation_failed"
