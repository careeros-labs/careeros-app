"""Workday boards are read page by page; every answer is untrusted. Fictional fixtures only."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from careeros_api.sources.readers import READERS, BadExtractionError, board_url, parse_board_url
from careeros_api.sources.readers.common import BoardRead, BoardReadError, ReadBudgetSpentError
from careeros_api.sources.readers.workday import posted_on

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / "fixtures"
SLUG = "fictional/wd5/External"
API = "https://fictional.wd5.myworkdayjobs.com/wday/cxs/fictional/External"
NOW = datetime(2026, 12, 9, 15, 30, tzinfo=UTC)


def fixture(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    return loaded


def row(n: int) -> dict[str, Any]:
    return {"title": f"Engineer {n}", "externalPath": f"/job/x/Engineer_R-{n}"}


@dataclass
class FakeBoard:
    """List pages answer POSTs in order; details answer GETs by path (a number is an error)."""

    pages: list[Any]
    details: dict[str, Any] = field(default_factory=dict)
    budget: int = 1000
    sent: list[tuple[str, str, Any]] = field(default_factory=list)

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None = None) -> bytes:
        if len(self.sent) >= self.budget:
            raise ReadBudgetSpentError
        self.sent.append((method, url, body))
        answer = self.pages.pop(0) if method == "POST" else self.details[url.removeprefix(API)]
        if isinstance(answer, int):
            raise BoardReadError(f"http_{answer}")
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()

    def posts(self) -> list[Any]:
        return [body for method, _, body in self.sent if method == "POST"]


async def read(board: FakeBoard, known: frozenset[str] = frozenset()) -> BoardRead:
    paged = READERS["workday"].paged
    assert paged is not None
    return await paged(board, SLUG, known, NOW)


@pytest.mark.parametrize(
    "url",
    [
        "https://fictional.wd5.myworkdayjobs.com/External",
        "https://fictional.wd5.myworkdayjobs.com/en-US/External/",
        "https://Fictional.WD5.myworkdayjobs.com/en-US/External/job/Austin-TX/Data_R-1",
    ],
)
def test_workday_links_are_recognised(url: str) -> None:
    reader, slug = parse_board_url(url)
    assert (reader.name, slug) == ("workday", SLUG)
    assert board_url("workday", slug) == "https://fictional.wd5.myworkdayjobs.com/External"
    assert reader.api_url(slug) == API + "/jobs"


@pytest.mark.parametrize(
    "url",
    [
        "http://fictional.wd5.myworkdayjobs.com/External",
        "https://fictional.wd5.myworkdayjobs.com:8443/External",
        "https://user@fictional.wd5.myworkdayjobs.com/External",
        "https://fictional.wd5.myworkdayjobs.com/",
        "https://fictional.myworkdayjobs.com/External",
        "https://fictional.wd5.myworkdayjobs.com.evil.example/External",
        "https://fictional.wd5.myworkdayjobs.com/a%2F..%2Fb",
        "https://-x.wd5.myworkdayjobs.com/External",
    ],
)
def test_other_workday_like_links_are_refused(url: str) -> None:
    with pytest.raises(ValueError, match="Workday"):
        parse_board_url(url)


async def test_reads_every_page_then_details_only_for_new_jobs() -> None:
    board = FakeBoard(
        [fixture("workday_jobs_page1.json"), fixture("workday_jobs_page2.json")],
        {
            "/job/Austin-TX/Senior-Data-Engineer_R-10231": fixture("workday_detail.json"),
            "/job/Remote-USA/Platform-Engineer_R-10244": 404,  # closed between list and detail
        },
    )
    got = await read(board, frozenset({"fictional/External/Chicago-IL/Payroll-Analyst_R-10102"}))
    assert board.posts() == [
        {"limit": 20, "offset": 0, "searchText": "", "appliedFacets": {}},
        {"limit": 20, "offset": 2, "searchText": "", "appliedFacets": {}},
    ]
    assert [url for method, url, _ in board.sent if method == "GET"] == [
        API + "/job/Austin-TX/Senior-Data-Engineer_R-10231",
        API + "/job/Remote-USA/Platform-Engineer_R-10244",
    ]
    (job,) = got.postings
    assert job.source_job_id == "fictional/External/Austin-TX/Senior-Data-Engineer_R-10231"
    assert job.title == "Senior Data Engineer"
    assert job.url == (
        "https://fictional.wd5.myworkdayjobs.com/External/job/Austin-TX/Senior-Data-Engineer_R-10231"
    )
    assert job.apply_url == job.url
    assert "Build data pipelines in Python and SQL." in job.text
    assert job.locations == ("Austin, TX",)
    assert job.employment == "Full time"
    assert job.posted_at == datetime(2026, 12, 1, tzinfo=UTC)  # the detail's own date wins
    assert got.seen_ids == ("fictional/External/Chicago-IL/Payroll-Analyst_R-10102",)
    assert got.complete


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("Posted Today", datetime(2026, 12, 9, tzinfo=UTC)),
        ("posted yesterday", datetime(2026, 12, 8, tzinfo=UTC)),
        ("Posted 3 Days Ago", datetime(2026, 12, 6, tzinfo=UTC)),
        ("Posted 30+ Days Ago", None),  # could be any day before; never an exact date
        ("Posted 45 Days Ago", None),
        ("Posted 99999999999999 Days Ago", None),
        ("Reposted soon", None),
        (5, None),
        (None, None),
    ],
)
def test_posted_on_list_text_is_a_day_relative_to_the_read(text: object, day: object) -> None:
    assert posted_on(text, NOW) == day


async def test_without_a_detail_date_the_list_text_is_used() -> None:
    page = {"total": 1, "jobPostings": [row(1) | {"postedOn": "Posted 30+ Days Ago"}]}
    board = FakeBoard([page], {"/job/x/Engineer_R-1": {"jobPostingInfo": {"startDate": 5}}})
    (job,) = (await read(board)).postings
    assert job.posted_at is None


async def test_paging_stops_at_ten_pages_and_the_read_is_partial() -> None:
    pages = [
        {"total": 10**6, "jobPostings": [row(p * 20 + i) for i in range(20)]} for p in range(12)
    ]
    board = FakeBoard(pages, {f"/job/x/Engineer_R-{n}": {} for n in range(240)}, budget=11)
    got = await read(board)
    assert len(board.posts()) == 10
    assert [body["offset"] for body in board.posts()] == list(range(0, 200, 20))
    assert len(got.postings) == 1  # one detail fitted the budget; the rest wait for a later read
    assert not got.complete


async def test_without_a_total_a_short_page_is_the_end() -> None:
    pages = [{"jobPostings": [row(i) for i in range(20)]}, {"jobPostings": [row(20)]}]
    got = await read(
        FakeBoard(pages), frozenset(f"fictional/External/x/Engineer_R-{i}" for i in range(21))
    )
    assert (len(got.seen_ids), got.complete) == (21, True)


async def test_an_empty_page_mid_list_stops_with_a_partial_read() -> None:
    pages = [{"total": 5, "jobPostings": [row(1), row(2)]}, {"total": 0, "jobPostings": []}]
    got = await read(FakeBoard(pages, {"/job/x/Engineer_R-1": {}, "/job/x/Engineer_R-2": {}}))
    assert (len(got.postings), got.complete) == (2, False)


async def test_an_empty_first_page_is_an_empty_board_only_when_the_total_agrees() -> None:
    assert await read(FakeBoard([{"total": 0, "jobPostings": []}])) == BoardRead([], (), True)
    with pytest.raises(BadExtractionError):
        await read(FakeBoard([{"total": 5, "jobPostings": []}]))


async def test_a_list_that_shifts_between_pages_skips_the_repeat_and_is_partial() -> None:
    pages = [
        {"total": 4, "jobPostings": [row(1), row(2)]},
        {"total": 0, "jobPostings": [row(2), row(3)]},
    ]
    known = frozenset(f"fictional/External/x/Engineer_R-{i}" for i in (1, 2, 3))
    got = await read(FakeBoard(pages), known)
    assert got.seen_ids == tuple(sorted(known))
    assert not got.complete


async def test_when_the_budget_runs_out_during_details_known_jobs_are_still_seen() -> None:
    page = {"total": 3, "jobPostings": [row(1), row(2), row(3)]}
    board = FakeBoard([page], {"/job/x/Engineer_R-1": {}, "/job/x/Engineer_R-2": {}}, budget=2)
    got = await read(board, frozenset({"fictional/External/x/Engineer_R-3"}))
    assert [job.title for job in got.postings] == ["Engineer 1"]
    assert got.seen_ids == ("fictional/External/x/Engineer_R-3",)
    assert got.complete  # the whole list was read; only new jobs wait for their text
    assert got.waiting  # so the board comes back soon for R-2


async def test_a_read_that_gets_every_new_job_has_nothing_waiting() -> None:
    page = {"total": 2, "jobPostings": [row(1), row(2)]}
    got = await read(FakeBoard([page], {"/job/x/Engineer_R-1": {}, "/job/x/Engineer_R-2": {}}))
    assert (len(got.postings), got.waiting) == (2, False)


async def test_the_budget_running_out_during_the_list_makes_a_partial_read() -> None:
    pages = [{"total": 40, "jobPostings": [row(i) for i in range(20)]}, {"jobPostings": []}]
    got = await read(FakeBoard(pages, budget=1))
    assert (got.postings, got.complete, got.waiting) == ([], False, False)  # no progress, no hurry


async def test_other_errors_from_a_detail_fail_the_read() -> None:
    board = FakeBoard([{"total": 1, "jobPostings": [row(1)]}], {"/job/x/Engineer_R-1": 429})
    with pytest.raises(BoardReadError):
        await read(board)


@pytest.mark.parametrize(
    "body",
    [
        b"<html>challenge</html>",
        {"total": 3},
        {"total": 3, "jobPostings": "oops"},
        {
            "total": 4,
            "jobPostings": [
                {"title": "Script", "externalPath": "javascript:alert(1)"},
                {"title": "Climb", "externalPath": "/job/../../../admin"},
                {"title": "Number", "externalPath": 5},
                row(1),
            ],
        },
    ],
)
async def test_untrusted_list_answers_are_refused(body: Any) -> None:
    with pytest.raises(BadExtractionError):
        await read(FakeBoard([body], {"/job/x/Engineer_R-1": {}}))


async def test_odd_types_and_huge_strings_become_unknown_not_a_crash() -> None:
    page = {
        "total": True,
        "jobPostings": [
            "not a row",
            row(1) | {"locationsText": {"city": "Austin"}, "postedOn": {"x": 1}},
            row(2) | {"title": "T" * 1_000_000},
        ],
    }
    details = {
        "/job/x/Engineer_R-1": {
            "jobPostingInfo": {
                "jobDescription": {"html": 1},
                "location": None,
                "timeType": [],
                "externalUrl": "javascript:alert(1)",
            }
        },
        "/job/x/Engineer_R-2": {"jobPostingInfo": ["not", "a", "dict"]},
    }
    first, second = (await read(FakeBoard([page], details))).postings
    assert (first.text, first.locations, first.employment, first.posted_at) == ("", (), None, None)
    assert first.url.startswith("https://fictional.wd5.myworkdayjobs.com/External/job/")
    assert len(second.title) <= 400_000
    assert second.text == ""
