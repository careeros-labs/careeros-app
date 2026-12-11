"""Workable, Recruitee and SmartRecruiters boards. Answers are untrusted; fixtures are fictional."""

import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.text import MAX_TEXT
from careeros_api.platform.worker.queue import Task
from careeros_api.sources import service
from careeros_api.sources.readers import (
    CHOSEN_READERS,
    READERS,
    BadExtractionError,
    board_url,
    parse_board_url,
    reader_for_board,
)
from careeros_api.sources.readers.common import BoardRead, BoardReadError, ReadBudgetSpentError
from careeros_api.sources.readers.smartrecruiters import MAX_PAGES, PAGE_SIZE, detail_url

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 9, 15, 30, tzinfo=UTC)
SR_API = "https://api.smartrecruiters.com/v1/companies/Fictional/postings"


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def workable(**row: object) -> bytes:
    base: dict[str, object] = {
        "shortcode": "AB12",
        "title": "Engineer",
        "url": "https://apply.workable.com/j/AB12",
    }
    return json.dumps({"jobs": [base | row]}).encode()


def recruitee(**row: object) -> bytes:
    base: dict[str, object] = {
        "id": 7,
        "title": "Engineer",
        "careers_url": "https://kestrel.recruitee.com/o/engineer",
    }
    return json.dumps({"offers": [base | row]}).encode()


def sr_row(n: int | str, **row: object) -> dict[str, Any]:
    return {"id": str(n), "name": f"Engineer {n}"} | row


# Links


@pytest.mark.parametrize(
    ("url", "reader", "slug", "canonical", "api"),
    [
        (
            "https://apply.workable.com/fictional-robotics/",
            "workable",
            "fictional-robotics",
            "https://apply.workable.com/fictional-robotics",
            "https://apply.workable.com/api/v1/widget/accounts/fictional-robotics?details=true",
        ),
        (
            "https://apply.workable.com/fictional-robotics/j/A1B2C3D4E5/",
            "workable",
            "fictional-robotics",
            "https://apply.workable.com/fictional-robotics",
            "https://apply.workable.com/api/v1/widget/accounts/fictional-robotics?details=true",
        ),
        (
            "https://kestrel.recruitee.com/",
            "recruitee",
            "kestrel",
            "https://kestrel.recruitee.com",
            "https://kestrel.recruitee.com/api/offers/",
        ),
        (
            "https://Kestrel.Recruitee.com/o/python-developer",
            "recruitee",
            "kestrel",
            "https://kestrel.recruitee.com",
            "https://kestrel.recruitee.com/api/offers/",
        ),
        (
            "https://jobs.smartrecruiters.com/Fictional",
            "smartrecruiters",
            "Fictional",
            "https://careers.smartrecruiters.com/Fictional",
            SR_API + "?offset=0&limit=100",
        ),
        (
            "https://careers.smartrecruiters.com/Fictional/743999000000001-engineer",
            "smartrecruiters",
            "Fictional",
            "https://careers.smartrecruiters.com/Fictional",
            SR_API + "?offset=0&limit=100",
        ),
    ],
)
def test_co_src_04_new_board_links_are_recognised(
    url: str, reader: str, slug: str, canonical: str, api: str
) -> None:
    found, found_slug = parse_board_url(url)
    assert (found.name, found_slug) == (reader, slug)
    assert board_url(reader, slug) == canonical
    assert found.api_url(slug) == api
    assert parse_board_url(canonical)[1] == slug


@pytest.mark.parametrize(
    "url",
    [
        "https://apply.workable.com/j/A1B2C3D4E5",  # one job, not a company
        "https://apply.workable.com/api/v1/widget/accounts/x",
        "https://apply.workable.com/",
        "http://apply.workable.com/fictional-robotics",
        "https://www.recruitee.com/",
        "https://api.recruitee.com/c/1",
        "https://app.recruitee.com/",
        "https://careers.recruitee.com/",
        "https://a.b.recruitee.com/",
        "https://kestrel.recruitee.com.evil.example/",
        "https://kestrel.recruitee.com:8443/",
        "https://user@kestrel.recruitee.com/",
        "https://-x.recruitee.com/",
        "https://jobs.smartrecruiters.com/",
        "https://jobs.smartrecruiters.com/../etc",
        "https://smartrecruiters.com/Fictional",
    ],
)
def test_co_src_04_look_alike_links_are_refused(url: str) -> None:
    with pytest.raises(ValueError, match="Not a Greenhouse"):
        parse_board_url(url)


