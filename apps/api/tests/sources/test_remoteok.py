"""Remote OK's public API (CO-SRC-03): one GET of its newest remote jobs from many employers. Its
terms ask for a link back, so the job link and Apply are its Remote OK page. The list holds only a
few days, so a job that drops out closes only after 30 days unseen. The owner's rule (10 Dec):
show these jobs, never send their text to the AI. Fictional jobs only."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import Pay
from careeros_api.jobs.service import job_card
from careeros_api.sources import service
from careeros_api.sources.readers import CHOSEN_READERS, board_url, reader_for_board, remoteok
from careeros_api.sources.readers.common import BadExtractionError
from tests.sources.test_untrusted_boards import resolver, task_for, web

pytestmark = pytest.mark.anyio

LEGAL = {"last_updated": 1796841616, "legal": "API Terms of Service: link back to Remote OK."}


def job(n: int, **more: Any) -> dict[str, Any]:
    page = f"https://remoteOK.com/remote-jobs/remote-data-engineer-example-bank-{n}"
    return {
        "slug": f"remote-data-engineer-example-bank-{n}",
        "id": str(1_100_000 + n),
        "epoch": "1796841616",
        "date": "2026-12-09T18:40:16+00:00",
        "company": "Example Bank",
        "position": f"Data Engineer {n}",
        "tags": ["python", "sql"],
        "description": "<p>Python and SQL. C2C ok.</p>",
        "location": "US Only",
        "salary_min": 120000,
        "salary_max": 140000,
        "apply_url": page,
        "url": page,
    } | more


def body(*rows: dict[str, Any]) -> bytes:
    return json.dumps([LEGAL, *rows]).encode()


def test_co_src_03_each_job_links_back_to_its_remote_ok_page() -> None:
    (found,) = remoteok.parse(body(job(1)), "")
    page = "https://remoteOK.com/remote-jobs/remote-data-engineer-example-bank-1"
    assert (found.source_job_id, found.title, found.company) == (
        "1100001",
        "Data Engineer 1",
        "Example Bank",
    )
    assert (found.url, found.apply_url) == (page, page)
    assert (found.text, found.locations, found.workplace) == (
        "Python and SQL. C2C ok.",
        ("US Only",),
        "remote",
    )
    assert found.pay == Pay(
        Decimal(120000), Decimal(140000), "USD", "year", "120000 140000 USD year"
    )
    assert found.posted_at == datetime.fromtimestamp(1796841616, UTC)


@pytest.mark.parametrize(
    "row",
    [
        job(2, url="https://evil.example/remote-jobs/2"),  # a link off Remote OK is not trusted
        job(3, id="12; DROP"),
        job(4, id=None),
    ],
)
def test_co_src_03_a_job_without_a_plain_id_or_remote_ok_link_is_dropped(
    row: dict[str, Any],
) -> None:
    assert remoteok.parse(body(job(1), row), "") == remoteok.parse(body(job(1)), "")


def test_co_src_03_no_pay_or_zero_pay_is_no_pay() -> None:
    (found,) = remoteok.parse(body(job(1, salary_min=0, salary_max=0)), "")
    assert found.pay is None


def test_co_src_03_an_answer_that_is_not_a_list_is_a_bad_read() -> None:
    with pytest.raises(BadExtractionError):
        remoteok.parse(b'{"legal": "x"}', "")


def test_co_src_03_a_board_is_the_whole_feed_or_one_tag() -> None:
    assert "remoteok" in CHOSEN_READERS
    assert reader_for_board("remoteok", "https://remoteok.com/api") == (remoteok.READER, "")
    assert reader_for_board("remoteok", "https://remoteok.com/api?tag=python")[1] == "python"
    assert board_url("remoteok", "python") == "https://remoteok.com/api?tag=python"
    for bad in (
        "https://remoteok.com/jobs",
        "http://remoteok.com/api",
        "https://remoteok.com/api?tag=a b",
    ):
        with pytest.raises(ValueError, match="Remote OK"):
            reader_for_board("remoteok", bad)


async def test_co_src_03_a_job_that_drops_out_closes_only_after_30_days_unseen(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    tag = f"zq{uuid7().hex[-10:]}"
    board_id = await service.add_board(
        ingest_pool, f"https://remoteok.com/api?tag={tag}", "Remote OK", "normal", "remoteok"
    )
    read = service.make_read_board
    both, one = body(job(1), job(2)), body(job(1))
    for answer in (both, one, one):  # two full misses: a company board would close it here
        await read(ingest_pool, web(answer), resolver)(task_for(board_id))
    with psycopg.connect(admin_db, autocommit=True) as conn:
        open_now: dict[str, str] = dict(
            conn.execute("SELECT source_job_id, status FROM jobs WHERE board_id = %s", (board_id,))
        )
        conn.execute(
            "UPDATE jobs SET last_seen_at = now() - interval '31 days'"
            " WHERE board_id = %s AND source_job_id = '1100002'",
            (board_id,),
        )
    await read(ingest_pool, web(one), resolver)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        later: dict[str, str] = dict(
            conn.execute("SELECT source_job_id, status FROM jobs WHERE board_id = %s", (board_id,))
        )
    assert open_now == {"1100001": "active", "1100002": "active"}
    assert later == {"1100001": "active", "1100002": "expired"}
    assert remoteok.READER.missing_grace == timedelta(days=30)


def test_co_src_03_a_remote_ok_job_names_remote_ok_on_its_card() -> None:
    """Remote OK's terms: name it as the source, not only link to it."""
    (raw,) = remoteok.parse(body(job(1)), "")
    row = {
        "id": uuid7(),
        "title": raw.title,
        "company_id": None,
        "facts": to_facts(raw),
        "posted_at": raw.posted_at,
        "first_seen_at": datetime.now(UTC),
        "status": "active",
        "apply_url": raw.apply_url,
        "requisition_id": None,
    }
    assert job_card(row | {"source": "remoteok"}, None, None).via == "Remote OK"
    assert job_card(row | {"source": "lever"}, None, None).via is None
