"""Himalayas' public remote-jobs search: one narrow search per board, newest first. A stored job
that drops out of the search is checked on its own page; 410 means closed. Fictional jobs only."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from careeros_api.sources.readers import CHOSEN_READERS, board_url, himalayas, reader_for_board
from careeros_api.sources.readers.common import BoardRead, BoardReadError, ReadBudgetSpentError

pytestmark = pytest.mark.anyio

SEARCH = "https://himalayas.app/jobs/api/search"
SITE = "https://himalayas.app/companies"
NOW = datetime(2027, 1, 10, tzinfo=UTC)
LATER = 1_800_000_000  # 2027-01-15
EARLIER = 1_798_000_000  # 2026-12-23


def job(n: int, **more: Any) -> dict[str, Any]:
    page = f"{SITE}/example-bank/jobs/data-engineer-{n}"
    return {
        "guid": page,
        "title": f"Data Engineer {n}",
        "companyName": "Example Bank",
        "companySlug": "example-bank",
        "employmentType": "Full Time",
        "locationRestrictions": ["United States"],
        "description": "<p>Python and SQL.</p>",
        "pubDate": EARLIER,
        "expiryDate": LATER,
        "applicationLink": f"https://jobs.example.com/apply/{n}",
        "minSalary": 120000,
        "maxSalary": 150000,
        "currency": "USD",
        "salaryPeriod": "annual",
    } | more


@dataclass
class FakeHimalayas:
    """Search pages by number, and one-job answers by path (a number is an error status)."""

    pages: dict[int, list[dict[str, Any]]]
    jobs: dict[str, Any] = field(default_factory=dict)
    budget: int = 1000
    sent: list[str] = field(default_factory=list)

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None = None) -> bytes:
        assert (method, body) == ("GET", None)
        if len(self.sent) >= self.budget:
            raise ReadBudgetSpentError
        self.sent.append(url)
        parts = urlsplit(url)
        answer: Any
        if parts.path == "/jobs/api/search":
            answer = {"jobs": self.pages.get(int(parse_qs(parts.query)["page"][0]), [])}
        else:
            answer = self.jobs.get(parts.path, 404)
        if isinstance(answer, int):
            raise BoardReadError(f"http_{answer}")
        return json.dumps(answer).encode()


async def read(feed: FakeHimalayas, known: frozenset[str] = frozenset()) -> BoardRead:
    paged = himalayas.READER.paged
    assert paged is not None
    return await paged(feed, "country=US&q=data+engineer", known, NOW)


def test_c2_a_himalayas_board_is_one_search_chosen_never_guessed() -> None:
    assert himalayas.NAME in CHOSEN_READERS
    reader, search = reader_for_board(
        himalayas.NAME, f"{SEARCH}?q=data%20engineer&country=US&sort=salaryDesc"
    )
    assert (reader, search) == (himalayas.READER, "country=US&q=data+engineer")
    assert board_url(himalayas.NAME, search) == f"{SEARCH}?country=US&q=data+engineer"
    for bad in (f"{SEARCH}?country=USA", f"{SEARCH}?q=" + "x" * 81, "https://himalayas.app/jobs"):
        with pytest.raises(ValueError, match="Himalayas"):
            reader_for_board(himalayas.NAME, bad)


async def test_c2_each_job_keeps_its_employer_its_himalayas_page_and_its_apply_link() -> None:
    feed = FakeHimalayas({1: [job(1), job(2, companyName="Lina Health")]})
    got = await read(feed)
    assert feed.sent == [
        f"{SEARCH}?country=US&q=data+engineer&sort=recent&page=1",
        f"{SEARCH}?country=US&q=data+engineer&sort=recent&page=2",
    ]
    first, second = got.postings
    assert first.source_job_id == "example-bank/data-engineer-1"
    assert (first.company, second.company) == ("Example Bank", "Lina Health")
    # Himalayas' terms: a visible link to the job on Himalayas, Apply by applicationLink unchanged.
    assert first.url == f"{SITE}/example-bank/jobs/data-engineer-1"
    assert first.apply_url == "https://jobs.example.com/apply/1"
    assert first.text.startswith("Python and SQL")
    assert first.workplace == "remote"
    assert first.locations == ("United States",)
    assert first.employment == "Full Time"
    assert first.posted_at == datetime.fromtimestamp(EARLIER, UTC)
    assert first.pay is not None
    assert (first.pay.min, first.pay.max, first.pay.currency, first.pay.period) == (
        Decimal(120000),
        Decimal(150000),
        "USD",
        "year",
    )
    assert got.complete


async def test_c2_an_expired_job_an_odd_page_link_or_no_employer_is_dropped() -> None:
    rows = [
        job(1),
        job(2),
        job(3),
        job(4, expiryDate=EARLIER),
        job(5, guid="https://evil.example/companies/x/jobs/y"),
        job(6, companyName=""),
    ]
    got = await read(FakeHimalayas({1: rows}))
    assert [j.source_job_id for j in got.postings] == [
        f"example-bank/data-engineer-{n}" for n in (1, 2, 3)
    ]


async def test_c2_pages_run_until_an_empty_one_and_a_repeat_is_kept_once() -> None:
    got = await read(FakeHimalayas({1: [job(1), job(2)], 2: [job(2), job(3)]}))
    assert [j.source_job_id[-1] for j in got.postings] == ["1", "2", "3"]
    assert got.complete


async def test_c2_the_page_cap_or_a_spent_budget_is_an_incomplete_read() -> None:
    pages = {n: [job(n)] for n in range(1, 30)}
    got = await read(FakeHimalayas(pages))
    assert len(got.postings) == himalayas.MAX_PAGES
    assert not got.complete
    spent = await read(FakeHimalayas({1: [job(1)]}, budget=1))
    assert not spent.complete


async def test_c2_a_stored_job_out_of_the_search_stays_open_only_while_its_page_answers() -> None:
    known = frozenset({"example-bank/data-engineer-1", "acme/still-open", "acme/closed", "bad"})
    feed = FakeHimalayas(
        {1: [job(1)]},
        jobs={
            "/jobs/api/companies/acme/jobs/still-open": {"job": {}},
            "/jobs/api/companies/acme/jobs/closed": 410,
        },
    )
    got = await read(feed, known)
    assert got.seen_ids == ("acme/still-open",)
    assert got.complete


async def test_c2_a_failed_check_or_too_many_to_check_is_an_incomplete_read() -> None:
    feed = FakeHimalayas({1: [job(1)]}, jobs={"/jobs/api/companies/acme/jobs/x": 503})
    assert not (await read(feed, frozenset({"acme/x"}))).complete
    many = frozenset(f"acme/job-{n}" for n in range(himalayas.MAX_CHECKS + 1))
    assert not (await read(FakeHimalayas({1: [job(1)]}), many)).complete


async def test_c2_a_stored_job_the_search_shows_expired_is_never_kept_by_its_page() -> None:
    expired = "example-bank/data-engineer-4"
    # Its own page still answers, but the search said it expired: the terms say remove it.
    feed = FakeHimalayas(
        {1: [job(1), job(4, expiryDate=EARLIER)]},
        jobs={f"/jobs/api/companies/{expired.replace('/', '/jobs/')}": {"job": {}}},
    )
    got = await read(feed, frozenset({expired}))
    assert expired not in got.seen_ids
    assert [url for url in feed.sent if "/jobs/api/companies/" in url] == []
    assert got.complete