# Parsing the old app's fixtures


def test_co_src_01_workable_reads_the_account_and_refuses_a_script_link() -> None:
    first, second = READERS["workable"].parse(read("workable_account.json"), "fictional")
    assert (first.source_job_id, first.title, first.url) == (
        "A1B2C3D4E5",
        "Python Developer",
        "https://apply.workable.com/j/A1B2C3D4E5",
    )
    assert first.apply_url == "https://apply.workable.com/j/A1B2C3D4E5/apply"
    assert first.text == "Write Python and SQL. Salary $120,000 - $140,000 per year."
    assert first.locations == ("Denver, Colorado, United States",)
    assert first.posted_at == datetime(2026, 12, 1, tzinfo=UTC)
    facts = to_facts(first)
    assert facts["workplace"]["value"] == "remote"
    assert facts["workplace"]["quote"] is None  # a yes/no flag, not the posting's words
    assert facts["employment_type"]["value"] == "full_time"
    assert facts["pay"]["value"]["min"] == "120000"
    # javascript: link refused, the shortlink is used
    assert second.url == "https://apply.workable.com/j/F9G8H7J6K5"
    assert second.apply_url == second.url
    assert second.locations == ("Austin, Texas, United States",)
    assert second.posted_at is None  # created_at is not a posting date
    assert to_facts(second)["workplace"] == {"value": "unknown"}
    assert to_facts(second)["employment_type"]["value"] == "contract"


def test_co_src_01_recruitee_reads_published_offers_only() -> None:
    (job,) = READERS["recruitee"].parse(read("recruitee_offers.json"), "kestrel")
    assert (job.source_job_id, job.title) == ("1201", "Python Developer")
    assert job.url == job.apply_url == "https://kestrel.recruitee.com/o/python-developer"
    assert job.text == "Build APIs in Python .\n\n3 years Python"
    assert job.locations == ("Austin, TX, United States",)
    assert job.posted_at == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert to_facts(job)["workplace"]["value"] == "remote"
    assert to_facts(job)["employment_type"]["value"] == "full_time"


async def test_co_src_01_smartrecruiters_reads_the_list_with_web_links() -> None:
    board = FakeSmartRecruiters([read("smartrecruiters_postings.json")])
    got = await sr_read(board)
    assert board.sent == [SR_API + "?offset=0&limit=100"]
    assert board.detail_sent == [SR_API + "/743999000000001", SR_API + "/743999000000002"]
    first, second = got.postings
    assert first.source_job_id == "743999000000001"
    assert first.title == "Senior Data Engineer"
    # the list's "ref" is an API address; people need the job page
    assert first.url == "https://jobs.smartrecruiters.com/Fictional/743999000000001"
    assert first.apply_url == first.url
    assert first.locations == ("Austin, Texas",)
    assert first.posted_at == datetime(2026, 11, 1, 12, tzinfo=UTC)
    assert first.text == ""  # the list has no job text and this board sent no detail
    assert first.raw["refNumber"] == "REQ-1"
    assert to_facts(first)["workplace"]["value"] == "remote"
    assert to_facts(first)["employment_type"]["value"] == "full_time"
    assert second.title == "<Engineer>"
    assert second.posted_at is None
    assert to_facts(second)["workplace"] == {"value": "unknown"}
    assert got.complete
    assert got.seen_ids == ()


# SmartRecruiters paging and caps


@dataclass
class FakeSmartRecruiters:
    """List pages answer in order; details answer by job id ({} if not given). A number is an
    error status and an exception is raised. Both count against one request budget."""

    pages: list[Any]
    details: dict[str, Any] = field(default_factory=dict)
    budget: int = 1000
    sent: list[str] = field(default_factory=list)
    detail_sent: list[str] = field(default_factory=list)

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None = None) -> bytes:
        assert (method, body) == ("GET", None)
        if len(self.sent) + len(self.detail_sent) >= self.budget:
            raise ReadBudgetSpentError
        if "?" in url:
            self.sent.append(url)
            answer = self.pages.pop(0)
        else:
            self.detail_sent.append(url)
            answer = self.details.get(url.rsplit("/", 1)[1], {})
        if isinstance(answer, int):
            raise BoardReadError(f"http_{answer}")
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()


