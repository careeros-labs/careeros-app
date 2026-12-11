"""Finding the public ATS board of each company in a portfolio list (plan row C10, "companies
first"): only boards we already read, never added by itself, and a guess is never called a match.
Fictional companies only."""

import json
from typing import Any
from uuid import uuid7

import httpx2
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.errors import UrlNotAllowedError
from careeros_api.platform.net.fetch import OffSiteRedirectError
from careeros_api.sources import portfolio, service
from careeros_api.sources.portfolio import Found, find, pack_and_report, same_company, slugs
from careeros_api.sources.readers.common import BoardReadError
from tests.sources.test_read_board import resolver

pytestmark = pytest.mark.anyio


def test_c10_slugs_come_from_the_name_without_its_legal_ending() -> None:
    assert slugs("Example Bank, Inc.") == ["examplebank", "example-bank"]
    assert slugs("Lina") == ["lina"]
    assert slugs("Priya Data Labs LLC") == ["priyadatalabs", "priya-data-labs"]
    assert slugs("  ") == []
    assert slugs("Inc.") == []


@pytest.mark.parametrize(
    ("ours", "theirs", "same"),
    [
        ("Example Bank", "Example Bank, Inc.", True),
        ("example bank", "EXAMPLE BANK LLC", True),
        ("Lina", "Lina Health", False),  # another company with a longer name
        ("Lina Health", "Lina", False),
        ("Sam Software", "", False),
    ],
)
def test_c10_a_board_name_matches_only_the_same_company(ours: str, theirs: str, same: bool) -> None:
    assert same_company(ours, theirs) is same


class FakeApis:
    """Answers by address: bytes = 200, an int = that status, an error is raised; anything else is
    404."""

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


GH = "https://boards-api.greenhouse.io/v1/boards/"
LEVER = "https://api.lever.co/v0/postings/"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/"
WORKABLE = "https://apply.workable.com/api/v1/widget/accounts/"
SR = "https://api.smartrecruiters.com/v1/companies/"
GEM = "https://api.gem.com/job_board/v0/"


async def test_c10_a_greenhouse_board_with_the_same_name_is_a_match() -> None:
    fake = FakeApis({f"{GH}examplebank": b'{"name": "Example Bank, Inc.", "content": ""}'})
    found = await find(fake, "Example Bank")
    assert found == [
        Found(
            company="Example Bank",
            url="https://boards.greenhouse.io/examplebank",
            reader="greenhouse",
            board_name="Example Bank, Inc.",
            match="same",
        )
    ]


async def test_c10_a_board_named_for_another_company_is_never_a_match() -> None:
    fake = FakeApis({f"{GH}lina": b'{"name": "Lina Health"}'})
    [found] = await find(fake, "Lina")
    assert (found.match, found.board_name) == ("other", "Lina Health")


async def test_c10_lever_and_ashby_give_no_name_so_a_person_checks() -> None:
    fake = FakeApis(
        {
            f"{LEVER}priyadata?mode=json&limit=1": b"[]",
            f"{ASHBY}priya-data": b'{"jobs": []}',
        }
    )
    found = await find(fake, "Priya Data")
    assert [(f.reader, f.url, f.match) for f in found] == [
        ("lever", "https://jobs.lever.co/priyadata", "unknown"),
        ("ashby", "https://jobs.ashbyhq.com/priya-data", "unknown"),
    ]


async def test_c10_nothing_found_asks_each_site_once_per_slug() -> None:
    fake = FakeApis({})
    assert await find(fake, "Sam Software") == []
    assert len(fake.asked) == len(portfolio.SITES) * 2


async def test_c10_a_site_that_fails_is_reported_not_guessed() -> None:
    fake = FakeApis({f"{GH}arjun": 503, f"{LEVER}arjun?mode=json&limit=1": b"not json"})
    found = await find(fake, "Arjun")
    assert [(f.reader, f.match) for f in found] == [("greenhouse", "unchecked")]


