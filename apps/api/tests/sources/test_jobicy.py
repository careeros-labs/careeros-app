"""Jobicy's public remote-jobs API: many employers in one feed, read page by page. Jobicy lists only
the last 7 days, so a stored job that drops out is asked about, not expired. Fictional jobs only."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from careeros_api.sources.readers import CHOSEN_READERS, board_url, jobicy, reader_for_board
from careeros_api.sources.readers.common import BoardRead, BoardReadError, ReadBudgetSpentError

pytestmark = pytest.mark.anyio

API = "https://jobicy.com/api/jobs"
NOW = datetime(2027, 1, 10, tzinfo=UTC)


def job(n: int, **more: Any) -> dict[str, Any]:
    return {
        "id": 900_000 + n,
        "url": f"https://jobicy.com/jobs/{900_000 + n}-data-engineer",
        "jobTitle": f"Data Engineer {n}",
        "companyName": "Example Bank",
        "jobType": ["Full-Time"],
        "jobGeo": "USA",
        "jobDescription": "<p>Python and <strong>SQL</strong>.</p>",
        "pubDate": "2027-01-08T12:00:00+00:00",
        "salaryMin": 120000,
        "salaryMax": 140000,
        "salaryCurrency": "USD",
        "salaryPeriod": "yearly",
    } | more


def page(rows: list[dict[str, Any]], cursor: str | None = None) -> dict[str, Any]:
    return {"jobs": rows, "nextCursor": cursor, "hasMore": cursor is not None}


@dataclass
class FakeJobicy:
    """Feed pages by cursor ("" = first), and status answers by asked id."""

    pages: dict[str, Any]
    statuses: dict[str, str] = field(default_factory=dict)
    budget: int = 1000
    sent: list[str] = field(default_factory=list)

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None = None) -> bytes:
        assert (method, body) == ("GET", None)
        if len(self.sent) >= self.budget:
            raise ReadBudgetSpentError
        self.sent.append(url)
        parts = urlsplit(url)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        answer: Any
        if parts.path == "/api/jobs/status":
            ids = query["ids"].split(",")
            rows = [{"id": int(i), "status": self.statuses.get(i, "closed")} for i in ids]
            answer = {"jobs": rows}
        else:
            answer = self.pages.get(query.get("cursor", ""), 404)
        if isinstance(answer, int):
            raise BoardReadError(f"http_{answer}")
        return json.dumps(answer).encode()


async def read(
    feed: FakeJobicy, geo: str = "usa", known: frozenset[str] = frozenset()
) -> BoardRead:
    paged = jobicy.READER.paged
    assert paged is not None
    return await paged(feed, geo, known, NOW)


def test_c2_a_jobicy_board_is_chosen_never_guessed_and_keeps_its_area() -> None:
    assert jobicy.NAME in CHOSEN_READERS
    reader, geo = reader_for_board(jobicy.NAME, "https://jobicy.com/api/jobs?geo=usa&count=5")
    assert (reader, geo) == (jobicy.READER, "usa")
    assert reader_for_board(jobicy.NAME, "https://jobicy.com/api/jobs")[1] == ""
    assert board_url(jobicy.NAME, "usa") == f"{API}?geo=usa"
    assert board_url(jobicy.NAME, "") == API
    for bad in ("https://jobicy.com/api/jobs?geo=us%26tag%3Dx", "http://jobicy.com/api/jobs"):
        with pytest.raises(ValueError, match="Jobicy"):
            reader_for_board(jobicy.NAME, bad)


async def test_c2_each_job_keeps_its_own_employer_and_links_back_to_jobicy() -> None:
    feed = FakeJobicy({"": page([job(1), job(2, companyName="Meera Labs")])})
    got = await read(feed)
    assert feed.sent == [f"{API}?count=100&geo=usa"]
    first, second = got.postings
    assert first.source_job_id == "900001"
    assert first.company == "Example Bank"
    assert second.company == "Meera Labs"
    assert first.title == "Data Engineer 1"
    # Jobicy's terms: credit Jobicy and send Apply to the Jobicy listing.
    assert first.url == first.apply_url == "https://jobicy.com/jobs/900001-data-engineer"
    assert first.text.startswith("Python and SQL")
    assert first.workplace == "remote"
    assert first.locations == ("USA",)
    assert first.employment == "Full-Time"
    assert first.posted_at == datetime(2027, 1, 8, 12, tzinfo=UTC)
    assert first.pay is not None
    assert (first.pay.min, first.pay.max, first.pay.currency, first.pay.period) == (
        Decimal(120000),
        Decimal(140000),
        "USD",
        "year",
    )
    assert got.complete


async def test_c2_a_job_with_no_employer_or_an_off_site_link_is_dropped() -> None:
    rows = [job(1), job(2), job(3), job(4, companyName=" "), job(5, url="https://evil.example/5")]
    got = await read(FakeJobicy({"": page(rows)}))
    assert [j.source_job_id for j in got.postings] == ["900001", "900002", "900003"]


async def test_c2_pages_follow_the_cursor_until_it_ends() -> None:
    feed = FakeJobicy({"": page([job(1)], "c2"), "c2": page([job(2)])})
    got = await read(feed, geo="")
    assert feed.sent == [f"{API}?count=100", f"{API}?count=100&cursor=c2"]
    assert [j.source_job_id for j in got.postings] == ["900001", "900002"]
    assert got.complete


async def test_c2_the_page_cap_or_a_spent_budget_is_an_incomplete_read() -> None:
    pages = {"" if n == 0 else f"c{n}": page([job(n)], f"c{n + 1}") for n in range(20)}
    got = await read(FakeJobicy(pages))
    assert len(got.postings) == jobicy.MAX_PAGES
    assert not got.complete
    spent = await read(FakeJobicy({"": page([job(1)], "c1")}, budget=1))
    assert [j.source_job_id for j in spent.postings] == ["900001"]
    assert not spent.complete


async def test_c2_a_stored_job_out_of_the_feed_stays_open_only_while_jobicy_says_active() -> None:
    known = frozenset({"900001", "800001", "800002", "../x"})
    feed = FakeJobicy({"": page([job(1)])}, statuses={"800001": "active"})
    got = await read(feed, known=known)
    assert feed.sent[1] == f"{API}/status?ids=800001,800002"
    assert got.seen_ids == ("800001",)  # 800002 is closed, so it may expire
    assert got.complete


async def test_c2_too_many_stored_jobs_to_ask_about_is_an_incomplete_read() -> None:
    known = frozenset(str(800_000 + n) for n in range(jobicy.STATUS_BATCH * jobicy.MAX_STATUS + 1))
    got = await read(FakeJobicy({"": page([job(1)])}), known=known)
    assert not got.complete