async def sr_read(
    board: FakeSmartRecruiters, slug: str = "Fictional", known: frozenset[str] = frozenset()
) -> BoardRead:
    paged = READERS["smartrecruiters"].paged
    assert paged is not None
    return await paged(board, slug, known, NOW)


async def test_smartrecruiters_reads_every_page_by_offset() -> None:
    pages = [
        {"totalFound": 150, "content": [sr_row(n) for n in range(100)]},
        {"totalFound": 150, "content": [sr_row(n) for n in range(100, 150)]},
    ]
    board = FakeSmartRecruiters(list(pages))
    got = await sr_read(board)
    assert board.sent == [SR_API + "?offset=0&limit=100", SR_API + "?offset=100&limit=100"]
    assert len(got.postings) == 150
    assert got.complete


async def test_smartrecruiters_stops_at_the_page_cap_and_expires_nothing() -> None:
    rows = [sr_row(n) for n in range(PAGE_SIZE)]
    pages = [
        {"totalFound": 10**6, "content": [sr_row(f"{p}x{r['id']}") for r in rows]}
        for p in range(MAX_PAGES + 5)
    ]
    board = FakeSmartRecruiters(pages)
    got = await sr_read(board)
    assert len(board.sent) == MAX_PAGES == 10
    assert len(got.postings) == MAX_PAGES * PAGE_SIZE
    assert not got.complete


@pytest.mark.parametrize(
    ("pages", "kept"),
    [
        # the list is shorter than it said: cut short
        ([{"totalFound": 2, "content": [sr_row(1)]}, {"totalFound": 2, "content": []}], 1),
        # the list moved between reads: a row came twice
        (
            [
                {"totalFound": 101, "content": [sr_row(n) for n in range(100)]},
                {"totalFound": 101, "content": [sr_row(99)]},
            ],
            100,
        ),
        # an error on page two keeps page one but proves nothing about missing jobs
        ([{"totalFound": 101, "content": [sr_row(n) for n in range(100)]}, 500], None),
    ],
)
async def test_smartrecruiters_a_cut_or_moving_list_is_not_complete(
    pages: list[Any], kept: int | None
) -> None:
    board = FakeSmartRecruiters(pages)
    if kept is None:
        with pytest.raises(BoardReadError):
            await sr_read(board)
        return
    got = await sr_read(board)
    assert len(got.postings) == kept
    assert not got.complete


async def test_smartrecruiters_a_total_that_changes_mid_read_is_not_complete() -> None:
    pages = [
        {"totalFound": 150, "content": [sr_row(n) for n in range(100)]},
        # a job closed while we read: the rest moved up one, so one job was never listed
        {"totalFound": 149, "content": [sr_row(n) for n in range(101, 150)]},
    ]
    got = await sr_read(FakeSmartRecruiters(pages))
    assert (len(got.postings), got.complete) == (149, False)


async def test_smartrecruiters_a_page_larger_than_asked_for_is_refused() -> None:
    rows = [sr_row(n) for n in range(PAGE_SIZE + 1)]
    with pytest.raises(BadExtractionError):
        await sr_read(FakeSmartRecruiters([{"totalFound": PAGE_SIZE + 1, "content": rows}]))


async def test_smartrecruiters_a_spent_budget_keeps_what_was_read() -> None:
    pages = [{"totalFound": 300, "content": [sr_row(f"{p}-{n}") for n in range(100)]} for p in "ab"]
    got = await sr_read(FakeSmartRecruiters(pages, budget=1))
    assert (len(got.postings), got.complete, got.waiting) == (100, False, False)


async def test_smartrecruiters_an_empty_board_is_complete() -> None:
    got = await sr_read(FakeSmartRecruiters([{"totalFound": 0, "content": []}]))
    assert (got.postings, got.complete) == ([], True)


@pytest.mark.parametrize(
    "answer",
    [
        {"totalFound": 5, "content": []},  # says 5 jobs, shows none
        {"totalFound": 1, "content": "oops"},
        {"error": "not found"},
        b"<html>maintenance</html>",
        [sr_row(1)],
    ],
)
async def test_smartrecruiters_unexpected_answers_are_refused(answer: Any) -> None:
    with pytest.raises(BadExtractionError):
        await sr_read(FakeSmartRecruiters([answer]))


