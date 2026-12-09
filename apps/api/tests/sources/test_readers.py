"""Each board reader turns its ATS's JSON into jobs, and refuses answers it cannot trust."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from careeros_api.jobs.facts import to_facts
from careeros_api.sources.readers import READERS, BadExtractionError, parse_board_url

FIXTURES = Path(__file__).parent / "fixtures"


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_co_src_01_greenhouse_unescapes_text_and_uses_first_published() -> None:
    first, second = READERS["greenhouse"].parse(read("greenhouse_board.json"))
    assert first.source_job_id == "4012001"
    assert first.text == "Build pipelines on AWS.\nPython\nSpark"
    assert first.posted_at == datetime(2026, 12, 1, 20, 4, 5, tzinfo=UTC)
    assert second.posted_at is None
    assert to_facts(first)["workplace"] == {
        "value": "remote",
        "quote": "Remote - United States",
        "source": "rules",
        "confidence": 0.9,
    }
    assert to_facts(second)["workplace"] == {"value": "unknown"}


def test_co_src_01_lever_keeps_lists_pay_and_workplace() -> None:
    contract, office = READERS["lever"].parse(read("lever_postings.json"))
    assert "Requirements" in contract.text
    assert "Spring Boot" in contract.text
    assert "W2 or C2C." in contract.text
    assert contract.locations == ("Dallas, TX", "Austin, TX")
    facts = to_facts(contract)
    assert facts["workplace"]["value"] == "hybrid"
    assert facts["employment_type"]["value"] == "contract"
    assert facts["pay"]["value"] == {
        "min": "70",
        "max": "85",
        "currency": "USD",
        "period": "hour",
        "raw_text": "70-85 USD per-hour-wage",
    }
    assert to_facts(office)["pay"] == {"value": "unknown"}
    assert to_facts(office)["employment_type"]["value"] == "full_time"


def test_co_src_01_ashby_skips_unlisted_jobs_and_reads_salary() -> None:
    jobs = READERS["ashby"].parse(read("ashby_board.json"))
    assert [job.title for job in jobs] == ["React Engineer", "Platform Lead"]
    react, lead = jobs
    assert react.locations == ("Remote - United States", "Canada")
    assert to_facts(react)["workplace"]["value"] == "remote"
    assert react.pay is not None
    assert (react.pay.min, react.pay.max, react.pay.period) == (Decimal(60), Decimal(75), "hour")
    assert lead.text == "Lead the platform group."
    assert to_facts(lead)["pay"]["value"]["currency"] == "EUR"
    assert to_facts(lead)["pay"]["value"]["period"] == "year"


@pytest.mark.parametrize(
    ("body", "reader"),
    [
        (b"<html>maintenance</html>", "greenhouse"),
        (b'{"jobs": "oops"}', "greenhouse"),
        (b'{"error": "not found"}', "lever"),
    ],
)
def test_co_src_05_unexpected_answers_are_refused(body: bytes, reader: str) -> None:
    with pytest.raises(BadExtractionError):
        READERS[reader].parse(body)


def test_co_src_05_non_web_job_links_are_refused() -> None:
    with pytest.raises(BadExtractionError):
        READERS["greenhouse"].parse(read("bad_link.json"))


@pytest.mark.parametrize(
    ("url", "reader", "slug"),
    [
        ("https://boards.greenhouse.io/examplebank", "greenhouse", "examplebank"),
        ("https://job-boards.greenhouse.io/examplebank/jobs/1", "greenhouse", "examplebank"),
        ("https://jobs.lever.co/examplehealth", "lever", "examplehealth"),
        ("https://jobs.ashbyhq.com/examplecorp/", "ashby", "examplecorp"),
    ],
)
def test_board_links_are_recognised(url: str, reader: str, slug: str) -> None:
    found, found_slug = parse_board_url(url)
    assert (found.name, found_slug) == (reader, slug)


@pytest.mark.parametrize(
    "url",
    [
        "http://jobs.lever.co/examplehealth",
        "https://jobs.lever.co:8443/examplehealth",
        "https://evil.example.com/examplehealth",
        "https://jobs.lever.co/../../etc",
    ],
)
def test_other_links_are_not_boards(url: str) -> None:
    with pytest.raises(ValueError, match="Not a Greenhouse"):
        parse_board_url(url)
