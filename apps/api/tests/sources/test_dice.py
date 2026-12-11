"""Dice through its official MCP server (CO-SRC-07, CO-SRC-03; book jobs/sources.md 7.5): a board is
one stored search, newest first, 100 a page. Dice answers as a server-sent event and refuses a
request that does not accept one (406). Only the summary comes with a search, so that is the text.
A job that drops out of the newest list closes after 30 days unseen. Fictional jobs only."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.service import job_card
from careeros_api.sources import service
from careeros_api.sources.readers import CHOSEN_READERS, board_url, dice, reader_for_board
from careeros_api.sources.readers.common import BadExtractionError, ReadBudgetSpentError
from tests.sources.test_untrusted_boards import resolver, task_for

pytestmark = pytest.mark.anyio

NOW = datetime(2027, 1, 10, tzinfo=UTC)
SEARCH = "https://mcp.dice.com/mcp?q=python&types=CONTRACTS,THIRD_PARTY&where=Remote"


def row(n: int, **more: Any) -> dict[str, Any]:
    guid = f"0df1b75d-e5b0-491e-a78a-{n:012d}"
    return {
        "id": f"internal{n}",
        "guid": guid,
        "title": f"Python Developer {n}",
        "summary": "Python and AWS. C2C ok. 12 months.",
        "postedDate": "2027-01-09T21:37:46Z",
        "jobLocation": {"displayName": "Dallas, Texas, USA"},
        "detailsPageUrl": f"https://www.dice.com/job-detail/{guid}?utm_source=mcp",
        "salary": "$65 - $70/hr",
        "companyName": "Example Consulting",
        "employmentType": "Contract",
        "workplaceTypes": ["Remote"],
        "isRemote": True,
        "willingToSponsor": False,
    } | more


def answer(rows: list[dict[str, Any]], total_pages: int = 1, error: bool = False) -> bytes:
    result = {
        "content": [{"type": "text", "text": "..."}],
        "structuredContent": {"data": rows, "metadata": {"page": 1, "totalPages": total_pages}},
        "isError": error,
    }
    message = {"jsonrpc": "2.0", "id": 1, "result": result}
    return f"event: message\ndata: {json.dumps(message)}\n\n".encode()


@dataclass
class FakeDice:
    pages: list[list[dict[str, Any]]]
    budget: int = 100
    asked: list[dict[str, Any]] = field(default_factory=list)

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None = None) -> bytes:
        assert (method, url) == ("POST", "https://mcp.dice.com/mcp")
        if len(self.asked) >= self.budget:
            raise ReadBudgetSpentError
        assert body is not None
        self.asked.append(body)
        page = body["params"]["arguments"]["page_number"]
        return answer(self.pages[page - 1], total_pages=len(self.pages))


def test_co_src_07_a_board_is_one_stored_search() -> None:
    assert "dice" in CHOSEN_READERS
    reader, search = reader_for_board("dice", SEARCH)
    assert reader is dice.READER
    assert board_url("dice", search) == SEARCH
    for bad in (
        "https://mcp.dice.com/mcp?types=CONTRACTS",  # no keyword
        "https://mcp.dice.com/mcp?q=python&types=SALARIED",  # not a Dice type
        "https://mcp.dice.com/mcp?q=python&where=Mars",
        "https://evil.example/mcp?q=python",
    ):
        with pytest.raises(ValueError, match="Dice"):
            reader_for_board("dice", bad)


async def test_co_src_07_reads_newest_first_page_by_page_and_asks_exactly_the_search() -> None:
    fake = FakeDice([[row(1), row(2)], [row(3)]])
    got = await dice.read(fake, reader_for_board("dice", SEARCH)[1], frozenset(), NOW)
    assert [job.title for job in got.postings] == [
        "Python Developer 1",
        "Python Developer 2",
        "Python Developer 3",
    ]
    assert got.complete
    first = fake.asked[0]
    assert (first["method"], first["params"]["name"]) == ("tools/call", "search_jobs")
    assert first["params"]["arguments"] == {
        "keyword": "python",
        "employment_types": ["CONTRACTS", "THIRD_PARTY"],
        "workplace_types": ["Remote"],
        "sort": "datePosted",
        "jobs_per_page": 100,
        "page_number": 1,
    }
    assert fake.asked[1]["params"]["arguments"]["page_number"] == 2


async def test_co_src_07_a_job_that_moves_to_the_next_page_mid_read_is_kept_once() -> None:
    """Newest first: a job posted during the read pushes the last one onto the next page."""
    got = await dice.read(
        FakeDice([[row(1), row(2)], [row(2), row(3)]]), "q=python", frozenset(), NOW
    )
    assert [job.title for job in got.postings] == [
        "Python Developer 1",
        "Python Developer 2",
        "Python Developer 3",
    ]


async def test_co_src_07_a_job_has_its_dice_page_summary_and_facts() -> None:
    got = await dice.read(FakeDice([[row(1)]]), "q=python", frozenset(), NOW)
    (job,) = got.postings
    page = "https://www.dice.com/job-detail/0df1b75d-e5b0-491e-a78a-000000000001"
    assert (job.source_job_id, job.url, job.apply_url) == (page.rsplit("/", 1)[1], page, page)
    assert (job.company, job.locations, job.workplace) == (
        "Example Consulting",
        ("Dallas, Texas, USA",),
        "remote",
    )
    assert job.employment == "Contract"
    assert job.text == "Python and AWS. C2C ok. 12 months.\nPay: $65 - $70/hr"
    assert job.posted_at == datetime(2027, 1, 9, 21, 37, 46, tzinfo=UTC)


async def test_co_src_07_odd_rows_are_dropped_and_an_error_answer_is_a_bad_read() -> None:
    odd = [row(2, detailsPageUrl="https://evil.example/job/2"), row(3, guid="12; DROP")]
    got = await dice.read(FakeDice([[row(1), row(4), row(5), *odd]]), "q=python", frozenset(), NOW)
    assert [job.title for job in got.postings] == [
        "Python Developer 1",
        "Python Developer 4",
        "Python Developer 5",
    ]

    async def failing(method: str, url: str, body: dict[str, Any] | None = None) -> bytes:
        return answer([], error=True)

    with pytest.raises(BadExtractionError):
        await dice.read(failing, "q=python", frozenset(), NOW)


async def test_co_src_07_a_spent_budget_is_an_incomplete_read() -> None:
    got = await dice.read(FakeDice([[row(1)], [row(2)]], budget=1), "q=python", frozenset(), NOW)
    assert ([job.title for job in got.postings], got.complete) == (["Python Developer 1"], False)


async def test_co_src_07_the_sync_sends_the_accept_header_dice_needs(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    word = f"zq{uuid7().hex[-10:]}"

    def server(request: httpx2.Request) -> httpx2.Response:
        if "text/event-stream" not in request.headers.get("accept", ""):
            return httpx2.Response(406, json={"error": "Not Acceptable"})
        return httpx2.Response(
            200, content=answer([row(1)]), headers={"content-type": "text/event-stream"}
        )

    board_id = await service.add_board(
        ingest_pool, f"https://mcp.dice.com/mcp?q={word}", "Dice", "normal", "dice"
    )
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(server))
    await service.make_read_board(ingest_pool, http, resolver)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        titles = conn.execute("SELECT title FROM jobs WHERE board_id = %s", (board_id,)).fetchall()
    assert titles == [("Python Developer 1",)]
    assert dice.READER.missing_grace == timedelta(days=30)


async def test_co_src_07_a_dice_job_names_dice_on_its_card() -> None:
    """Credited like Remote OK: the card says where the job came from ("· via Dice")."""
    (raw,) = (await dice.read(FakeDice([[row(1)]]), "q=python", frozenset(), NOW)).postings
    stored = {
        "id": uuid7(),
        "title": raw.title,
        "company_id": None,
        "facts": to_facts(raw),
        "posted_at": raw.posted_at,
        "first_seen_at": NOW,
        "status": "active",
        "apply_url": raw.apply_url,
        "requisition_id": None,
        "source": "dice",
    }
    assert job_card(stored, None, None).via == "Dice"


def test_contract_first_a_dice_search_defaults_to_contract_and_third_party() -> None:
    """Owner, 10 Dec: contract work comes first. A search that names no type reads contract and
    third-party (C2C via a vendor) jobs; a search that names its types keeps them."""
    assert reader_for_board("dice", "https://mcp.dice.com/mcp?q=python")[1] == (
        "q=python&types=CONTRACTS,THIRD_PARTY"
    )
    assert reader_for_board("dice", "https://mcp.dice.com/mcp?q=python&types=FULLTIME")[1] == (
        "q=python&types=FULLTIME"
    )


async def test_contract_first_a_dice_board_is_read_every_2_hours_whatever_its_tier(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    def server(request: httpx2.Request) -> httpx2.Response:
        body = answer([row(1)])
        return httpx2.Response(200, content=body, headers={"content-type": "text/event-stream"})

    word = f"zq{uuid7().hex[-10:]}"
    board_id = await service.add_board(
        ingest_pool, f"https://mcp.dice.com/mcp?q={word}", "Dice", "normal", "dice"
    )
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(server))
    await service.make_read_board(ingest_pool, http, resolver)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        row_ = conn.execute(
            "SELECT next_read_at - last_ok_at FROM boards WHERE id = %s", (board_id,)
        ).fetchone()
    assert row_ is not None
    assert abs(row_[0] - timedelta(hours=2)) < timedelta(minutes=1)  # "normal" alone: 8 hours


async def test_contract_first_a_hot_dice_board_keeps_its_15_minute_interval(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    def server(request: httpx2.Request) -> httpx2.Response:
        body = answer([row(1)])
        return httpx2.Response(200, content=body, headers={"content-type": "text/event-stream"})

    word = f"zq{uuid7().hex[-10:]}"
    board_id = await service.add_board(
        ingest_pool, f"https://mcp.dice.com/mcp?q={word}", "Dice", "hot", "dice"
    )
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(server))
    await service.make_read_board(ingest_pool, http, resolver)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        row_ = conn.execute(
            "SELECT next_read_at - last_ok_at FROM boards WHERE id = %s", (board_id,)
        ).fetchone()
    assert row_ is not None
    assert abs(row_[0] - timedelta(minutes=15)) < timedelta(minutes=1)


def test_contract_first_the_dice_starter_pack_reads_contract_jobs_for_data_titles() -> None:
    rows = json.loads(
        (Path(__file__).parents[4] / "infra/seed/dice-contract-boards.json").read_text()
    )
    searches = [reader_for_board(row["reader"], row["url"])[1] for row in rows]
    assert {row["reader"] for row in rows} == {"dice"}
    assert len(set(searches)) == len(searches) >= 6
    assert all(search.endswith("types=CONTRACTS,THIRD_PARTY") for search in searches)
    assert any("data+engineer" in search for search in searches)


def test_contract_first_a_dice_job_carries_its_contract_type_and_rate_with_how_sure() -> None:
    """Stated in the posting: kept with a quote and 0.9 (Fairly sure). Not stated: unknown, never a
    guess (a bare "55+" is no rate)."""
    stated = to_facts(dice._job(row(1, summary="Spark role. W2 contract, 6 months.")))
    assert stated["tax_terms"]["value"] == ["w2"]
    assert stated["employment_type"]["value"] == "contract"  # Dice's own field: certain
    pay = stated["pay"]
    assert (pay["value"]["min"], pay["value"]["max"], pay["value"]["period"]) == (
        "65",
        "70",
        "hour",
    )
    assert (pay["quote"], pay["confidence"]) == ("$65 - $70/hr", 0.9)
    bare = to_facts(
        dice._job(row(2, summary="Spark role.", salary="55+", employmentType="Third Party"))
    )
    assert (bare["tax_terms"]["value"], bare["pay"]["value"]) == ("unknown", "unknown")