@pytest.mark.parametrize("total", ["lots", -5, True, 1e300, None])
async def test_smartrecruiters_an_odd_total_falls_back_to_the_page_size(total: object) -> None:
    board = FakeSmartRecruiters([{"totalFound": total, "content": [sr_row(1), sr_row(2)]}])
    got = await sr_read(board)
    assert (len(got.postings), got.complete, len(board.sent)) == (2, True, 1)


async def test_smartrecruiters_ids_that_could_change_the_link_are_dropped() -> None:
    rows = [sr_row(1), sr_row(2), sr_row(3), sr_row("../../evil"), sr_row("4?x=1")]
    got = await sr_read(FakeSmartRecruiters([{"totalFound": 5, "content": rows}]))
    assert [job.source_job_id for job in got.postings] == ["1", "2", "3"]


async def test_smartrecruiters_slug_is_escaped_in_both_addresses() -> None:
    board = FakeSmartRecruiters([{"totalFound": 1, "content": [sr_row(1)]}])
    got = await sr_read(board, "a.b")
    assert board.sent == [
        "https://api.smartrecruiters.com/v1/companies/a.b/postings?offset=0&limit=100"
    ]
    assert got.postings[0].url == "https://jobs.smartrecruiters.com/a.b/1"
    assert board.detail_sent == ["https://api.smartrecruiters.com/v1/companies/a.b/postings/1"]
    assert detail_url("a/../b?x=1", "1") == (
        "https://api.smartrecruiters.com/v1/companies/a%2F..%2Fb%3Fx%3D1/postings/1"
    )


# SmartRecruiters job text, one detail request per new job


def sr_detail(**sections: object) -> dict[str, Any]:
    return {"jobAd": {"sections": {key: {"text": text} for key, text in sections.items()}}}


async def test_co_src_01_smartrecruiters_reads_the_text_of_each_new_job() -> None:
    page = read("smartrecruiters_postings.json")
    detail = json.loads(read("smartrecruiters_posting.json"))
    got = await sr_read(FakeSmartRecruiters([page], {"743999000000001": detail}))
    first, second = got.postings
    assert first.text == (
        "Company Description\nFictional Robotics builds pretend robots.\n\n"
        "Job Description\nBuild data pipelines in Python & SQL.\nRate: $70/hr C2C\n\n"
        "Qualifications\nFive years of data work."
    )
    facts = to_facts(first)
    assert facts["pay"]["value"]["min"] == "70"
    assert facts["pay"]["value"]["period"] == "hour"
    assert facts["tax_terms"]["value"] == ["c2c"]
    assert facts["workplace"]["value"] == "remote"  # the list's facts are kept
    assert (first.title, first.url) == (
        "Senior Data Engineer",
        "https://jobs.smartrecruiters.com/Fictional/743999000000001",
    )
    assert second.text == ""
    assert got.complete


async def test_smartrecruiters_stored_jobs_get_no_detail_request_and_are_marked_seen() -> None:
    board = FakeSmartRecruiters([{"totalFound": 3, "content": [sr_row(1), sr_row(2), sr_row(3)]}])
    got = await sr_read(board, known=frozenset({"1", "3"}))
    assert board.detail_sent == [SR_API + "/2"]
    assert [job.source_job_id for job in got.postings] == ["2"]
    assert got.seen_ids == ("1", "3")
    assert got.complete


async def test_smartrecruiters_a_budget_spent_on_details_keeps_the_list() -> None:
    rows = [sr_row(n) for n in range(4)]
    details = {str(n): sr_detail(jobDescription=f"<p>Job {n}</p>") for n in range(4)}
    board = FakeSmartRecruiters([{"totalFound": 4, "content": rows}], details, budget=3)
    got = await sr_read(board)
    assert len(board.detail_sent) == 2
    assert [job.text for job in got.postings] == ["Job 0", "Job 1", "", ""]
    assert got.complete  # the whole list was read; only some texts are missing
    assert got.waiting  # jobs 2 and 3 get their text soon


async def test_smartrecruiters_details_go_newest_first_and_undated_last() -> None:
    rows = [
        sr_row("old", releasedDate="2026-10-01T00:00:00Z"),
        sr_row("undated"),
        sr_row("new", releasedDate="2026-12-08T00:00:00Z"),
        sr_row("mid", releasedDate="2026-11-15T00:00:00Z"),
    ]
    board = FakeSmartRecruiters([{"totalFound": 4, "content": rows}], budget=3)
    got = await sr_read(board)
    assert board.detail_sent == [SR_API + "/new", SR_API + "/mid"]
    assert len(got.postings) == 4  # the other two wait for a later read, with no text


