"""Breezy HR job boards (<company>.breezy.hr): one list answer, then the job pages we have not
stored, read for their schema.org JobPosting. Answers are untrusted; fixtures are fictional."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest

from careeros_api.platform.errors import PayloadTooLargeError, UrlNotAllowedError
from careeros_api.platform.net.fetch import OffSiteRedirectError
from careeros_api.sources.readers import READERS, BadExtractionError, board_url, parse_board_url
from careeros_api.sources.readers.common import BoardReadError, ReadBudgetSpentError

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 10, 15, 30, tzinfo=UTC)
LIST = "https://kestrel.breezy.hr/json"
PAGE = "https://kestrel.breezy.hr/p/"
JOB_PAGE = (FIXTURES / "breezy_job.html").read_bytes()


class FakeSite:
    """Answers by address: bytes = 200, an int = that status, an error is raised; else 404."""

    def __init__(self, answers: dict[str, bytes | int | Exception]) -> None:
        self.answers = answers
        self.asked: list[str] = []

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None) -> bytes:
        self.asked.append(url)
        answer = self.answers.get(url, 404)
        if isinstance(answer, int):
            raise BoardReadError(f"http_{answer}")
        if isinstance(answer, Exception):
            raise answer
        return answer


def listing() -> bytes:
    return (FIXTURES / "breezy_jobs.json").read_bytes()


async def read(fake: FakeSite, known: frozenset[str] = frozenset()):  # type: ignore[no-untyped-def]
    reader = READERS["breezy"]
    assert reader.paged is not None
    return await reader.paged(fake, "kestrel", known, NOW)


@pytest.mark.parametrize(
    "url",
    [
        "https://kestrel.breezy.hr",
        "https://kestrel.breezy.hr/",
        "https://kestrel.breezy.hr/p/aa11bb22cc33-data-engineer",
    ],
)
def test_c3_a_breezy_link_becomes_its_board(url: str) -> None:
    reader, slug = parse_board_url(url)
    assert (reader.name, slug) == ("breezy", "kestrel")
    assert board_url("breezy", slug) == "https://kestrel.breezy.hr"
    assert reader.api_url(slug) == LIST


@pytest.mark.parametrize(
    "url", ["https://breezy.hr/", "https://www.breezy.hr/", "https://app.breezy.hr/"]
)
def test_breezy_own_sites_are_no_company(url: str) -> None:
    with pytest.raises(ValueError, match="board link"):
        parse_board_url(url)


async def test_c3_new_jobs_are_read_from_their_pages_and_stored_ones_only_seen() -> None:
    fake = FakeSite(
        {
            LIST: listing(),
            f"{PAGE}aa11bb22cc33-data-engineer": JOB_PAGE,
            f"{PAGE}dd44ee55ff66-support-analyst": b"<html><p>No posting here</p></html>",
        }
    )
    got = await read(fake, known=frozenset({"0011aa22bb33"}))
    assert got.seen_ids == ("0011aa22bb33",)
    assert got.complete is True
    # The stored job's page is never asked for; new ones newest first.
    assert fake.asked == [
        LIST,
        f"{PAGE}aa11bb22cc33-data-engineer",
        f"{PAGE}dd44ee55ff66-support-analyst",
    ]
    data, support = got.postings
    assert data.source_job_id == "aa11bb22cc33"
    assert data.url == f"{PAGE}aa11bb22cc33-data-engineer"
    assert "This is a W2 contract, 6 months." in data.text
    assert data.locations == ("Austin, TX",)
    assert data.employment == "Contract"
    assert data.posted_at == datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    assert data.workplace is None
    # A page without a posting keeps the job, with no text, to be asked for again.
    assert support.text == ""
    assert (support.workplace, support.workplace_quote) == ("Remote", None)


async def test_a_closed_job_page_drops_the_job_and_a_broken_one_keeps_it_textless() -> None:
    fake = FakeSite(
        {
            LIST: listing(),
            f"{PAGE}aa11bb22cc33-data-engineer": 404,
            f"{PAGE}dd44ee55ff66-support-analyst": httpx2.ConnectError("reset"),
            f"{PAGE}0011aa22bb33-old-role": 500,
        }
    )
    got = await read(fake)
    assert [(job.source_job_id, job.text) for job in got.postings] == [
        ("dd44ee55ff66", ""),
        ("0011aa22bb33", ""),
    ]


@pytest.mark.parametrize(
    "error", [OffSiteRedirectError(), UrlNotAllowedError(), PayloadTooLargeError(limit=5)]
)
async def test_one_job_page_refused_by_the_safe_fetcher_skips_only_that_job(
    error: Exception,
) -> None:
    fake = FakeSite(
        {
            LIST: listing(),
            f"{PAGE}aa11bb22cc33-data-engineer": error,
            f"{PAGE}dd44ee55ff66-support-analyst": JOB_PAGE,
            f"{PAGE}0011aa22bb33-old-role": JOB_PAGE,
        }
    )
    got = await read(fake)
    assert [(job.source_job_id, bool(job.text)) for job in got.postings] == [
        ("aa11bb22cc33", False),
        ("dd44ee55ff66", True),
        ("0011aa22bb33", True),
    ]


async def test_a_spent_budget_keeps_the_rest_textless_for_the_next_read() -> None:
    fake = FakeSite(
        {
            LIST: listing(),
            f"{PAGE}aa11bb22cc33-data-engineer": JOB_PAGE,
            f"{PAGE}dd44ee55ff66-support-analyst": ReadBudgetSpentError(),
        }
    )
    got = await read(fake)
    assert [bool(job.text) for job in got.postings] == [True, False, False]
    assert got.complete is True
    assert got.waiting


async def test_a_budget_spent_before_any_text_does_not_hurry_back() -> None:
    fake = FakeSite({LIST: listing(), f"{PAGE}aa11bb22cc33-data-engineer": ReadBudgetSpentError()})
    got = await read(fake)
    assert not any(job.text for job in got.postings)
    assert not got.waiting


async def test_a_slow_down_answer_on_a_job_page_fails_the_read() -> None:
    fake = FakeSite({LIST: listing(), f"{PAGE}aa11bb22cc33-data-engineer": 429})
    with pytest.raises(BoardReadError):
        await read(fake)


@pytest.mark.parametrize(
    "row",
    [
        {"id": "bad id!", "friendly_id": "x", "name": "Engineer"},
        {"id": "aa11", "friendly_id": "../../evil", "name": "Engineer"},
        {
            "id": "aa11",
            "friendly_id": "aa11-x",
            "name": "Engineer",
            "url": "https://evil.example/p/1",
        },
    ],
)
async def test_h6_a_job_link_is_built_by_us_never_taken_from_the_answer(
    row: dict[str, Any],
) -> None:
    rows = [*json.loads(listing()), row]
    stored = frozenset({"aa11bb22cc33", "dd44ee55ff66", "0011aa22bb33"})
    fake = FakeSite({LIST: json.dumps(rows).encode()})
    got = await read(fake, known=stored)
    # A bad id or slug drops the job; a good one gets the link we build, never the answer's.
    assert [job.url for job in got.postings] in ([], [f"{PAGE}aa11-x"])
    assert all(url == LIST or url.startswith(PAGE) for url in fake.asked)


async def test_a_breezy_answer_that_is_not_a_list_is_a_bad_read() -> None:
    with pytest.raises(BadExtractionError):
        await read(FakeSite({LIST: b'{"error": "nope"}'}))
