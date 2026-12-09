"""Apply at the source: a job from an agency or a captured page points to the same opening on the
employer's own board, with the proof, or to a possible match with its evidence. Never a guess.
Fictional data only."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.apply_source.repo import MAX_CANDIDATES
from careeros_api.apply_source.service import apply_link, key_evidence
from careeros_api.jobs import repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio


def mark() -> str:
    return uuid7().hex[-8:]


async def board_jobs(
    pool: AsyncConnectionPool, company: str, reader: str, jobs: list[dict[str, Any]]
) -> None:
    """Public jobs on `company`'s own board (each dict: id, title, text, more RawJob fields)."""
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        company_id = await repo.ensure_company(conn, company)
        slug = company.replace(" ", "").lower()
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host) VALUES (%s, %s, %s, 'x')"
            " RETURNING id",
            (company_id, reader, f"https://jobs.example.com/{slug}"),
        )
        board = await cur.fetchone()
        assert board is not None
        raw = [
            RawJob(
                source_job_id=f"{slug}-{job['id']}",
                title=job["title"],
                url=f"https://jobs.example.com/{slug}/{job['id']}",
                text=job["text"],
                apply_url=f"https://jobs.example.com/{slug}/{job['id']}/apply",
                locations=tuple(job.get("locations", ())),
                workplace=job.get("workplace"),
            )
            for job in jobs
        ]
        await repo.upsert_postings(conn, (board[0], company_id, reader), raw, datetime.now(UTC))


def find(client: TestClient, q: str) -> dict[str, str]:
    """title -> id, by search."""
    items = client.get("/api/v1/jobs/search", params={"q": q, "limit": 50}).json()["items"]
    return {f"{i['title']} @ {(i['company'] or {}).get('name')}": i["id"] for i in items}


