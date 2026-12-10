"""Staffing-firm job boards on Bullhorn's career portal: the portal's app.json names the firm's
public job search, which is read page by page. Every answer is untrusted. Fictional firm only."""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from careeros_api.sources.readers import bullhorn, reader_for_board
from careeros_api.sources.readers.common import (
    BadExtractionError,
    BoardRead,
    BoardReadError,
    ReadBudgetSpentError,
)

pytestmark = pytest.mark.anyio

PORTAL = "https://jobs.example-staffing.com"
API = "https://public-rest32.bullhornstaffing.com/rest-services/ABC123"
NOW = datetime(2027, 1, 10, tzinfo=UTC)
CONFIG = {"companyName": "Example Staffing", "service": {"corpToken": "ABC123", "swimlane": "32"}}
_START = re.compile(r"[?&]start=(\d+)")


def row(n: int, **more: Any) -> dict[str, Any]:
    return {
        "id": 5000 + n,
        "title": f"Java Developer {n}",
        "address": {"city": "Dallas", "state": "TX", "zip": "75201"},
        "employmentType": "Contract",
        "dateLastPublished": 1_798_502_400_000,  # 2026-12-29
        "publicDescription": "<p>Spring Boot and <strong>Kafka</strong>.</p>",
        "salary": 65,
        "salaryUnit": "Per Hour",
    } | more


def page(rows: list[dict[str, Any]], total: int | None = None) -> dict[str, Any]:
    answer: dict[str, Any] = {"start": 0, "count": len(rows), "data": rows}
    if total is not None:
        answer["total"] = total
    return answer


@dataclass
class FakePortal:
    """app.json, then search pages by start (a number is an error status)."""

    pages: dict[int, Any]
    config: Any = field(default_factory=lambda: CONFIG)
    budget: int = 1000
    sent: list[str] = field(default_factory=list)

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None = None) -> bytes:
        assert method == "GET"
        assert body is None
        if len(self.sent) >= self.budget:
            raise ReadBudgetSpentError
        self.sent.append(url)
        if url == f"{PORTAL}/app.json":
            answer = self.config
        elif url.startswith(f"{API}/search/JobOrder?") and (found := _START.search(url)):
            answer = self.pages.get(int(found[1]), 404)
        else:
            answer = 404
        if isinstance(answer, int):
            raise BoardReadError(f"http_{answer}")
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()


async def read(board: FakePortal, known: frozenset[str] = frozenset()) -> BoardRead:
    paged = bullhorn.READER.paged
    assert paged is not None
    return await paged(board, PORTAL, known, NOW)


async def test_c7_a_bullhorn_portal_is_read_through_its_public_search() -> None:
    board = FakePortal({0: page([row(1), row(2)], total=2)})
    got = await read(board)
    assert board.sent == [
        f"{PORTAL}/app.json",
        f"{API}/search/JobOrder?query=(isOpen:1)%20AND%20(isDeleted:0)"
        "&fields=id,title,address(city,state,zip),employmentType,dateLastPublished,"
        "publicDescription,salary,salaryUnit&count=30&start=0&sort=-dateLastPublished"
        "&showTotalMatched=true",
    ]
    first = got.postings[0]
    assert first.source_job_id == "ABC123/5001"
    assert first.title == "Java Developer 1"
    assert first.url == f"{PORTAL}/#/jobs/5001"
    assert first.apply_url == first.url
    assert "Spring Boot and" in first.text
    assert first.locations == ("Dallas, TX",)
    assert first.employment == "Contract"
    assert first.posted_at == datetime(2026, 12, 29, tzinfo=UTC)
    assert first.pay is not None
    assert (first.pay.min, first.pay.max, first.pay.currency, first.pay.period) == (
        Decimal(65),
        Decimal(65),
        None,  # Bullhorn does not say which currency
        "hour",
    )
    assert first.pay.raw_text == "65 Per Hour"
    assert got.complete


async def test_c7_no_salary_or_a_zero_salary_is_no_pay() -> None:
    board = FakePortal({0: page([row(1, salary=0), row(2, salary=None, salaryUnit=None)])})
    got = await read(board)
    assert [job.pay for job in got.postings] == [None, None]


