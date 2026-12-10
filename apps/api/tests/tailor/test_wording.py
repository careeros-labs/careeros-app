"""Plain wording and skills written both ways, without a database or a model."""

import pytest

from careeros_api.tailor.drafting import MAX_CHANGES, MAX_TEXT, Edit, both_ways_edits, code_check
from careeros_api.tailor.wording import ai_words_added, both_ways

RESUME = [
    "Ravi Kumar",  # 1  name
    "ravi@example.com | 555-0100",  # 2  contact
    "Experience",  # 3  heading
    "Cloud Engineer, AWS Partner Bank, 2021 - 2024",  # 4  role
    "Moved nightly reports to AWS",  # 5
    "Ran batch jobs on Amazon Web Services and Postgres",  # 6
    "Wrote robust SQL reports for the finance team",  # 7
]


def rewrite(text: str, line_n: int) -> Edit:
    return Edit(action="rewrite", line_n=line_n, text=text, reason="Fits", evidence=[line_n])


@pytest.mark.parametrize(
    ("job", "line", "expected"),
    [
        ("Amazon Web Services", "Moved nightly reports to AWS", "Amazon Web Services (AWS)"),
        ("AWS", "Ran batch jobs on Amazon Web Services", "Amazon Web Services (AWS)"),
    ],
    ids=["short-in-resume", "full-in-resume"],
)
def test_r160_skill_written_both_ways_in_either_direction(
    job: str, line: str, expected: str
) -> None:
    text, names = both_ways(line, f"We need {job} experience.")
    assert expected in text
    assert names == ["AWS"]


def test_r160_both_ways_edits_cite_their_own_line_and_never_add_a_skill() -> None:
    edits = both_ways_edits("Five years of Amazon Web Services.", RESUME, [])
    assert [(e.line_n, e.text, e.evidence) for e in edits] == [
        (5, "Moved nightly reports to Amazon Web Services (AWS)", [5])
    ]
    assert "AWS" in edits[0].reason
    # The job names GCP but no resume line does: nothing is added.
    assert both_ways_edits("GCP and Google Cloud Platform.", RESUME, []) == []
    # The job uses the same form as the resume: nothing to add.
    assert both_ways_edits("Postgres", RESUME, []) == []


def test_r160_locked_lines_and_lines_the_ai_rewrites_are_never_touched() -> None:
    # Line 4 (a role line, locked) names AWS too, and line 5 already has an AI rewrite.
    ai = rewrite("Moved the nightly reports to AWS", 5)
    assert both_ways_edits("Amazon Web Services", RESUME, [ai]) == []


def test_r160_both_ways_edits_keep_the_length_and_count_limits() -> None:
    head = ["Experience", "Data Engineer, Example Bank, 2021 - 2024"]
    long_line = ("Moved reports from GCP to AWS " + "and kept them tidy " * 14)[:280]
    assert len(long_line) == 280
    job = "Amazon Web Services and Google Cloud Platform"
    assert both_ways_edits(job, [*head, long_line], []) == []
    many = [f"Ran report number {n} on AWS" for n in range(25)]
    ai = [Edit(action="add", line_n=3, text="SQL", reason="Fits", evidence=[3])] * 3
    edits = both_ways_edits(job, [*head, *many], ai)
    assert len(ai) + len(edits) == MAX_CHANGES
    assert all(len(e.text) <= MAX_TEXT for e in edits)


@pytest.mark.parametrize(
    ("line", "job", "expected"),
    [
        (
            "Moved reports to AWS, then cut costs.",
            "amazon  web services",
            "Amazon Web Services (AWS),",
        ),
        ("Trained models with machine learning.", "ML engineer", "Machine Learning (ML)."),
        ("Built ETL jobs", "Extract, Transform, Load", "Extract, Transform, Load (ETL) jobs"),
    ],
)
def test_r160_both_ways_keeps_punctuation_and_ignores_case_of_full_names(
    line: str, job: str, expected: str
) -> None:
    assert expected in both_ways(line, job)[0]


@pytest.mark.parametrize(
    ("line", "job"),
    [
        ("Amazon Web Services (AWS) since 2020", "AWS"),  # already both ways
        ("Moved reports to aws", "Amazon Web Services"),  # short names need their capitals
        ("Built UI/UX screens", "User Interface"),  # joined to another name
        ("Set up AWS-hosted queues", "Amazon Web Services"),
        ("Moved reports to AWS", "aws"),  # the job's short name needs its capitals too
    ],
)
def test_r160_no_both_ways_edit_when_unsure(line: str, job: str) -> None:
    assert both_ways(line, job) == (line, [])


def test_r160_ai_word_added_by_the_model_is_dropped_but_the_persons_own_is_kept() -> None:
    lines = ["Experience", "Data Engineer, Example Bank, 2021 - 2024", RESUME[6]]
    added = rewrite("Leveraged SQL to write robust, Cutting-Edge reports", 3)
    own = rewrite("Wrote robust SQL reports", 3)
    assert ai_words_added(added.text, RESUME[6]) == ["leveraged", "cutting-edge"]
    assert ai_words_added(own.text, RESUME[6]) == []
    assert code_check([added], lines) == ([], 1)
    assert code_check([own], lines) == ([own], 0)
    assert ai_words_added("The edge of the data", "") == []
