"""Oracle Recruiting Cloud career sites are read page by page through the public job list the
careers page itself uses; every answer is untrusted. Fictional tenant only."""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest

from careeros_api.sources.readers import READERS, board_url, oracle, parse_board_url
from careeros_api.sources.readers.common import (
    BadExtractionError,
    BoardRead,
    BoardReadError,
    ReadBudgetSpentError,
)

pytestmark = pytest.mark.anyio

SLUG = "fictional/us2/CX_1"
HOST = "https://fictional.fa.us2.oraclecloud.com"
SITE = f"{HOST}/hcmUI/CandidateExperience/en/sites/CX_1"
NOW = datetime(2027, 1, 10, tzinfo=UTC)
_OFFSET = re.compile(r"offset=(\d+)")
_ID = re.compile(r"Id=%22([^%]+)%22")


def row(n: int, **more: Any) -> dict[str, Any]:
    return {
        "Id": str(1000 + n),
        "Title": f"Data Engineer {n}",
        "PostedDate": "2027-01-04",
        "PrimaryLocation": "Chicago, IL, United States",
        "WorkplaceType": "Hybrid",
        "JobSchedule": "Full time",
        "ShortDescriptionStr": "Build pipelines.",
    } | more


def page(rows: list[dict[str, Any]], total: int | None = None) -> dict[str, Any]:
    wrapper: dict[str, Any] = {"requisitionList": rows}
    if total is not None:
        wrapper["TotalJobsCount"] = total
    return {"items": [wrapper], "count": 1, "hasMore": False}


def detail(n: int) -> dict[str, Any]:
    return {
        "items": [
            {
                "Id": str(1000 + n),
                "ExternalDescriptionStr": "<p>Build data pipelines in Python and SQL.</p>",
                "ExternalResponsibilitiesStr": "<ul><li>Own the warehouse</li></ul>",
                "ExternalQualificationsStr": "<p>5 years of SQL</p>",
                "ExternalPostedStartDate": "2027-01-03T08:00:00+00:00",
            }
        ]
    }


@dataclass
class FakeOracle:
    """List pages answer by offset; details answer by job id (a number is an error status)."""

    pages: dict[int, Any]
    details: dict[str, Any] = field(default_factory=dict)
    budget: int = 1000
    sent: list[str] = field(default_factory=list)

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None = None) -> bytes:
        assert method == "GET"
        assert body is None
        if len(self.sent) >= self.budget:
            raise ReadBudgetSpentError
        self.sent.append(url)
        if "recruitingCEJobRequisitionDetails" in url:
            found = _ID.search(url)
            answer = self.details.get(found[1] if found else "", 404)
        else:
            found = _OFFSET.search(url)
            answer = self.pages.get(int(found[1]) if found else -1, 404)
        if isinstance(answer, int):
            raise BoardReadError(f"http_{answer}")
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()

    def offsets(self) -> list[int]:
        return [int(m[1]) for u in self.sent if "Details" not in u and (m := _OFFSET.search(u))]


async def read(board: FakeOracle, known: frozenset[str] = frozenset()) -> BoardRead:
    paged = READERS["oracle"].paged
    assert paged is not None
    return await paged(board, SLUG, known, NOW)


@pytest.mark.parametrize(
    "url",
    [
        SITE,
        f"{SITE}/requisitions",
        "https://Fictional.FA.US2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/1042",
        "https://fictional.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/fr-FR/sites/CX_1/",
    ],
)
def test_c3_oracle_links_are_recognised(url: str) -> None:
    reader, slug = parse_board_url(url)
    assert (reader.name, slug) == ("oracle", SLUG)
    assert board_url("oracle", slug) == SITE


@pytest.mark.parametrize(
    "url",
    [
        "https://fictional.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/",
        "https://fictional.fa.us2.oraclecloud.com/hcmUI/other/en/sites/CX_1",
        "https://fictional.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX%2F1",
        "https://oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1",
        "https://fictional.fa.us2.oraclecloud.com.evil.example/hcmUI/CandidateExperience/en/sites/CX_1",
        "http://fictional.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1",
    ],
)
def test_c3_other_oracle_like_links_are_refused(url: str) -> None:
    with pytest.raises(ValueError, match="board link"):
        parse_board_url(url)