def detail(client: TestClient, job_id: str) -> Any:
    response = client.get(f"/api/v1/jobs/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()["apply_at_source"]


def capture(client: TestClient, posting: dict[str, str]) -> str:
    url = f"https://board.example.net/view/{uuid7().hex}"
    response = client.post("/api/v1/jobs/capture", json={"url": url, "posting": posting})
    assert response.status_code == 201, response.text
    job_id: str = response.json()["id"]
    return job_id


async def test_an_agency_copy_of_the_same_opening_points_to_the_employer(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    m = mark()
    employer, agency = f"Zebra Park {m}", f"Apex Staffing {m}"
    text = f"Build pipelines. Req ID: ZP-1{m}."
    await board_jobs(
        ingest_pool, employer, "lever", [{"id": "e1", "title": f"Data Eng {m}", "text": text}]
    )
    await board_jobs(
        ingest_pool,
        agency,
        "greenhouse",
        [{"id": "a1", "title": f"Data Eng {m}", "text": f"End client: {employer}. {text}"}],
    )
    with signed_in_client("ravi@example.com") as client:
        ids = find(client, f"Data Eng {m}")
        source = detail(client, ids[f"Data Eng {m} @ {agency}"])
        own = detail(client, ids[f"Data Eng {m} @ {employer}"])
    assert source["match"] == "same_opening"
    assert source["job_id"] == ids[f"Data Eng {m} @ {employer}"]
    assert source["company"] == employer
    assert source["apply_url"].endswith("/e1/apply")
    assert source["evidence"] == [f"Both postings give requisition ID ZP-1{m.upper()}."]
    assert own is None  # the employer's own posting is the source already


async def test_a_captured_page_finds_a_possible_match_with_its_evidence(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    m = mark()
    employer = f"Zebra Park {m}"
    await board_jobs(
        ingest_pool,
        employer,
        "lever",
        [{"id": "q1", "title": f"QA Lead {m}", "text": "Test things.", "workplace": "remote"}],
    )
    with signed_in_client("ravi@example.com") as client:
        same = capture(
            client,
            {
                "title": f"QA  lead {m}!",
                "company": f"{employer}, Inc.",
                "location": "Remote",
                "description": "Fully remote role testing things.",
            },
        )
        other_title = capture(
            client,
            {"title": f"QA Manager {m}", "company": employer, "description": "Fully remote."},
        )
        found = detail(client, same)
        none = detail(client, other_title)
    assert found["match"] == "possibly_same"
    assert found["company"] == employer
    assert found["evidence"] == [
        f"Same company: {employer}",
        f"Same title: QA Lead {m}",
        "Both are remote",
    ]
    assert none is None


async def test_a_captured_page_with_the_same_requisition_id_is_the_same_opening(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    m = mark()
    employer = f"Zebra Park {m}"
    text = f"Req ID: ZQ-7{m}. Build things."
    await board_jobs(
        ingest_pool, employer, "lever", [{"id": "r1", "title": f"Builder {m}", "text": text}]
    )
    with signed_in_client("ravi@example.com") as client:
        job = capture(
            client,
            {"title": f"Senior Builder {m}", "company": employer, "description": text},
        )
        found = detail(client, job)
    assert found["match"] == "same_opening"
    assert found["evidence"] == [f"Both postings give requisition ID ZQ-7{m.upper()}."]


async def test_two_possible_matches_are_no_match(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    m = mark()
    employer = f"Zebra Park {m}"
    jobs = [
        {"id": f"d{n}", "title": f"Analyst {m}", "text": "Analyse.", "locations": ["Austin, TX"]}
        for n in (1, 2)
    ]
    await board_jobs(ingest_pool, employer, "lever", jobs)
    with signed_in_client("ravi@example.com") as client:
        job = capture(
            client,
            {
                "title": f"Analyst {m}",
                "company": employer,
                "location": "Austin, TX",
                "description": "Analyse.",
            },
        )
        assert detail(client, job) is None


def test_key_evidence_says_why_in_plain_words() -> None:
    assert key_evidence("req zebra park ZP-1") == "Both postings give requisition ID ZP-1."
    assert key_evidence("post lever:zebra:123") == "Both postings point to the same Lever posting."
    assert key_evidence("url zebra park jobs.example.com/zebra/1") == (
        "Both postings link to the same page: jobs.example.com/zebra/1"
    )


async def test_another_persons_captured_page_is_never_offered(world: World) -> None:
    m = mark()
    page = {"title": f"Lead {m}", "company": f"Zebra Park {m}", "location": "Remote"}
    with signed_in_client("meera@example.com") as meera:
        capture(meera, page | {"description": "Remote work."})
    with signed_in_client("ravi@example.com") as ravi:
        assert detail(ravi, capture(ravi, page | {"description": "Remote work."})) is None


async def test_too_many_look_alike_companies_is_unsure_so_no_match(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    """One true posting first, then more decoys than are read (their names contain the name),
    then a second true posting: the second must still stop a guess."""
    m = mark()
    employer = f"Zebra Park {m}"
    job = {"id": "x", "title": f"Planner {m}", "text": "Plan.", "workplace": "remote"}
    await board_jobs(ingest_pool, employer, "lever", [job | {"id": "x1"}])
    for n in range(MAX_CANDIDATES + 1):
        await board_jobs(ingest_pool, f"{employer} Holdings {n}", "lever", [job])
    await board_jobs(ingest_pool, f"{employer} Inc", "ashby", [job | {"id": "x2"}])
    with signed_in_client("ravi@example.com") as client:
        page = {"title": f"Planner {m}", "company": employer, "location": "Remote"}
        assert detail(client, capture(client, page | {"description": "Remote."})) is None


def test_the_apply_link_is_https_only() -> None:
    assert apply_link(
        {"apply_url": "http://jobs.example.com/a", "url": "https://jobs.example.com/p"}
    ) == ("https://jobs.example.com/p")
    assert apply_link({"apply_url": "https://jobs.example.com/a", "url": None}) == (
        "https://jobs.example.com/a"
    )
    assert apply_link({"apply_url": "http://jobs.example.com/a", "url": "http://x.example"}) == ""
    assert apply_link({"apply_url": "javascript:alert(1)", "url": None}) == ""