@pytest.mark.parametrize(
    "error",
    [
        httpx2.ConnectError("connection reset"),
        httpx2.ReadTimeout("too slow"),
        OffSiteRedirectError(),
        UrlNotAllowedError(),
    ],
)
async def test_c10_a_network_or_address_error_is_one_failed_site_not_a_crash(
    error: Exception,
) -> None:
    fake = FakeApis({f"{GH}arjun": error, f"{LEVER}arjun?mode=json&limit=1": b"[]"})
    found = await find(fake, "Arjun")
    assert [(f.reader, f.match) for f in found] == [
        ("greenhouse", "unchecked"),
        ("lever", "unknown"),
    ]


async def test_c10_workable_and_smartrecruiters_give_the_board_name() -> None:
    fake = FakeApis(
        {
            f"{WORKABLE}meeralabs": b'{"name": "Meera Labs", "jobs": []}',
            f"{SR}meera-labs/postings?limit=1": (
                b'{"totalFound": 1, "content": [{"company": {"name": "Meera Labs Ltd"}}]}'
            ),
        }
    )
    found = await find(fake, "Meera Labs")
    assert [(f.reader, f.url, f.board_name, f.match) for f in found] == [
        ("workable", "https://apply.workable.com/meeralabs", "Meera Labs", "same"),
        (
            "smartrecruiters",
            "https://careers.smartrecruiters.com/meera-labs",
            "Meera Labs Ltd",
            "same",
        ),
    ]


async def test_c10_a_smartrecruiters_company_with_no_postings_is_not_a_board() -> None:
    # SmartRecruiters answers any name with an empty list, so an empty answer proves nothing.
    fake = FakeApis(
        {
            f"{SR}samsoftware/postings?limit=1": b'{"totalFound": 0, "content": []}',
            f"{SR}sam-software/postings?limit=1": b'{"totalFound": 0, "content": []}',
        }
    )
    assert await find(fake, "Sam Software") == []


async def test_c10_a_breezy_board_names_its_company_on_each_job() -> None:
    fake = FakeApis(
        {
            "https://lina-health.breezy.hr/json": (
                b'[{"id": "a1", "company": {"name": "Lina Health, Inc."}}]'
            ),
        }
    )
    [found] = await find(fake, "Lina Health")
    assert (found.reader, found.url, found.board_name, found.match) == (
        "breezy",
        "https://lina-health.breezy.hr",
        "Lina Health, Inc.",
        "same",
    )


async def test_c10_a_breezy_board_with_no_jobs_or_a_gem_board_is_for_a_person_to_check() -> None:
    fake = FakeApis(
        {
            "https://arjunlabs.breezy.hr/json": b"[]",
            f"{GEM}arjunlabs/job_posts/": b"[]",
        }
    )
    found = await find(fake, "Arjun Labs")
    assert [(f.reader, f.url, f.match) for f in found] == [
        ("breezy", "https://arjunlabs.breezy.hr", "unknown"),
        ("gem", "https://jobs.gem.com/arjunlabs", "unknown"),
    ]


async def test_c10_a_slug_that_cannot_be_a_breezy_site_name_is_never_asked() -> None:
    fake = FakeApis({})
    await find(fake, "Sam & Co. Ünïcode Bänk")
    assert not [url for url in fake.asked if ".breezy.hr" in url and "/json" not in url]
    for url in fake.asked:
        if ".breezy.hr" in url:
            host = url.split("/")[2]
            assert host.removesuffix(".breezy.hr").replace("-", "").isalnum()


async def test_c10_a_board_name_is_cut_to_plain_printable_text() -> None:
    raw = "Arjun\x1b[31m Labs\n" + "x" * 500
    fake = FakeApis({f"{GH}arjun": json.dumps({"name": raw}).encode()})
    [found] = await find(fake, "Arjun")
    assert found.board_name is not None
    assert found.board_name.isprintable()
    assert found.board_name.startswith("Arjun[31m Labs")
    assert len(found.board_name) <= portfolio.MAX_NAME


