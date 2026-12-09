"""Skill synonyms and one-way implied skills (rules/skill_synonyms.json).
Ported from the old CareerOS tests/jobs/test_skill_synonyms.py. Fictional text only."""

import time

import pytest

from careeros_api.matching.skills import mentions, synonyms


@pytest.mark.parametrize(
    ("skill", "text", "found"),
    [
        # the same skill, both ways
        ("PostgreSQL", "We run Postgres 16.", True),
        ("Postgres", "Strong PostgreSQL tuning.", True),
        ("Kubernetes", "Deploys on k8s.", True),
        # implied skills are one way: Terraform is infrastructure as code, not the other way
        ("infrastructure as code", "Terraform modules for AWS.", True),
        ("IaC", "We use Pulumi.", True),
        ("Terraform", "Infrastructure as code with CloudFormation.", False),
        # look-alikes stay apart
        ("Java", "Modern JavaScript and TypeScript.", False),
        ("JavaScript", "Java 17 and Spring.", False),
        ("C", "Unity and C# scripting.", False),
        ("C", "Embedded C++ only.", False),
        ("C", "Firmware in C and Rust.", True),
        ("C#", "Firmware in C and Rust.", False),
        # Go, the language, not the verb
        ("Go", "Services in Python, Go and Rust.", True),
        ("go", "Golang experience.", True),
        ("Go", "You will go above and beyond.", False),
        ("Go", "Our go-to-market team.", False),
        ("Go", "A Go-getter attitude.", False),
        ("Golang", "Go to the office on Mondays.", False),
        ("Golang", "Services in Python, Go and Rust.", True),
        # a name of two or more words may break across a line
        ("AWS", "Amazon Web\nServices and GCP.", True),
        # TS/SCI is a security clearance, not TypeScript
        ("TypeScript", "Active TS/SCI clearance.", False),
        ("TypeScript", "TypeScript (TS) and React", True),
        ("TypeScript", "We write JS/TS daily", True),
        # whole words only, any case for longer names
        ("Python", "Pythons are snakes.", False),
        ("python", "PYTHON and Django.", True),
    ],
)
def test_co_ing_12_skill_names_and_their_other_names(skill: str, text: str, found: bool) -> None:
    assert mentions(skill, text) is found


def test_co_ing_12_rules_file_shape() -> None:
    data = synonyms()
    assert ["postgresql", "postgres"] in data["same"]
    assert "terraform" in data["implied_by"]["infrastructure as code"]
    assert all(name == name.casefold() for group in data["same"] for name in group)


@pytest.mark.parametrize("skill", ["PostgreSQL", "Golang", "TypeScript", "Go", "C"])
@pytest.mark.parametrize(
    "text", ["postgres " * 22_000, "a" * 200_000, "Go. " * 50_000, " " * 199_999 + "Go"]
)
def test_co_ing_12_hostile_long_text_is_fast(skill: str, text: str) -> None:
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    started = time.process_time()
    mentions(skill, text)
    assert time.process_time() - started < 0.5