OWN_HOST = "careers.example-bank.com"
OWN_SITE = f"https://{OWN_HOST}/hcmUI/CandidateExperience/en/sites/careers"


@pytest.mark.parametrize(
    "url",
    [
        OWN_SITE,
        f"{OWN_SITE}/jobs?mode=location",
        "https://Careers.Example-Bank.com/hcmUI/CandidateExperience/en-US/sites/careers/job/1042",
    ],
)
def test_c3_oracle_on_a_company_own_domain_is_recognised(url: str) -> None:
    # Seen 10 Dec: a big employer's careers link leads to Oracle Recruiting Cloud on its own host.
    reader, slug = parse_board_url(url)
    assert (reader.name, slug) == ("oracle", f"{OWN_HOST}/careers")
    assert board_url("oracle", slug) == OWN_SITE


@pytest.mark.parametrize(
    "url",
    [
        "https://10.0.0.1/hcmUI/CandidateExperience/en/sites/careers",
        "https://localhost/hcmUI/CandidateExperience/en/sites/careers",
        "https://careers.example-bank.com:8443/hcmUI/CandidateExperience/en/sites/careers",
        "https://user@careers.example-bank.com/hcmUI/CandidateExperience/en/sites/careers",
        "http://careers.example-bank.com/hcmUI/CandidateExperience/en/sites/careers",
        "https://careers.example-bank.com/careers/hcmUI/CandidateExperience/en/sites/careers",
        "https://careers.example-bank.com/hcmUI/CandidateExperience/en/sites/CX%2F1",
        "https://bad_host.example-bank.com/hcmUI/CandidateExperience/en/sites/careers",
    ],
)
def test_c3_other_own_domain_oracle_like_links_are_refused(url: str) -> None:
    with pytest.raises(ValueError, match="board link"):
        parse_board_url(url)


async def test_c3_an_own_domain_oracle_board_is_read_on_that_host() -> None:
    board = FakeOracle({0: page([row(1)], total=1)}, {"1001": detail(1)})
    paged = READERS["oracle"].paged
    assert paged is not None
    got = await paged(board, f"{OWN_HOST}/careers", frozenset(), NOW)
    assert all(url.startswith(f"https://{OWN_HOST}/hcmRestApi/") for url in board.sent)
    assert all("siteNumber=careers" in url for url in board.sent)
    (job,) = got.postings
    assert job.source_job_id == f"{OWN_HOST}/careers/1001"
    assert job.url == f"{OWN_SITE}/job/1001"


async def test_c3_reads_every_page_then_details_only_for_new_jobs() -> None:
    rows = [row(n) for n in range(30)]
    board = FakeOracle(
        {0: page(rows[:25], total=30), 25: page(rows[25:], total=30)},
        {"1001": detail(1), "1002": 404},  # 1002 closed between the list and its detail
    )
    known = frozenset(f"fictional/CX_1/{1000 + n}" for n in range(30) if n not in (1, 2))
    got = await read(board, known)
    assert board.offsets() == [0, 25]
    assert len(board.sent) == 4  # two list pages, two details
    (job,) = got.postings
    assert job.source_job_id == "fictional/CX_1/1001"
    assert job.title == "Data Engineer 1"
    assert job.url == f"{SITE}/job/1001"
    assert job.apply_url == job.url
    assert "Build data pipelines in Python and SQL." in job.text
    assert "Own the warehouse" in job.text
    assert "5 years of SQL" in job.text
    assert job.locations == ("Chicago, IL, United States",)
    assert (job.workplace, job.workplace_quote) == ("Hybrid", "Hybrid")
    assert job.employment == "Full time"
    assert job.posted_at == datetime(2027, 1, 3, 8, tzinfo=UTC)  # the detail's own date wins
    assert len(got.seen_ids) == 28
    assert got.complete