async def test_c7_every_page_is_read_until_the_total() -> None:
    first = [row(n) for n in range(bullhorn.PAGE_SIZE)]
    board = FakePortal(
        {0: page(first, total=bullhorn.PAGE_SIZE + 1), bullhorn.PAGE_SIZE: page([row(99)])}
    )
    got = await read(board)
    assert len(got.postings) == bullhorn.PAGE_SIZE + 1
    assert got.complete


async def test_c7_paging_stops_at_the_page_cap_and_the_read_is_partial() -> None:
    size = bullhorn.PAGE_SIZE
    total = size * (bullhorn.MAX_PAGES + 2)
    pages = {
        n * size: page([row(n * size + i) for i in range(size)], total=total)
        for n in range(bullhorn.MAX_PAGES + 2)
    }
    got = await read(FakePortal(pages))
    assert len(got.postings) == size * bullhorn.MAX_PAGES
    assert not got.complete


async def test_c7_an_empty_board_is_complete_but_an_empty_first_page_with_jobs_is_not() -> None:
    got = await read(FakePortal({0: page([], total=0)}))
    assert (got.postings, got.complete) == ([], True)
    with pytest.raises(BadExtractionError):
        await read(FakePortal({0: page([], total=9)}))


async def test_c7_a_spent_budget_keeps_what_was_read_as_a_partial_read() -> None:
    first = [row(n) for n in range(bullhorn.PAGE_SIZE)]
    board = FakePortal({0: page(first, total=90)}, budget=2)
    got = await read(board)
    assert len(got.postings) == bullhorn.PAGE_SIZE
    assert not got.complete


@pytest.mark.parametrize(
    "config",
    [
        {"service": {"corpToken": "ABC/../123", "swimlane": "32"}},
        {"service": {"corpToken": "ABC123", "swimlane": "32.evil.example"}},
        {"service": {"corpToken": "[ CORP TOKEN HERE ]", "swimlane": "[ SWIMLANE HERE ]"}},
        {"service": {"corpToken": "ABC123"}},
        {"service": "x"},
        [],
        b"<html>not json</html>",
    ],
)
async def test_c7_an_odd_portal_config_never_reaches_a_request(config: Any) -> None:
    board = FakePortal({0: page([row(1)])}, config=config)
    with pytest.raises(BadExtractionError):
        await read(board)
    assert board.sent == [f"{PORTAL}/app.json"]


async def test_c7_a_portal_without_app_json_is_not_a_bullhorn_portal() -> None:
    board = FakePortal({}, config=404)
    with pytest.raises(BoardReadError):
        await read(board)


@pytest.mark.parametrize("body", [b"not json", [], {"data": "x"}, {"nothing": 1}])
async def test_c7_untrusted_search_answers_are_refused(body: Any) -> None:
    with pytest.raises(BadExtractionError):
        await read(FakePortal({0: body}))


async def test_c7_odd_ids_and_types_become_unknown_not_a_crash() -> None:
    rows = [
        row(1, id="1/../2"),
        row(2, id=True),
        row(3, address="Dallas", dateLastPublished="soon", salary="lots", employmentType=7),
        row(4),
        row(5),
    ]
    got = await read(FakePortal({0: page(rows, total=5)}))
    assert [job.source_job_id for job in got.postings] == [
        "ABC123/5003",
        "ABC123/5004",
        "ABC123/5005",
    ]
    odd = got.postings[0]
    assert (odd.locations, odd.posted_at, odd.pay, odd.employment) == ((), None, None, None)


@pytest.mark.parametrize(
    ("url", "stored"),
    [
        (PORTAL, PORTAL),
        ("https://Jobs.Example-Staffing.com/", PORTAL),
        ("https://jobs.example-staffing.com/#/jobs/5001", PORTAL),
        ("https://example-staffing.com/careers/?x=1", "https://example-staffing.com/careers"),
    ],
)
def test_c7_a_bullhorn_board_is_its_portal_address(url: str, stored: str) -> None:
    reader, slug = reader_for_board("bullhorn", url)
    assert (reader.name, slug) == ("bullhorn", stored)


@pytest.mark.parametrize(
    "url", ["http://jobs.example-staffing.com", "https://10.0.0.1", "https://jobs.example.com:8443"]
)
def test_c7_only_a_public_https_portal_can_be_a_board(url: str) -> None:
    with pytest.raises(ValueError, match="Not a public https"):
        bullhorn.portal_address(url)