async def test_c10_junk_from_a_board_api_is_not_a_name() -> None:
    fake = FakeApis({f"{GH}arjun": b'{"name": 42}'})
    [found] = await find(fake, "Arjun")
    assert (found.match, found.board_name) == ("unknown", None)


async def test_c10_a_board_we_already_read_is_not_asked_again() -> None:
    fake = FakeApis({})
    known = frozenset({"https://boards.greenhouse.io/examplebank"})
    assert await find(fake, "Example Bank", known) == []
    assert not [url for url in fake.asked if url.startswith(GH)]


def test_c10_only_matches_go_in_the_pack_and_the_rest_is_explained() -> None:
    found = [
        Found(
            "Example Bank",
            "https://boards.greenhouse.io/examplebank",
            "greenhouse",
            "Example Bank",
            "same",
        ),
        Found("Lina", "https://boards.greenhouse.io/lina", "greenhouse", "Lina Health", "other"),
        Found("Priya Data", "https://jobs.lever.co/priyadata", "lever", None, "unknown"),
        Found("Arjun", "https://boards.greenhouse.io/arjun", "greenhouse", None, "unchecked"),
    ]
    pack, report = pack_and_report(found)
    assert pack == [{"company": "Example Bank", "url": "https://boards.greenhouse.io/examplebank"}]
    assert report == [
        "Lina: https://boards.greenhouse.io/lina is named 'Lina Health', so probably another"
        " company; not added",
        "Priya Data: https://jobs.lever.co/priyadata answers, but the site gives no company name;"
        " check it is theirs before adding it",
        "Arjun: https://boards.greenhouse.io/arjun could not be checked; try again later",
    ]


async def test_c10_finding_boards_skips_boards_we_read_and_asks_through_the_safe_fetcher(
    ingest_pool: AsyncConnectionPool,
) -> None:
    tag = uuid7().hex[-8:]
    ours, theirs = f"Example Bank {tag}", f"Lina Cloud {tag}"
    await service.add_board(
        ingest_pool, f"https://boards.greenhouse.io/examplebank{tag}", ours, "normal"
    )
    asked: list[str] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        url = f"https://{request.headers['host']}{request.url.raw_path.decode()}"
        asked.append(url)
        if url == f"{GH}linacloud{tag}":
            return httpx2.Response(200, json={"name": theirs})
        return httpx2.Response(404, json={"error": "not found"})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    found = await service.find_portfolio_boards(
        ingest_pool, [ours, theirs, " ", theirs], client, resolver, pause=0
    )
    assert [(f.company, f.url, f.match) for f in found] == [
        (theirs, f"https://boards.greenhouse.io/linacloud{tag}", "same")
    ]
    assert f"{GH}examplebank{tag}" not in asked
    assert len([url for url in asked if url.startswith(GH)]) == 1  # each name asked once


def test_c10_a_portfolio_file_is_names_or_company_rows() -> None:
    rows = ["Example Bank", {"company": "Lina Cloud"}, {"url": "x"}, 7, {"company": 3}]
    assert portfolio.company_names(rows) == ["Example Bank", "Lina Cloud"]
    assert portfolio.company_names({"company": "x"}) == []


def test_c10_a_company_found_on_two_sites_is_left_for_a_person_to_choose() -> None:
    found = [
        Found(
            "Ramp Labs", "https://boards.greenhouse.io/ramplabs", "greenhouse", "Ramp Labs", "same"
        ),
        Found("Ramp Labs", "https://jobs.ashbyhq.com/ramplabs", "ashby", None, "unknown"),
    ]
    pack, report = pack_and_report(found)
    assert pack == []
    assert report[0] == (
        "Ramp Labs: https://boards.greenhouse.io/ramplabs is named for it, but another site"
        " answers too (an old board?); choose the one in use"
    )
