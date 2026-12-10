"""CO-TLR-01, made by rules from the person's own lines: a short summary for this job that names
only the job's required skills the resume itself shows, citing the lines that show them. It must
pass the case-blind check (drafting.supported_by) or it is not offered. All people are made up."""

from itertools import combinations

import pytest

from careeros_api.tailor import drafting
from careeros_api.tailor.arrange import Move, apply_moves, move_edits, summary_edit
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import KEY, RESUME, setup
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
    # A resume line the employer reads: about the person, never about the tailoring.
    assert edit.text.endswith(", used in the roles below.")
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
        "SQL and Airflow, used in the roles below.",
    )
    assert [p["line_n"] for p in first["proof"]] == [5, 6]


TWO_JOBS = [
    "Ravi Kumar",
    "ravi@example.com",
    "Experience",
    "Data Engineer, Example Bank, 2021 - 2024",
    "- Wrote SQL reports for finance",
    "- Tuned Spark jobs",
    "- Built Airflow pipelines with Spark",
    "Engineer, Example Shop, 2018 - 2021",
    "- Built Airflow DAGs",
    "- Answered tickets",
]
SPARK_AIRFLOW = "Requirements:\n- Spark\n- Airflow"


def test_co_tlr_01_a_bullet_moves_up_only_past_one_showing_fewer_of_the_jobs_skills() -> None:
    moves = move_edits(SPARK_AIRFLOW, None, TWO_JOBS)
    # 7 shows both skills, 6 one, 5 none; in the second job 9 is already first.
    assert [(m.moved_from, m.line_n) for m in moves] == [(7, 5), (6, 5)]
    assert apply_moves(list(range(1, 11)), moves) == [1, 2, 3, 4, 7, 6, 5, 8, 9, 10]


def test_co_tlr_01_plain_words_are_not_skills_for_a_move_or_the_summary() -> None:
    # Review of 4865576f: "react to outages" and "spark interest" are not React and Spark.
    lines = [
        "Ravi Kumar",
        "ravi@example.com",
        "Experience",
        "Data Engineer, Example Bank, 2021 - 2024",
        "- Built Airflow DAGs for the risk team.",
        "- Helped the team react to outages and spark interest in on-call.",
    ]
    job = "Requirements:\n- Spark\n- React\n- Airflow"
    assert move_edits(job, None, lines) == []  # the on-call line shows none of them
    assert summary_edit(job, None, lines) is None  # only Airflow is shown


def test_co_tlr_01_any_mix_of_accepted_moves_never_repeats_or_loses_a_line() -> None:
    moves = move_edits(SPARK_AIRFLOW, None, TWO_JOBS)
    jobs = {5: 4, 6: 4, 7: 4, 9: 8, 10: 8}  # each bullet and its own job line
    for k in range(len(moves) + 1):
        for chosen in combinations(moves, k):
            order = apply_moves(list(range(1, 11)), list(chosen))
            assert sorted(order) == list(range(1, 11))
            # A bullet stays under its own job; job lines and the top never move.
            assert order[:4] == [1, 2, 3, 4]
            assert order.index(8) > max(order.index(n) for n in (5, 6, 7))
            assert all(order.index(jobs[n]) < order.index(n) for n in jobs)


def test_co_tlr_01_a_move_never_crosses_jobs_or_touches_a_locked_line() -> None:
    moves = move_edits(SPARK_AIRFLOW, None, TWO_JOBS)
    assert all(m.moved_from not in (1, 2, 3, 4, 8) for m in moves)
    assert apply_moves([1, 2, 3], [Move(line_n=1, moved_from=9, reason="x")]) == [1, 2, 3]


@pytest.mark.anyio
async def test_co_tlr_01_accepting_a_move_reorders_the_draft_and_rejecting_undoes_it(
    pools: Pools, world: World
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        document = await draft(client, pools, await setup(client, pools[0], "SQL reporting."))
        move = next(c for c in document["changes"] if c["moved_from"])
        url = f"/api/v1/documents/{document['id']}/changes/{move['id']}"
        accepted = client.patch(url, json={"status": "accepted"}, headers={"If-Match": '"1"'})
        undone = client.patch(url, json={"status": "rejected"}, headers={"If-Match": '"2"'})

    assert (move["moved_from"], move["line_n"]) == (6, 5)
    assert move["before"] == move["after"] == RESUME[5]  # its own words, never rewritten
    assert [p["line_n"] for p in move["proof"]] == [6]
    moved = [line["text"] for line in accepted.json()["lines"]]
    assert moved.index(RESUME[5]) < moved.index(RESUME[4])
    assert sorted(moved) == sorted(RESUME)  # nothing repeated or lost
    assert [line["text"] for line in undone.json()["lines"]] == list(RESUME)
