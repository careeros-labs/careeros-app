"""Gem job boards (jobs.gem.com). Answers are untrusted; fixtures are fictional."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import RawJob
from careeros_api.sources.readers import READERS, BadExtractionError, board_url, parse_board_url

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 10, 15, 30, tzinfo=UTC)


def parse(body: bytes) -> list[RawJob]:
    return READERS["gem"].parse(body, "fictional-robotics")


@pytest.mark.parametrize(
    "url",
    [
        "https://jobs.gem.com/fictional-robotics",
        "https://jobs.gem.com/fictional-robotics/",
        "https://jobs.gem.com/fictional-robotics/Z2VtOmZpY3Rpb25hbDE",
    ],
)
def test_c3_a_gem_board_link_becomes_its_board(url: str) -> None:
    reader, slug = parse_board_url(url)
    assert (reader.name, slug) == ("gem", "fictional-robotics")
    assert board_url("gem", slug) == "https://jobs.gem.com/fictional-robotics"
    assert reader.api_url(slug) == (
        "https://api.gem.com/job_board/v0/fictional-robotics/job_posts/"
    )


def test_c3_a_gem_board_gives_full_text_places_and_first_published_time() -> None:
    first, second = parse((FIXTURES / "gem_job_posts.json").read_bytes())
    assert first.source_job_id == "Z2VtOmZpY3Rpb25hbDE"
    assert first.title == "Data Engineer (Contract)"
    assert first.url == "https://jobs.gem.com/fictional-robotics/Z2VtOmZpY3Rpb25hbDE"
    assert first.apply_url == first.url
    assert first.text.startswith("Build pipelines for Fictional Robotics.")
    assert first.locations == ("Austin, United States", "Remote, United States")
    # first_published_at, not updated_at: an edit is not a new posting
    assert first.posted_at == datetime(2026, 12, 2, 9, 30, tzinfo=UTC)
    # Without plain text the HTML is turned into text.
    assert second.text == "Help our customers."
    assert second.posted_at is None


def test_h1_gem_workplace_and_employment_are_its_own_fields_without_a_quote() -> None:
    first, second = parse((FIXTURES / "gem_job_posts.json").read_bytes())
    facts = [to_facts(job, "Fictional Robotics") for job in (first, second)]
    assert [f["workplace"]["value"] for f in facts] == ["hybrid", "onsite"]
    assert [f["employment_type"]["value"] for f in facts] == ["contract", "full_time"]
    assert first.workplace_quote is None


LINK = "https://jobs.gem.com/fictional-robotics/1"


@pytest.mark.parametrize(
    "row",
    [
        {"location_type": "moon_base", "employment_type": 7, "first_published_at": "soon"},
        {"offices": "Austin", "location": ["x"], "content_plain": {"a": 1}},
    ],
)
def test_odd_gem_rows_become_unknown_not_a_crash(row: dict[str, object]) -> None:
    body = json.dumps([{"id": "1", "title": "Engineer", "absolute_url": LINK} | row]).encode()
    (job,) = parse(body)
    assert (job.workplace, job.posted_at, job.locations, job.text) == (None, None, (), "")
    facts = to_facts(job, "Fictional Robotics")
    assert facts["workplace"]["value"] == facts["employment_type"]["value"] == "unknown"


def test_h6_a_gem_job_with_a_script_link_is_dropped() -> None:
    rows = [
        {"id": "1", "title": "Engineer", "absolute_url": "javascript:alert(1)"},
        {"id": "2", "title": "Analyst", "absolute_url": LINK},
        {"id": "3", "title": "Designer", "absolute_url": LINK},
    ]
    assert [job.source_job_id for job in parse(json.dumps(rows).encode())] == ["2", "3"]


def test_a_gem_answer_that_is_not_a_list_is_a_bad_read() -> None:
    with pytest.raises(BadExtractionError):
        parse(b'{"error": "not found"}')
