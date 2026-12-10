"""Metric dictionary and the numbers beyond /insights. Fictional data only; every test signs in
a new person."""

from typing import Any
from uuid import UUID, uuid7

import psycopg
from fastapi.testclient import TestClient

from careeros_api.insights.dictionary import DICTIONARY
from tests.insights.test_insights import (
    APPLY,
    EMPLOYER,
    INSIGHTS,
    Path,
    add,
    counts,
    day,
    new_email,
    owner,
)
from tests.support.client import signed_in_client

METRICS = f"{INSIGHTS}/metrics"


def seed(conn: psycopg.Connection[Any], who: tuple[UUID, UUID], n: int) -> None:
    """n applications sent 40 days ago. In order: 8 screening only, 4 screening then interview,
    2 assessment only, 5 rejected, the rest silent."""
    paths: list[Path] = [
        *([("screening", day(2))] for _ in range(8)),
        *([("screening", day(2)), ("interview", day(9))] for _ in range(4)),
        *([("assessment", day(3))] for _ in range(2)),
        *([("rejected", day(4))] for _ in range(5)),
    ]
    paths += [[] for _ in range(n - len(paths))]
    for path in paths[:n]:
        add(conn, who, day(-1), [("applied", APPLY), *path], "greenhouse", EMPLOYER)


def get(client: TestClient, path: str = METRICS, days: int = 90) -> dict[str, Any]:
    response = client.get(path, params={"days": days})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_co_met_01_dictionary_defines_every_number() -> None:
    with signed_in_client(new_email()) as client:
        body = get(client, f"{METRICS}/dictionary")
    metrics = {m["key"]: m for m in body["metrics"]}
    assert len(metrics) == len(DICTIONARY)
    for key in (
        "reply",
        "positive_response",
        "screen",
        "interview",
        "offer",
        "time_to_first_reply",
        "interviews_per_week",
        "resume_performance",
        "vendor_reply_speed",
        "fit_band_outcome",
    ):
        assert key in metrics, key
    assert all(all(m[f] for f in m) for m in metrics.values())
    assert "thank you for applying" in metrics["reply"]["definition"]


def test_co_met_01_dictionary_needs_sign_in() -> None:
    with signed_in_client(new_email()) as client:
        client.cookies.clear()
        assert client.get(f"{METRICS}/dictionary").status_code == 401
        assert client.get(METRICS).status_code == 401


def test_co_met_01_positive_and_screen_rates_at_40_cases(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            seed(conn, owner(conn, email), 40)
        body = get(client)
    # positive: 8 + 4 + 2 (the assessment); screen: 8 + 4; a rejection is neither.
    positive, screen = body["positive_response"], body["screen"]
    assert counts(positive) == (14, 40)
    assert positive["text"] == "35% (22-50%)"
    assert counts(screen) == (12, 40)
    assert screen["text"] == "30% (18-45%)"
    assert positive["maturity"] == "final"
    weeks = {w["week_start"]: w["interviews"] for w in body["interviews_per_week"]}
    assert sum(weeks.values()) == 4
    assert max(weeks.values()) == 4


def test_co_met_01_small_number_rule_at_29_and_30_and_4(admin_db: str) -> None:
    texts = {}
    for n in (4, 29, 30):
        email = new_email()
        with signed_in_client(email) as client:
            with psycopg.connect(admin_db, autocommit=True) as conn:
                seed(conn, owner(conn, email), n)
            body = get(client)
        texts[n] = body["positive_response"]
    # 4 cases: "x of n" only. 29: "x of n" with a range, no percent. 30: the percent.
    assert texts[4]["text"] == "4 of 4"
    assert texts[4]["wilson_low"] is None
    assert texts[29]["rate"] is None
    assert texts[29]["wilson_low"] is not None
    assert texts[29]["text"].startswith("14 of 29 (")
    assert texts[30]["rate"] is not None
    assert texts[30]["text"].startswith("47% (")


def add_resume_document(
    conn: psycopg.Connection[Any],
    who: tuple[UUID, UUID],
    filename: str,
    status: str,
    *,
    new: bool = False,
) -> None:
    """Gives the newest application of this person a resume document in `status`."""
    job = conn.execute(
        "SELECT job_id FROM applications WHERE user_id = %s ORDER BY id DESC LIMIT 1", (who[0],)
    ).fetchone()
    assert job is not None
    resume = conn.execute(
        "SELECT id FROM resumes WHERE user_id = %s AND filename = %s", (who[0], filename)
    ).fetchone()
    resume = None if new else resume
    resume_id = (
        resume[0]
        if resume
        else conn.execute(
            "INSERT INTO resumes (workspace_id, user_id, filename, content_type, size_bytes,"
            " sha256, body_enc, text_enc, line_count) VALUES (%s, %s, %s, 'text/plain', 1, %s,"
            " '\\x00', '\\x00', 1)"
            " RETURNING id",
            (who[1], who[0], filename, uuid7().bytes),
        ).fetchone()[0]  # type: ignore[index]
    )
    conn.execute(
        "INSERT INTO documents (workspace_id, user_id, job_id, resume_id, kind, status,"
        " fact_check, lines_enc, prompt_version) VALUES (%s, %s, %s, %s, 'resume', %s, 'passed',"
        " '\\x00', 'test')",
        (who[1], who[0], job[0], resume_id, status),
    )


def test_co_met_01_results_by_resume(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            for filename, status, path in (
                ("resume-a.docx", "sent", [("screening", day(2)), ("interview", day(5))]),
                ("resume-a.docx", "sent", [("rejected", day(3))]),
                ("resume-b.docx", "approved", [("screening", day(2))]),
                (None, "", []),
            ):
                add(conn, who, day(-1), [("applied", APPLY), *path])
                if filename:
                    add_resume_document(conn, who, filename, status)
        body = get(client)
    groups = {g["label"]: g for g in body["by_resume"]}
    assert [g["label"] for g in body["by_resume"]] == [
        "resume-a.docx",
        "not recorded",
        "resume-b.docx",
    ]
    a = groups["resume-a.docx"]
    assert (a["applied"], counts(a["applied_to_reply"])) == (2, (2, 2))
    assert counts(a["applied_to_positive"]) == (1, 2)
    assert counts(a["applied_to_interview"]) == (1, 2)
    assert counts(groups["resume-b.docx"]["applied_to_positive"]) == (1, 1)
    assert counts(groups["not recorded"]["applied_to_reply"]) == (0, 1)
    assert groups["not recorded"]["applied_to_reply"]["rate"] is None


def test_co_met_01_two_resumes_with_one_file_name_stay_two_groups(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            for path in ([("screening", day(2))], []):
                add(conn, who, day(-1), [("applied", APPLY), *path])
                add_resume_document(conn, who, "Resume.pdf", "sent", new=True)
        body = get(client)
    groups = body["by_resume"]
    assert len(groups) == 2
    assert len({g["key"] for g in groups}) == 2
    # The same name twice is told apart by the day each file was added, then a number.
    assert len({g["label"] for g in groups}) == 2
    assert all(g["label"].startswith("Resume.pdf (added ") for g in groups)
    assert sorted(counts(g["applied_to_positive"]) for g in groups) == [(0, 1), (1, 1)]


def test_co_met_01_a_teammates_applications_are_never_counted(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            member = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, 'Sam') RETURNING id",
                (new_email(),),
            ).fetchone()
            assert member is not None
            conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'member')",
                (who[1], member[0]),
            )
            seed(conn, (member[0], who[1]), 10)
            seed(conn, who, 5)
        body = get(client)
    assert body["applied"] == 5
    assert counts(body["positive_response"]) == (5, 5)
