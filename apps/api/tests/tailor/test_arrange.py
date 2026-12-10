"""CO-TLR-01, made by rules from the person's own lines: a short summary for this job that names
only the job's required skills the resume itself shows, citing the lines that show them. It must
pass the case-blind check (drafting.supported_by) or it is not offered. All people are made up."""

import pytest

from careeros_api.tailor import drafting
from careeros_api.tailor.arrange import summary_edit
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import KEY, setup
from tests.tailor.test_versions import Pools, draft

LINES = [
    "Ravi Kumar",
    "ravi@example.com",
    "Experience",
    "Data Engineer, Example Bank, 2021 - 2024",
    "- Built nightly Airflow pipelines in Python",
    "- Tuned Spark jobs that load Postgres",
    "Skills",
    "Kafka, SQL",
]
JOB = "Requirements:\n- Python and Spark\n- Airflow\n- Snowflake\nNice to have:\n- Kafka"


def test_co_tlr_01_the_summary_names_only_required_skills_the_resume_shows() -> None:
    edit = summary_edit(JOB, "Example Health", LINES)
    assert edit is not None
    assert edit.action == "add"
    assert edit.line_n == 2  # right after the name and contact lines
    assert edit.text.endswith(": skills this job asks for, each shown below.")
    for skill in ("Python", "Spark", "Airflow"):
        assert skill in edit.text
    assert "Snowflake" not in edit.text  # asked for, not shown: never claimed
    assert "Kafka" not in edit.text  # shown, but only nice to have
    assert edit.evidence == [5, 6]  # the lines that show them, each once
    source = "\n".join(LINES[n - 1] for n in edit.evidence)
    assert drafting.supported_by(edit.text, source)


def test_co_tlr_01_no_summary_from_fewer_than_two_shown_skills() -> None:
    assert summary_edit("Requirements:\n- Snowflake\n- Python", None, LINES) is None
    assert summary_edit(JOB, None, ["Experience", "- Built Airflow pipelines"]) is None


@pytest.mark.anyio
async def test_co_tlr_01_a_draft_offers_the_summary_first_with_its_proof(
    pools: Pools, world: World
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        document = await draft(client, pools, await setup(client, pools[0], "Airflow and SQL."))

    first = document["changes"][0]
    assert (first["before"], first["after"]) == (
        None,
        "SQL and Airflow: skills this job asks for, each shown below.",
    )
    assert [p["line_n"] for p in first["proof"]] == [5, 6]