async def test_smartrecruiters_a_closed_job_is_dropped() -> None:
    page = {"totalFound": 2, "content": [sr_row(1), sr_row(2)]}
    got = await sr_read(FakeSmartRecruiters([page], {"1": 404}))
    assert [job.source_job_id for job in got.postings] == ["2"]


@pytest.mark.parametrize("status", [429, 503])
async def test_smartrecruiters_a_slow_down_on_a_detail_stops_the_read(status: int) -> None:
    page = {"totalFound": 2, "content": [sr_row(1), sr_row(2)]}
    with pytest.raises(BoardReadError, match=f"http_{status}"):
        await sr_read(FakeSmartRecruiters([page], {"1": status}))


@pytest.mark.parametrize(
    "error", [500, 403, httpx2.ReadTimeout("slow"), httpx2.ConnectError("down")]
)
async def test_smartrecruiters_one_broken_detail_keeps_the_board_read(error: Any) -> None:
    """A posting whose page always fails must not fail every read and pause the whole board."""
    page = {"totalFound": 3, "content": [sr_row(n) for n in (1, 2, 3)]}
    details = {"1": sr_detail(jobDescription="<p>One</p>"), "2": error}
    details["3"] = sr_detail(jobDescription="<p>Three</p>")
    got = await sr_read(FakeSmartRecruiters([page], details))
    assert got.complete
    assert {job.source_job_id: job.text for job in got.postings} == {
        "1": "One",
        "2": "",  # asked for again on the next read
        "3": "Three",
    }


@pytest.mark.parametrize(
    "detail",
    [
        b"<html>maintenance</html>",
        b"NaN",
        [1, 2],
        "text",
        {"jobAd": "oops"},
        {"jobAd": {"sections": ["a"]}},
        {"jobAd": {"sections": {"jobDescription": "<p>x</p>"}}},
        sr_detail(jobDescription=["<p>x</p>"], qualifications={"a": 1}, companyDescription=None),
        sr_detail(jobDescription=True),
        sr_detail(jobDescription="<script></script><style></style>"),
    ],
)
async def test_co_src_05_smartrecruiters_odd_details_give_no_text_not_a_crash(
    detail: Any,
) -> None:
    page = {"totalFound": 1, "content": [sr_row(1)]}
    got = await sr_read(FakeSmartRecruiters([page], {"1": detail}))
    (job,) = got.postings
    assert (job.text, job.title, got.complete) == ("", "Engineer 1", True)


async def test_h6_smartrecruiters_hostile_detail_html_is_cleaned_and_capped() -> None:
    page = {"totalFound": 2, "content": [sr_row(1), sr_row(2)]}
    script = sr_detail(
        jobDescription='<script>alert("x")</script><p onclick="x()">Real text</p><img src=x>'
    )
    huge = "<a" * 200_000 + "b" * 200_000
    flood = sr_detail(
        companyDescription=huge,
        jobDescription=huge,
        qualifications=huge,
        additionalInformation=huge,
    )
    started = time.monotonic()
    got = await sr_read(FakeSmartRecruiters([page], {"1": script, "2": flood}))
    assert time.monotonic() - started < 5
    cleaned, capped = got.postings
    assert "<" not in cleaned.text
    assert "onclick" not in cleaned.text
    assert "Real text" in cleaned.text
    assert 0 < len(capped.text) <= MAX_TEXT


# Hostile answers