async def test_c3_the_list_asks_newest_first_for_the_site() -> None:
    board = FakeOracle({0: page([row(1)], total=1)}, {"1001": detail(1)})
    await read(board)
    assert board.sent[0] == (
        f"{HOST}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true"
        "&expand=requisitionList&finder=findReqs;siteNumber=CX_1,limit=25,offset=0,"
        "sortBy=POSTING_DATES_DESC"
    )
    assert board.sent[1] == (
        f"{HOST}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?onlyData=true"
        "&expand=all&finder=ById;Id=%221001%22,siteNumber=CX_1"
    )


async def test_c3_paging_stops_at_the_page_cap_and_the_read_is_partial() -> None:
    total = oracle.PAGE_SIZE * (oracle.MAX_PAGES + 2)
    pages = {
        n * oracle.PAGE_SIZE: page(
            [row(n * oracle.PAGE_SIZE + i) for i in range(oracle.PAGE_SIZE)], total=total
        )
        for n in range(oracle.MAX_PAGES + 2)
    }
    board = FakeOracle(pages)
    known = frozenset(f"fictional/CX_1/{1000 + n}" for n in range(total))
    got = await read(board, known)
    assert len(board.offsets()) == oracle.MAX_PAGES
    assert not got.complete


async def test_c3_an_empty_board_is_complete_but_an_empty_first_page_with_jobs_is_not() -> None:
    got = await read(FakeOracle({0: page([], total=0)}))
    assert (got.postings, got.complete) == ([], True)
    with pytest.raises(BadExtractionError):
        await read(FakeOracle({0: page([], total=12)}))


async def test_c3_without_a_total_a_short_page_is_the_end() -> None:
    board = FakeOracle({0: page([row(1)])}, {"1001": detail(1)})
    got = await read(board)
    assert board.offsets() == [0]
    assert got.complete


async def test_c3_the_budget_running_out_keeps_what_was_read() -> None:
    rows = [row(n) for n in range(3)]
    board = FakeOracle({0: page(rows, total=3)}, {"1000": detail(0), "1001": detail(1)}, budget=2)
    got = await read(board)
    assert [job.source_job_id for job in got.postings] == ["fictional/CX_1/1000"]
    assert got.complete  # the list was whole; the rest wait for the next read
    assert got.waiting
    partial = await read(FakeOracle({0: page(rows, total=60)}, budget=1))
    assert not partial.complete
    assert not partial.waiting  # no job was read, so coming back soon would gain nothing
    whole = await read(
        FakeOracle({0: page(rows[:2], total=2)}, {"1000": detail(0), "1001": detail(1)})
    )
    assert not whole.waiting


async def test_c3_other_errors_from_a_detail_fail_the_read() -> None:
    board = FakeOracle({0: page([row(1)], total=1)}, {"1001": 500})
    with pytest.raises(BoardReadError):
        await read(board)


@pytest.mark.parametrize(
    "body",
    [b"not json", [], {"items": "x"}, {"items": [{"requisitionList": "x"}]}, {"nothing": 1}],
)
async def test_c3_untrusted_list_answers_are_refused(body: Any) -> None:
    with pytest.raises(BadExtractionError):
        await read(FakeOracle({0: body}))


async def test_c3_an_odd_job_id_never_reaches_the_detail_query() -> None:
    odd = [row(1, Id='1",siteNumber=CX_2'), row(2, Id="../1"), row(3, Id=True)]
    good = [row(4, Id=1004), row(5), row(6), row(7)]  # a number id is read as text
    board = FakeOracle(
        {0: page(odd + good, total=7)}, {str(1000 + n): detail(n) for n in range(4, 8)}
    )
    got = await read(board)
    assert [job.source_job_id for job in got.postings] == [
        f"fictional/CX_1/{1000 + n}" for n in range(4, 8)
    ]
    assert all("siteNumber=CX_2" not in url and "../" not in url for url in board.sent)


async def test_c3_odd_types_become_unknown_not_a_crash() -> None:
    odd = row(1, Title=["x"], PostedDate=5, PrimaryLocation={"a": 1}, WorkplaceType=None)
    board = FakeOracle({0: page([odd], total=1)}, {"1001": {"items": [{"Id": 7}]}})
    with pytest.raises(BadExtractionError, match="no title"):  # refused, never guessed
        await read(board)
