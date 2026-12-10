"""CO-ATS-01/02 keyword check: the job's skills (the job rubric's must / listed / nice) against the
tailored document's own text, with synonyms. A missing skill the person has evidence for is "tailor
again", one with no evidence is "add only if true". Parts, label first; never "passes the ATS"."""

from typing import Any

import pytest

from careeros_api.roles.schemas import JobPriority
from careeros_api.tailor.keyword_check import check, skills_of
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import KEY
from tests.tailor.test_versions import Pools, draft, job

pytestmark = pytest.mark.anyio

LINES = [
    "Ravi Kumar",
    "Data Engineer, Example Bank, 2021 - 2024",
    "- Built nightly Airflow pipelines that load Postgres",
    "Skills: Python, SQL",
]


def skill(name: str, need: str, proof: str = "none", stories: int = 0) -> JobPriority:
    return JobPriority(
        kind="skill",
        name=name,
        need=need,  # type: ignore[arg-type]
        quote=f"{name} is required.",
        why=None,
        proof=proof,  # type: ignore[arg-type]
        stories=stories,
    )


def statuses(result: Any) -> dict[str, str]:
    return {item.name: item.status for item in result.items}


def test_co_ats_01_02_each_skill_is_shown_missing_with_evidence_or_missing() -> None:
    result = check(
        LINES,
        [
            skill("Airflow", "must"),
            skill("PostgreSQL", "must"),  # written "Postgres": a synonym counts
            skill("Kafka", "must", "proven", 2),
            skill("Spark", "listed"),
            skill("Snowflake", "nice", "mentioned"),  # proof_for never gives mentioned a story
            JobPriority(
                kind="years",
                name="5+ years",
                need="must",
                quote="5+ years",
                why=None,
                proof=None,
                stories=0,
            ),
        ],
    )
    assert statuses(result) == {
        "Airflow": "shown",
        "PostgreSQL": "shown",
        "Kafka": "missing_with_evidence",
        "Spark": "missing",
        "Snowflake": "missing_with_evidence",
    }
    assert (result.must.shown, result.must.total) == (2, 3)
    assert (result.listed.shown, result.listed.total) == (0, 1)
    assert (result.nice.shown, result.nice.total) == (0, 1)
    assert result.coverage_score == 50  # 2 of the 4 must + listed skills
    assert result.label == "Fair · 2 of 3 must-haves shown"
    assert result.fixes == [
        "Kafka: you have proof (2 stories). Tailor again to show it.",
        "Spark: not in your resume or your stories. Add it only if it is true: tap I have this.",
        "Snowflake: in your skills list or a draft story, not confirmed yet."
        " Confirm a story, then tailor again.",
    ]
    assert "passes" not in result.note.lower()


POSTING = """Example Data is hiring a Data Engineer.
Requirements:
- Airflow and Python
Nice to have:
- Kafka
"""


def test_co_ats_01_skills_follow_the_postings_headings_not_the_employer() -> None:
    # A bullet under "Nice to have" is nice even with no nice word in it; the employer's own
    # name ("Example Data" here, Snowflake in real life) is never a skill.
    found = skills_of(POSTING.replace("Example Data", "Snowflake"), "Snowflake", ["Airflow"], [])
    # In one sentence coverage lists its dictionary's skills before the person's own.
    assert [(p.name, p.need) for p in found] == [
        ("Python", "must"),
        ("Airflow", "must"),
        ("Kafka", "nice"),
    ]
    # Proof as everywhere else (proof_for): a profile skill with no confirmed story is "mentioned".
    assert [(p.proof, p.stories) for p in found] == [("none", 0), ("mentioned", 0), ("none", 0)]


def test_co_ats_01_a_posting_with_no_skills_has_no_score() -> None:
    result = check(LINES, [])
    assert (result.coverage_score, result.items) == (None, [])
    assert result.label == "No skills found in the posting to check"


def test_co_ats_01_nice_to_haves_only_have_no_score() -> None:
    result = check(LINES, [skill("Airflow", "nice"), skill("Kafka", "nice")])
    assert result.coverage_score is None  # the score covers must and listed skills only
    assert result.label == "Nice-to-haves only · 1 of 2 shown"


def test_co_ats_01_a_short_skill_first_on_a_resume_line_is_shown() -> None:
    lines = ["Skills", "Go, Python, Kubernetes", "R. Spark", "C"]
    result = check(lines, [skill("Go", "must"), skill("R", "must"), skill("C", "must")])
    assert statuses(result) == {"Go": "shown", "R": "shown", "C": "shown"}
    # Joined words still never count, wherever they stand.
    assert statuses(check(["R&D lead", "C++"], [skill("R", "must"), skill("C", "must")])) == {
        "R": "missing",
        "C": "missing",
    }


async def test_co_ats_01_keyword_check_of_my_tailored_draft(pools: Pools, world: World) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        document = await draft(client, pools, await job(client, pools, "Example Health"))
        url = f"/api/v1/documents/{document['id']}/keyword-check"
        mine = client.post(url)
    with signed_in_client("meera@example.com", **KEY) as other:
        theirs = other.post(url)
    assert mine.status_code == 200, mine.text
    body = mine.json()
    assert {"label", "coverage_score", "must", "listed", "nice", "items", "fixes"} <= set(body)
    assert {i["name"]: i["status"] for i in body["items"]}.get("Airflow") == "shown"
    assert theirs.status_code == 404


async def test_co_ats_02_the_keyword_check_and_the_job_rubric_agree_on_proof(
    pools: Pools, world: World
) -> None:
    # The same skill must never read "you have proof" on one panel and "no proof" on the next.
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, pools, "Example Health")
        document = await draft(client, pools, s)
        checked = client.post(f"/api/v1/documents/{document['id']}/keyword-check").json()
        rubric = client.get(f"/api/v1/jobs/{s.job_id}/rubric").json()
    ours = {i["name"]: (i["proof"], i["stories"]) for i in checked["items"]}
    theirs = {
        p["name"]: (p["proof"], p["stories"]) for p in rubric["priorities"] if p["kind"] == "skill"
    }
    both = ours.keys() & theirs.keys()
    assert both, (ours, theirs)
    assert {n: ours[n] for n in both} == {n: theirs[n] for n in both}


async def test_co_ats_02_a_tool_named_on_your_resume_is_mentioned_on_both_panels(
    pools: Pools, world: World
) -> None:
    # CO-PARSE-05: an "Environment:" tool on a confirmed resume entry is "mentioned" in the rubric,
    # so the keyword check must say the same, not "no proof".
    from tests.profile.test_engagement_confirm import confirm, upload

    with signed_in_client("ravi@example.com", **KEY) as client:
        resume_id = upload(client)
        mine = {"employer_of_record": "Ravi Tech LLC", "environment_tools": ["Airflow"]}
        assert confirm(client, resume_id, 4, mine).status_code == 200
        s = await job(client, pools, "Example Health")
        document = await draft(client, pools, s)
        checked = client.post(f"/api/v1/documents/{document['id']}/keyword-check").json()
        rubric = client.get(f"/api/v1/jobs/{s.job_id}/rubric").json()
    ours = {i["name"]: i["proof"] for i in checked["items"]}
    theirs = {p["name"]: p["proof"] for p in rubric["priorities"] if p["kind"] == "skill"}
    assert theirs.get("Airflow") == "mentioned", theirs
    assert ours.get("Airflow") == "mentioned", ours