@pytest.mark.parametrize(
    ("row", "url", "apply"),
    [
        (
            {
                "url": "https://evil.example/j/AB12",
                "shortlink": "https://apply.workable.com/j/AB12",
            },
            "https://apply.workable.com/j/AB12",
            "https://apply.workable.com/j/AB12",
        ),
        ({"url": "https://apply.workable.com.evil.example/j/AB12"}, None, None),
        ({"url": "https://apply.workable.com\\@evil.example/j/AB12"}, None, None),
        ({"url": "https://user@apply.workable.com/j/AB12"}, None, None),
        ({"url": "http://apply.workable.com/j/AB12"}, None, None),
        ({"url": "https://[::1/j/AB12"}, None, None),
        (
            {"application_url": "javascript:alert(1)"},
            "https://apply.workable.com/j/AB12",
            "https://apply.workable.com/j/AB12",
        ),
        (
            {"application_url": "https://evil.example/apply"},
            "https://apply.workable.com/j/AB12",
            "https://apply.workable.com/j/AB12",
        ),
    ],
)
def test_co_src_05_workable_links_must_stay_on_workable(
    row: dict[str, object], url: str | None, apply: str | None
) -> None:
    if url is None:
        with pytest.raises(BadExtractionError):  # the only job lost its link
            READERS["workable"].parse(workable(**row), "fictional")
        return
    (job,) = READERS["workable"].parse(workable(**row), "fictional")
    assert (job.url, job.apply_url) == (url, apply)


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "https://kestrel.recruitee.com.evil.example/o/x",
        "https://evil.example/o/x",
        "https://recruitee.com.evil.example/o/x",
        "data:text/html,hi",
        "https://app.recruitee.com/o/x",
        "https://api.recruitee.com/o/x",
        "https://.recruitee.com/o/x",
        "https://other.recruitee.com/o/x",
        "https://kestrel.recruitee.com./o/x",
    ],
)
def test_co_src_05_recruitee_links_must_stay_on_recruitee(link: str) -> None:
    with pytest.raises(BadExtractionError):
        READERS["recruitee"].parse(recruitee(careers_url=link), "kestrel")


@pytest.mark.parametrize(
    ("reader", "body"),
    [
        (
            "workable",
            workable(
                telecommuting="yes",
                published_on=5,
                city={"a": 1},
                employment_type=["Contract"],
                description=7,
            ),
        ),
        (
            "recruitee",
            recruitee(
                remote="true",
                published_at=["x"],
                city=3,
                employment_type_code={"a": 1},
                description=None,
            ),
        ),
        ("workable", workable(published_on="not a date", state="  ")),
        ("recruitee", recruitee(published_at="2026-13-45 99:00:00 UTC")),
    ],
)
def test_co_src_05_odd_types_become_unknown_not_a_crash(reader: str, body: bytes) -> None:
    (job,) = READERS[reader].parse(body, "kestrel")
    facts = to_facts(job)
    assert job.posted_at is None
    assert job.locations == ()
    assert facts["workplace"] == {"value": "unknown"}
    assert facts["employment_type"] == {"value": "unknown"}


async def test_co_src_05_smartrecruiters_odd_types_become_unknown() -> None:
    row = sr_row(1, location="Austin", releasedDate=12, typeOfEmployment="Full-time", name="  T  ")
    got = await sr_read(FakeSmartRecruiters([{"totalFound": 1, "content": [row, "x", 5]}]))
    (job,) = got.postings
    assert job.title == "T"
    assert (job.locations, job.posted_at) == ((), None)
    assert to_facts(job)["workplace"] == {"value": "unknown"}
    assert to_facts(job)["employment_type"] == {"value": "unknown"}


@pytest.mark.parametrize(
    ("reader", "body"),
    [
        ("workable", b"<html>maintenance</html>"),
        ("workable", b'{"jobs": "oops"}'),
        ("workable", b"[]"),
        ("recruitee", b'{"offers": {"a": 1}}'),
        ("recruitee", b'{"error": "not found"}'),
        ("recruitee", b"NaN"),
    ],
)
def test_co_src_05_unexpected_answers_are_refused(reader: str, body: bytes) -> None:
    with pytest.raises(BadExtractionError):
        READERS[reader].parse(body, "kestrel")


def test_recruitee_skips_unpublished_and_keeps_offers_with_no_status() -> None:
    body = json.dumps(
        {
            "offers": [
                {"id": 1, "title": "A", "careers_url": "https://k.recruitee.com/o/a"},
                {
                    "id": 2,
                    "title": "B",
                    "careers_url": "https://k.recruitee.com/o/b",
                    "status": "draft",
                },
                {
                    "id": 3,
                    "title": "C",
                    "careers_url": "https://k.recruitee.com/o/c",
                    "status": "published",
                },
            ]
        }
    ).encode()
    assert [job.title for job in READERS["recruitee"].parse(body, "k")] == ["A", "C"]


def test_nul_bytes_and_broken_characters_are_removed() -> None:
    body = workable(title="A\u0000B \ud800")
    (job,) = READERS["workable"].parse(body, "fictional")
    assert job.title == "AB"
    assert "\x00" not in json.dumps(job.raw)


