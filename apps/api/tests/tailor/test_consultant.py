"""The consultant layout, without a database: "Client | Role | Dates" headings, an Environment
line per job, and a work-authorization line, all from words already in the resume."""

import pytest

from careeros_api.tailor.consultant import KNOWN_SKILLS, heading, layout

RESUME = [
    "Ravi Kumar",
    "ravi@example.com | 555-0100",
    "Experience",
    "Data Engineer, Example Bank, Jun 2023 - Present",
    "Built Kafka pipelines on AWS into Postgres",
    "Wrote SQL reports in Python",
    "Example Health",
    "Senior Analyst | 2019 - 2021",
    "Moved jobs to Docker and Airflow",
    "Skills",
    "Python, SQL, Snowflake, Kubernetes",
]


def texts(lines: list[str], skills: list[str], status: str | None = None) -> list[str]:
    return [text for text, _ in layout(lines, skills, status)]


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (
            ["Data Engineer, Example Bank, 2021 - 2024"],
            "Example Bank | Data Engineer | 2021 - 2024",
        ),
        (
            ["Example Bank | Data Engineer | Jun 2023 - Present"],
            "Example Bank | Data Engineer | Jun 2023 - Present",
        ),
        (
            ["Example Bank", "Data Engineer (Mar 2020 - Feb 2023)"],
            "Example Bank | Data Engineer | Mar 2020 - Feb 2023",
        ),
        (
            ["Lead Developer at Example Bank, 06/2018 to 05/2020"],
            "Example Bank | Lead Developer | 06/2018 to 05/2020",
        ),
        (
            ["Systems Engineer, Example Bank, 2020 - 2022"],
            "Example Bank | Systems Engineer | 2020 - 2022",
        ),
        (
            ["Data Engineer, Example Bank (Jun 2021 - Present)"],
            "Example Bank | Data Engineer | Jun 2021 - Present",
        ),
    ],
    ids=["comma", "already-piped", "two-lines", "at", "systems-title", "bracketed-dates"],
)
def test_co_tlr_09_role_lines_become_client_role_dates(role: list[str], expected: str) -> None:
    assert heading(role) == expected


@pytest.mark.parametrize(
    "role",
    [
        ["Example Bank, Dallas, TX, 2021 - 2024"],  # three pieces: which is the client?
        ["Example Bank, Example Health, 2021 - 2024"],  # no job title word
        ["Data Engineer, Lead Analyst, 2021 - 2024"],  # two job title words
        ["Data Engineer, Example Bank, 2019, 2021 - 2024"],  # two dates
        ["Summer 2016 Data Engineer, Example Bank"],  # "Summer" left over
        ["SAP FICO, Assistant Bank, 2018-2020"],  # the "title" piece names a company
        ["Example Consulting, Lead Partners L.L.C., 2018-2020"],
    ],
)
def test_co_tlr_09_a_role_line_that_cannot_be_split_is_none(role: list[str]) -> None:
    assert heading(role) is None


def test_co_tlr_09_consultant_layout_headings_and_environment_lines() -> None:
    found = layout(RESUME, ["SQL", "Snowflake", *KNOWN_SKILLS], None)
    assert found == [
        ("Ravi Kumar", False),
        ("ravi@example.com | 555-0100", False),
        ("Experience", False),
        ("Example Bank | Data Engineer | Jun 2023 - Present", True),
        ("Built Kafka pipelines on AWS into Postgres", False),
        ("Wrote SQL reports in Python", False),
        # Only what this job's own lines name, as written there; never Snowflake or Kubernetes.
        ("Environment: Kafka, AWS, Postgres, SQL", False),
        ("Example Health | Senior Analyst | 2019 - 2021", True),
        ("Moved jobs to Docker and Airflow", False),
        ("Environment: Docker, Airflow", False),
        ("Skills", False),
        ("Python, SQL, Snowflake, Kubernetes", False),
    ]


def test_co_tlr_09_an_unsplittable_role_line_stays_exactly_as_written() -> None:
    lines = [*RESUME[:3], "Example Bank, Dallas, TX, 2021 - 2024", "Ran Kafka jobs"]
    assert layout(lines, [*KNOWN_SKILLS], None)[3:] == [
        ("Example Bank, Dallas, TX, 2021 - 2024", True),
        ("Ran Kafka jobs", False),
        ("Environment: Kafka", False),
    ]


def test_co_tlr_09_no_environment_line_without_skills_or_when_one_is_there() -> None:
    no_skills = [*RESUME[:4], "Joined the reporting team"]
    own_line = [*RESUME[:5], "Environment: Kafka, Spark"]
    lowercase = [*RESUME[:4], "Helped the team react to incidents"]  # "react" is a verb here
    assert "Environment" not in " ".join(texts(no_skills, [*KNOWN_SKILLS]))
    assert texts(own_line, [*KNOWN_SKILLS])[-1] == "Environment: Kafka, Spark"
    assert "Environment" not in " ".join(texts(lowercase, [*KNOWN_SKILLS]))


def test_co_tlr_09_work_authorization_line_only_when_given() -> None:
    assert texts(RESUME, [], "Green card")[:4] == [
        "Ravi Kumar",
        "ravi@example.com | 555-0100",
        "Work authorization: Green card",
        "Experience",
    ]
    assert not any("authorization" in t for t in texts(RESUME, []))


def test_co_tlr_09_a_title_word_in_a_company_name_keeps_the_line_as_written() -> None:
    lines = [*RESUME[:3], "SAP FICO, Assistant Bank, 2018-2020", "Ran Kafka jobs"]
    assert layout(lines, [*KNOWN_SKILLS], None)[3] == ("SAP FICO, Assistant Bank, 2018-2020", True)


@pytest.mark.parametrize(
    ("role", "client", "expected"),
    [
        # The person confirmed the client (CO-PARSE-02), so a company word in the title is fine.
        (
            ["Bank Systems Analyst, Example Bank, 2021 - 2024"],
            "Example Bank",
            "Example Bank | Bank Systems Analyst | 2021 - 2024",
        ),
        (
            ["SAP FICO Consultant, Assistant Bank, 2018-2020"],
            "assistant bank",
            "Assistant Bank | SAP FICO Consultant | 2018-2020",
        ),
        # Still never a guess: the other piece must name a role, and the client must be written.
        (["Example Health, Vendor Y Staffing, 2021 - 2024"], "Example Health", None),
        (["Bank Systems Analyst, Example Bank, 2021 - 2024"], "Other Bank", None),
    ],
    ids=["company-word-in-title", "two-title-words", "no-role-piece", "client-not-written"],
)
def test_co_parse_02_a_confirmed_client_settles_which_piece_is_the_client(
    role: list[str], client: str, expected: str | None
) -> None:
    assert heading(role, client) == expected


def test_co_parse_02_layout_takes_confirmed_clients_by_the_job_line() -> None:
    resume = [
        "Ravi Kumar",
        "Experience",
        "Bank Systems Analyst, Example Bank, 2021 - 2024",
        "- Built",
    ]
    plain = layout(resume, [], None)
    known = layout(
        resume, [], None, {"Bank Systems Analyst, Example Bank, 2021 - 2024": "Example Bank"}
    )
    assert ("Bank Systems Analyst, Example Bank, 2021 - 2024", True) in plain
    assert ("Example Bank | Bank Systems Analyst | 2021 - 2024", True) in known
