"""Required and nice-to-have skills of a posting, and which the person already has. Skills come
from the dictionary (rules/skill_synonyms.json) plus the person's own skills. Fictional text only.
"""

import pytest

from careeros_api.matching.coverage import job_skills, split_parts
from careeros_api.matching.skills import known_skills
from tests.support.timing import best_cpu_seconds

POSTING = """Senior Data Engineer at Example Bank

What you'll do:
Build pipelines in Python and Airflow.

Requirements:
- 5 years of Python
- Strong SQL and PostgreSQL
- Kafka streaming

Nice to have:
- Snowflake or dbt
- Java 17
"""


def names(items: list[dict[str, object]]) -> list[object]:
    return [item["name"] for item in items]


def test_co_ing_12_required_and_nice_to_have_follow_the_headings() -> None:
    out = job_skills(POSTING, ["python", "postgres", "Snowflake"])
    assert names(out["required"]) == ["Python", "Airflow", "SQL", "PostgreSQL", "Kafka"]
    assert names(out["nice_to_have"]) == ["Snowflake", "dbt", "Java"]
    assert [i["have"] for i in out["required"]] == [True, False, False, True, False]
    assert [i["have"] for i in out["nice_to_have"]] == [True, False, False]
    assert out["summary"] == "You match 2 of 5 required skills and 1 of 3 nice-to-have."


def test_co_ing_12_each_skill_quotes_the_posting_line() -> None:
    out = job_skills(POSTING, [])
    quotes = {i["name"]: i["quote"] for i in out["required"] + out["nice_to_have"]}
    assert quotes["PostgreSQL"] == "- Strong SQL and PostgreSQL"
    assert quotes["Java"] == "- Java 17"
    assert all(q in POSTING for q in quotes.values())
    assert out["summary"] == "Add your skills to your profile to see how you match."


def test_a_plus_inside_a_line_is_nice_to_have_without_a_heading() -> None:
    out = job_skills("We use Python daily. Experience with Kafka is a plus.", ["kafka"])
    assert names(out["required"]) == ["Python"]
    assert names(out["nice_to_have"]) == ["Kafka"]
    assert out["summary"] == "You match 0 of 1 required skills and 1 of 1 nice-to-have."


def test_a_skill_asked_in_both_parts_counts_as_required() -> None:
    text = "Requirements:\nPython\nPreferred:\nPython at scale, Docker"
    out = job_skills(text, [])
    assert names(out["required"]) == ["Python"]
    assert names(out["nice_to_have"]) == ["Docker"]


def test_co_ing_12_java_is_not_javascript() -> None:
    assert names(job_skills("Strong JavaScript skills.", [])["required"]) == ["JavaScript"]


def test_your_own_skill_is_found_even_outside_the_dictionary() -> None:
    out = job_skills("Must have: Informatica PowerCenter and Fivetran.", ["Fivetran"])
    assert "Fivetran" in names(out["required"])
    assert out["required"][names(out["required"]).index("Fivetran")]["have"] is True


def test_no_known_skills_says_so() -> None:
    out = job_skills("Friendly team, great coffee.", ["python"])
    assert (out["required"], out["nice_to_have"]) == ([], [])
    assert out["summary"] == "This posting names no skills we know yet."


def test_long_lines_are_quoted_around_the_skill() -> None:
    line = "We value " + "teamwork and kindness, " * 10 + "and you know Terraform well."
    quote = job_skills(line, [])["required"][0]["quote"]
    assert "Terraform" in quote
    assert quote in line
    assert len(quote) <= 120


def test_split_parts_reads_headings_and_inline_cues() -> None:
    parts = split_parts("Qualifications:\nPython\nBonus points:\nGo\nRust is desirable.")
    assert parts == [("required", "Python"), ("nice", "Go"), ("nice", "Rust is desirable.")]


def test_co_ing_12_dictionary_has_display_names() -> None:
    known = known_skills()
    assert "PostgreSQL" in known
    assert "Python" in known
    assert len(set(map(str.casefold, known))) == len(known)


def test_long_hostile_text_is_read_quickly() -> None:
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    text = "Python, Kafka and Go. " * 20_000 + "\n" * 50_000
    assert best_cpu_seconds(lambda: job_skills(text, ["Fivetran", "R"]), limit=2) < 2


@pytest.mark.parametrize(
    "text",
    [
        "We value swift delivery.",
        "A typical workday starts at nine.",
        "You spark ideas in the team.",
        "Our office is a hive of activity.",
        "You must be agile and calm.",
    ],
)
def test_plain_words_are_not_skills(text: str) -> None:
    out = job_skills(text, [])
    assert out["required"] + out["nice_to_have"] == []


def test_the_capitalised_names_are_still_skills() -> None:
    text = "Swift, Spark, Hive, Workday and Agile teams."
    assert names(job_skills(text, [])["required"]) == ["Swift", "Spark", "Hive", "Agile", "Workday"]


def test_the_employers_own_name_is_not_a_skill() -> None:
    out = job_skills("Oracle is hiring. You know Java.", [], company="Oracle")
    assert names(out["required"]) == ["Java"]


def test_a_skill_inside_a_longer_one_is_not_named_twice() -> None:
    assert names(job_skills("Strong SQL Server skills.", [])["required"]) == ["SQL Server"]
    assert names(job_skills("SQL Server and plain SQL.", [])["required"]) == ["SQL", "SQL Server"]


@pytest.mark.parametrize(
    ("posting", "mine"),
    [("React", "React Native"), ("Java", "Java EE"), ("SQL Server", "SQL"), ("Terraform", "IaC")],
)
def test_i_have_counts_only_the_same_skill_or_one_that_implies_it(posting: str, mine: str) -> None:
    out = job_skills(f"You know {posting}.", [mine])
    assert [(i["name"], i["have"]) for i in out["required"] if i["name"] == posting] == [
        (posting, False)
    ]


def test_another_name_of_the_same_skill_still_counts() -> None:
    out = job_skills("You know PostgreSQL.", ["postgres"])
    assert [(i["name"], i["have"]) for i in out["required"]] == [("PostgreSQL", True)]


def test_each_clause_of_a_sentence_has_its_own_part() -> None:
    out = job_skills("Python required; AWS preferred.", [])
    assert names(out["required"]) == ["Python"]
    assert names(out["nice_to_have"]) == ["AWS"]


def test_a_client_named_in_the_posting_is_never_a_skill() -> None:
    # A C2C posting names who the work is for; that company is not something the person must know.
    text = "Senior Data Engineer at Snowflake. Client: Databricks. Requirements: Python and SQL."
    found = job_skills(text, [], "Snowflake")
    assert [i["name"] for i in found["required"]] == ["Python", "SQL"]
    ended = job_skills("End client - Databricks\nRequirements:\n- Spark", [], None)
    assert [i["name"] for i in ended["required"]] == ["Spark"]
