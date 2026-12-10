"""Each board reader turns its ATS's JSON into jobs, and refuses answers it cannot trust."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import RawJob
from careeros_api.sources.readers import READERS, BadExtractionError, parse_board_url

FIXTURES = Path(__file__).parent / "fixtures"


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_co_src_01_greenhouse_unescapes_text_and_uses_first_published() -> None:
    first, second = READERS["greenhouse"].parse(read("greenhouse_board.json"), "fictional")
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
    contract, office = READERS["lever"].parse(read("lever_postings.json"), "fictional")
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
    jobs = READERS["ashby"].parse(read("ashby_board.json"), "fictional")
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
        READERS[reader].parse(body, "kestrel")


def test_co_src_05_non_web_job_links_are_refused() -> None:
    with pytest.raises(BadExtractionError):
        READERS["greenhouse"].parse(read("bad_link.json"), "fictional")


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


def _terms(text: str) -> dict[str, Any]:
    job = RawJob(source_job_id="1", title="Data Engineer", url="https://example.com/1", text=text)
    fact: dict[str, Any] = to_facts(job)["tax_terms"]
    return fact


@pytest.mark.parametrize(
    ("text", "terms", "quote"),
    [
        ("Rate $70/hr. C2C or W2.", ["c2c", "w2"], "C2C or W2."),
        ("Open to corp-to-corp and 1099.", ["1099", "c2c"], "Open to corp-to-corp and 1099."),
        ("W2 only. No C2C.", ["no_c2c", "w2_only"], "W2 only."),
        ("Only W-2 candidates.", ["w2_only"], "Only W-2 candidates."),
        ("This is a non-C2C role. Paid on W2.", ["no_c2c", "w2"], "This is a non-C2C role."),
    ],
)
def test_co_tax_01_tax_terms_come_with_the_sentence_that_says_them(
    text: str, terms: list[str], quote: str
) -> None:
    fact = _terms(text)
    assert fact["value"] == terms
    assert fact["quote"] == quote
    assert fact["source"] == "rules"


@pytest.mark.parametrize(
    "text",
    ["Full-time role with benefits.", "Suite 10990, Dallas.", "We use W2Q tooling.", ""],
)
def test_co_tax_01_no_stated_terms_is_unknown(text: str) -> None:
    assert _terms(text) == {"value": "unknown"}


def test_co_tax_01_lever_posting_reads_w2_or_c2c() -> None:
    contract, _ = READERS["lever"].parse(read("lever_postings.json"), "fictional")
    assert to_facts(contract)["tax_terms"]["value"] == ["c2c", "w2"]


@pytest.mark.parametrize(
    ("text", "terms"),
    [
        ("C2C not available.", ["no_c2c"]),
        ("We cannot do C2C.", ["no_c2c"]),
        ("C2C candidates need not apply.", ["no_c2c"]),
        ("This role is W2. C2C is not an option.", ["no_c2c", "w2"]),
        ("Not open to C2C.", ["no_c2c"]),
        ("C2C is NOT accepted.", ["no_c2c"]),
        ("No C2C or 1099.", ["no_c2c"]),
        ("No C2C/1099.", ["no_c2c"]),
        ("1099 not available.", None),
        # "W2 only" is plainly allowed next to the refusal, as in "1099 only, no W2".
        ("W2 only, no C2C.", ["no_c2c", "w2"]),
        ("Sorry, C2C, 1099 not accepted.", ["no_c2c"]),
        ("C2C: No", ["no_c2c"]),
        ("No C2C, 1099 or W2.", ["no_c2c"]),
        ("No C2C, 1099, or third parties.", ["no_c2c"]),
        ("We do not work with C2C, 1099 or vendors.", ["no_c2c"]),
        ("Only W2 (no C2C, no 1099).", ["no_c2c", "w2_only"]),
        ("Employment: C2C, W2", ["c2c", "w2"]),
        ("W2 or C2C, no third-party vendors.", None),
        ("Tax terms: C2C or W2 only.", ["c2c", "w2"]),
        ("Not only W2 but also C2C candidates are welcome.", ["c2c", "w2"]),
        ("We are not able to work with C2C at this time.", ["no_c2c"]),
        ("No C2C restrictions for this contract: corp-to-corp and W2 are both fine.", None),
        ("H1B and C2C candidates are welcome.", ["c2c"]),
        ("We do not sponsor, W2 or C2C welcome.", None),
        ("Must be on our W2 (no corp-to-corp).", ["no_c2c", "w2"]),
        ("W2 or C2C.", ["c2c", "w2"]),
        ("1099 ok.", ["1099"]),
        ("Unable to accept C2C.", ["no_c2c"]),
        ("Contract (W2/C2C).", ["c2c", "w2"]),
        ("Only W2 candidates.", ["w2_only"]),
        ("No third parties. C2C ok.", ["c2c"]),
        ("Form W-2 provided at year end.", None),
        ("We do not sponsor; W2 or C2C welcome.", ["c2c", "w2"]),
        ("C2C ok for most roles. No C2C for this client.", None),
        ("Candidates who need sponsorship will not be considered for this W2 role.", None),
    ],
)
def test_h1_tax_terms_never_read_a_refusal_as_yes(text: str, terms: list[str] | None) -> None:
    assert _terms(text).get("value") == (terms or "unknown")


@pytest.mark.parametrize(
    ("title", "terms"),
    [
        ("Senior Java Developer \u2013 Hybrid Dallas TX \u2013 Only W2", ["w2_only"]),
        ("Java Developer (C2C/W2)", ["c2c", "w2"]),
        ("Data Engineer | No C2C", ["no_c2c"]),
        ("W2 Payroll Specialist", None),
        ("1099 Tax Reporting Analyst", None),
        ("C2C Sales Recruiter", None),
        ("Data Engineer", None),
    ],
)
def test_co_tax_01_the_title_counts_only_when_it_states_terms(
    title: str, terms: list[str] | None
) -> None:
    job = RawJob(source_job_id="1", title=title, url="https://example.com/1", text="Spark jobs.")
    assert to_facts(job)["tax_terms"]["value"] == (terms or "unknown")


def test_co_ing_11_pay_comes_from_the_text_when_the_board_has_none() -> None:
    job = RawJob(
        source_job_id="1", title="Java Developer", url="https://e.x/1", text="Rate: $70/hr C2C."
    )
    assert to_facts(job)["pay"] == {
        "value": {
            "min": "70",
            "max": None,
            "currency": "USD",
            "period": "hour",
            "raw_text": "$70/hr",
        },
        "quote": "$70/hr",
        "source": "rules",
        "confidence": 0.9,
    }