async def test_h6_hostile_200k_strings_finish_fast() -> None:
    huge = "<" * 200_000
    started = time.monotonic()
    (w,) = READERS["workable"].parse(
        workable(title=huge, description="<a" * 100_000, city=huge, published_on=huge), "fictional"
    )
    (r,) = READERS["recruitee"].parse(
        recruitee(title=huge, description=huge, requirements="<b" * 100_000, published_at=huge),
        "kestrel",
    )
    got = await sr_read(
        FakeSmartRecruiters(
            [
                {
                    "totalFound": 1,
                    "content": [sr_row(1, name=huge, releasedDate=huge, location={"city": huge})],
                }
            ]
        )
    )
    assert time.monotonic() - started < 2
    assert (w.title, r.title, got.postings[0].title) == (huge, huge, huge)
    assert (w.posted_at, r.posted_at, got.postings[0].posted_at) == (None, None, None)
    assert w.locations == (huge,)
    with pytest.raises(BadExtractionError):  # a 200k-character link is no link
        READERS["workable"].parse(
            workable(url="https://apply.workable.com/j/" + "a" * 200_000), "fictional"
        )


# Through the service and its safe fetcher


PUBLIC_IP = "93.184.216.34"


async def resolver(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


def task_for(board_id: UUID) -> Task:
    return Task(
        1, service.TASK_KIND, f"board:{board_id}", None, None, {"board_id": str(board_id)}, 1, 8, 1
    )


def stored(admin_db: str, board_id: UUID) -> tuple[Any, ...]:
    with psycopg.connect(admin_db) as conn:
        board = conn.execute(
            "SELECT reader, url, host, fail_count, last_ok_at IS NOT NULL FROM boards"
            " WHERE id = %s",
            (board_id,),
        ).fetchone()
        jobs = conn.execute(
            "SELECT url FROM jobs WHERE board_id = %s ORDER BY url", (board_id,)
        ).fetchall()
    assert board is not None
    return (*board, [url for (url,) in jobs])


@pytest.mark.parametrize(
    ("link", "fixture", "reader", "canonical", "host", "job_urls"),
    [
        (
            "https://apply.workable.com/{slug}/",
            "workable_account.json",
            "workable",
            "https://apply.workable.com/{slug}",
            "apply.workable.com",
            [
                "https://apply.workable.com/j/A1B2C3D4E5",
                "https://apply.workable.com/j/F9G8H7J6K5",
            ],
        ),
        (
            "https://{slug}.recruitee.com/o/python-developer",
            "recruitee_offers.json",
            "recruitee",
            "https://{slug}.recruitee.com",
            "{slug}.recruitee.com",
            ["https://{slug}.recruitee.com/o/python-developer"],
        ),
    ],
)
async def test_co_src_05_one_request_boards_are_read_through_the_safe_fetcher(
    ingest_pool: AsyncConnectionPool,
    admin_db: str,
    link: str,
    fixture: str,
    reader: str,
    canonical: str,
    host: str,
    job_urls: list[str],
) -> None:
    slug = f"fictional{uuid7().hex[-12:]}"
    board_id = await service.add_board(
        ingest_pool, link.format(slug=slug), f"Fictional {slug}", "normal"
    )
    sent: list[tuple[str, str, str]] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append((request.method, str(request.url), request.headers["host"]))
        body = read(fixture).replace(b"kestrel", slug.encode())  # links on this board's site
        return httpx2.Response(200, content=body, headers={"content-type": "application/json"})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    await service.make_read_board(ingest_pool, client, resolver, pause=0)(task_for(board_id))
    api = READERS[reader].api_url(slug)
    assert [(m, h) for m, _, h in sent] == [("GET", httpx2.URL(api).host)]
    assert sent[0][1].replace(PUBLIC_IP, httpx2.URL(api).host) == api  # pinned to the checked IP
    assert stored(admin_db, board_id) == (
        reader,
        canonical.format(slug=slug),
        host.format(slug=slug),
        0,
        True,
        [url.format(slug=slug) for url in job_urls],
    )


async def test_co_src_05_a_smartrecruiters_board_is_read_page_by_page(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    slug = f"Fictional{uuid7().hex[-12:]}"
    board_id = await service.add_board(
        ingest_pool, f"https://jobs.smartrecruiters.com/{slug}", f"Fictional {slug}", "normal"
    )
    sent: list[str] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        assert request.method == "GET"
        assert request.headers["host"] == "api.smartrecruiters.com"
        if "offset" not in request.url.params:  # one job's detail
            sent.append(request.url.path.rsplit("/", 1)[1])
            return httpx2.Response(200, json=sr_detail(jobDescription="<p>Rate: $70/hr C2C</p>"))
        sent.append(str(request.url.params))
        offset = int(request.url.params["offset"])
        rows = [sr_row(f"{slug}{n}") for n in range(offset, min(offset + 100, 130))]
        return httpx2.Response(200, json={"totalFound": 130, "content": rows})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    read_board = service.make_read_board(ingest_pool, client, resolver, pause=0)
    await read_board(task_for(board_id))
    # 2 list pages, then job texts until the 60-request budget is spent
    assert sent[:2] == ["offset=0&limit=100", "offset=100&limit=100"]
    assert sent[2:] == [f"{slug}{n}" for n in range(service.MAX_REQUESTS - 2)]
    source, url, host, fails, ok, jobs = stored(admin_db, board_id)
    assert (source, url, host, fails, ok) == (
        "smartrecruiters",
        f"https://careers.smartrecruiters.com/{slug}",
        "api.smartrecruiters.com",
        0,
        True,
    )
    assert len(jobs) == 130  # a job the budget did not reach is kept, with no text
    assert all(job.startswith(f"https://jobs.smartrecruiters.com/{slug}/") for job in jobs)
    with psycopg.connect(admin_db) as conn:
        texts = conn.execute(
            "SELECT j.raw_text, f.facts FROM jobs j LEFT JOIN job_facts f ON f.job_id = j.id"
            " WHERE j.board_id = %s AND j.source_job_id = %s",
            (board_id, f"{slug}0"),
        ).fetchone()
        empty = conn.execute(
            "SELECT count(*) FROM jobs WHERE board_id = %s AND raw_text = ''", (board_id,)
        ).fetchone()
    assert texts is not None
    assert texts[0] == "Rate: $70/hr C2C"
    assert texts[1]["pay"]["value"]["min"] == "70"
    assert texts[1]["tax_terms"]["value"] == ["c2c"]
    assert empty == (130 - (service.MAX_REQUESTS - 2),)

    # Next read: stored jobs with text get no request; those stored without text get theirs.
    details = service.MAX_REQUESTS - 2
    for start in (details, 2 * details):
        sent.clear()
        await read_board(task_for(board_id))
        assert sent[:2] == ["offset=0&limit=100", "offset=100&limit=100"]
        assert sent[2:] == [f"{slug}{n}" for n in range(start, min(start + details, 130))]
    with psycopg.connect(admin_db) as conn:
        backfilled = conn.execute(
            "SELECT f.facts FROM jobs j JOIN job_facts f ON f.job_id = j.id"
            " WHERE j.board_id = %s AND j.source_job_id = %s",
            (board_id, f"{slug}{details}"),
        ).fetchone()
        empty = conn.execute(
            "SELECT count(*) FROM jobs WHERE board_id = %s AND raw_text = ''", (board_id,)
        ).fetchone()
    assert backfilled is not None
    assert backfilled[0]["pay"]["value"]["min"] == "70"
    assert backfilled[0]["tax_terms"]["value"] == ["c2c"]
    assert empty == (0,)

    sent.clear()
    await read_board(task_for(board_id))  # every job has its text now: the list only
    assert sent == ["offset=0&limit=100", "offset=100&limit=100"]
    assert stored(admin_db, board_id)[3:] == (0, True, jobs)


def test_the_seed_list_has_no_unreadable_board() -> None:
    rows = json.loads((Path(__file__).parents[4] / "infra/seed/boards.json").read_text())
    for row in rows:
        if "reader" in row:
            # A careers site cannot be told from its link: the row names its reader.
            assert row["reader"] in CHOSEN_READERS
            reader, slug = reader_for_board(row["reader"], row["url"])
            assert board_url(reader.name, slug) == row["url"]
        else:
            parse_board_url(row["url"])
    assert len(rows) == 266
    # One board per company: a second list of the same jobs would only make copies.
    companies = [row["company"] for row in rows]
    assert len(set(companies)) == len(companies)
