"""Metric dictionary and the numbers beyond /insights. Fictional data only; every test signs in
a new person."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient

from careeros_api.insights.dictionary import DICTIONARY
from careeros_api.jobs.requisitions import norm_company
from tests.insights.test_insights import (
    AGENCY,
    APPLY,
    EMPLOYER,
    INSIGHTS,
    NOW,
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


def test_co_met_01_dictionary_defines_every_number(admin_db: str) -> None:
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


def test_co_met_01_dictionary_needs_sign_in(admin_db: str) -> None:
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


def add_rtr(conn: psycopg.Connection[Any], who: tuple[UUID, UUID], vendor: str) -> None:
    """Logs an RTR from `vendor` for the newest application's job."""
    job = conn.execute(
        "SELECT job_id FROM applications WHERE user_id = %s ORDER BY id DESC LIMIT 1", (who[0],)
    ).fetchone()
    assert job is not None
    conn.execute(
        "INSERT INTO rtr_records (workspace_id, user_id, idempotency_key, request_mac, job_id,"
        " vendor, vendor_key, end_client_key, title, signed_at, expires_on)"
        " VALUES (%s, %s, %s, '\\x00', %s, %s, %s, 'none', 'Fictional Engineer', now(),"
        " current_date + 30)",
        (who[1], who[0], uuid7(), job[0], vendor, norm_company(vendor)),
    )


def seed_vendor(conn: psycopg.Connection[Any], who: tuple[UUID, UUID], vendor: str, n: int) -> None:
    """n applications through `vendor`, sent 40 days ago: reply on day 0, 2, 5, 12, then none."""
    delays = [0, 2, 5, 12]
    for i in range(n):
        path: Path = [("screening", day(delays[i]))] if i < len(delays) else []
        add(conn, who, day(-1), [("applied", APPLY), *path])
        add_rtr(conn, who, vendor)


def test_co_met_07_vendor_reply_speed_buckets_are_counts_under_30(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            seed_vendor(conn, who, "Example Staffing", 7)
            # A fresh application with no answer yet is still waiting, not "no reply".
            now = APPLY + timedelta(days=39)
            add(conn, who, now, [("applied", now)])
            add_rtr(conn, who, "example staffing")
            # An application with no RTR belongs to no vendor.
            add(conn, who, day(-1), [("applied", APPLY)])
        body = get(client)
    [vendor] = body["vendor_reply_speed"]
    assert vendor["vendor"] == "Example Staffing"
    assert vendor["applications"] == 8
    buckets = {b["key"]: b["count"] for b in vendor["buckets"]}
    assert buckets == {"same_day": 1, "days_1_3": 1, "days_4_7": 1, "longer": 1, "no_reply": 3}
    assert vendor["still_waiting"] == 1
    assert all(b["share"] is None for b in vendor["buckets"])


def test_co_met_07_one_vendor_under_two_spellings_is_one_vendor(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            for name in ("Acme Staffing Inc.", "Acme Staffing"):
                add(conn, who, day(-1), [("applied", APPLY)])
                add_rtr(conn, who, name)
        [vendor] = get(client)["vendor_reply_speed"]
    # The scorecard's identity is rtr_records.vendor_key, so both spellings are one vendor.
    assert vendor["applications"] == 2


def test_co_met_07_percent_only_from_30_cases(admin_db: str) -> None:
    shares = {}
    for n in (29, 30):
        email = new_email()
        with signed_in_client(email) as client:
            with psycopg.connect(admin_db, autocommit=True) as conn:
                seed_vendor(conn, owner(conn, email), "Example Staffing", n)
            [vendor] = get(client)["vendor_reply_speed"]
        shares[n] = {b["key"]: b["share"] for b in vendor["buckets"]}
    assert all(s is None for s in shares[29].values())
    assert shares[30]["same_day"] == 1 / 30
    assert shares[30]["no_reply"] == 26 / 30


def test_co_met_07_a_teammates_vendor_is_never_counted(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            member = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, 'Sam') RETURNING id", (new_email(),)
            ).fetchone()
            assert member is not None
            conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'member')",
                (who[1], member[0]),
            )
            seed_vendor(conn, (member[0], who[1]), "Sam Staffing", 5)
        assert get(client)["vendor_reply_speed"] == []


def seed_group(
    conn: psycopg.Connection[Any], who: tuple[UUID, UUID], source: str, replied: int, n: int
) -> None:
    """n applications from `source`, sent 40 days ago, `replied` of them with a rejection."""
    for i in range(n):
        path: Path = [("rejected", day(3))] if i < replied else []
        add(conn, who, day(-1), [("applied", APPLY), *path], source)


def compare(client: TestClient, by: str, a: str, b: str) -> dict[str, Any]:
    response = client.get(f"{INSIGHTS}/compare", params={"by": by, "a": a, "b": b, "days": 90})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_co_met_04_a_winner_needs_20_each_and_p_of_0_9(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            seed_group(conn, who, "greenhouse", 15, 20)
            seed_group(conn, who, "lever", 4, 20)
            seed_group(conn, who, "ashby", 13, 20)
            seed_group(conn, who, "smallco", 3, 19)
        clear = compare(client, "source", "greenhouse", "lever")
        flipped = compare(client, "source", "lever", "greenhouse")
        close = compare(client, "source", "greenhouse", "ashby")
        thin = compare(client, "source", "greenhouse", "smallco")
        same_rate = compare(client, "source", "lever", "lever")
    assert clear["verdict"] == "a_better"
    assert clear["p_a_better"] > 0.99
    assert flipped["verdict"] == "b_better"
    assert abs(flipped["p_a_better"] - (1 - clear["p_a_better"])) < 1e-9
    assert counts(clear["a"]["reply"]) == (15, 20)
    assert clear["a"]["reply"]["text"] == "15 of 20 (53-89%)"
    assert close["verdict"] == "no_clear_winner"
    assert 0.9 > close["p_a_better"] > 0.1
    # 19 cases is one short: no probability, no winner.
    assert thin["verdict"] == "not_enough_data"
    assert thin["p_a_better"] is None
    assert thin["b"]["applied"] == 19
    assert same_rate["p_a_better"] == pytest.approx(0.5)


def test_co_met_04_compares_resumes_and_never_a_teammates_data(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            member = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, 'Sam') RETURNING id", (new_email(),)
            ).fetchone()
            assert member is not None
            conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'member')",
                (who[1], member[0]),
            )
            seed_group(conn, (member[0], who[1]), "greenhouse", 20, 20)
            for _ in range(20):
                add(conn, who, day(-1), [("applied", APPLY)], "ashby")
                add_resume_document(conn, who, "resume-a.docx", "sent")
            resume_a = conn.execute(
                "SELECT id FROM resumes WHERE user_id = %s", (who[0],)
            ).fetchone()
            assert resume_a is not None
        body = compare(client, "resume", str(resume_a[0]), "not recorded")
        none = compare(client, "source", "greenhouse", "lever")
    assert (body["a"]["applied"], body["b"]["applied"]) == (20, 0)
    assert body["verdict"] == "not_enough_data"
    assert none["a"]["applied"] == 0


def test_co_met_04_young_silence_is_not_counted_against_a_side(admin_db: str) -> None:
    email = new_email()
    now = datetime.now(UTC) - timedelta(days=3)
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            seed_group(conn, who, "greenhouse", 10, 20)
            seed_group(conn, who, "lever", 10, 20)
            # 30 applications sent 3 days ago on one side: too young to call them silent.
            for _ in range(30):
                add(conn, who, now, [("applied", now)], "greenhouse")
        body = compare(client, "source", "greenhouse", "lever")
    assert counts(body["a"]["reply"]) == (10, 20)
    assert body["a"]["applied"] == 20
    assert body["verdict"] == "no_clear_winner"
    assert body["p_a_better"] == pytest.approx(0.5)


def test_co_met_04_two_resumes_with_one_file_name_compare_by_id(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            for _ in range(20):
                add(conn, who, day(-1), [("applied", APPLY), ("rejected", day(3))])
                add_resume_document(conn, who, "Resume.pdf", "sent", new=True)
            ids = [
                r[0]
                for r in conn.execute(
                    "SELECT id FROM resumes WHERE user_id = %s ORDER BY id", (who[0],)
                ).fetchall()
            ]
        body = compare(client, "resume", str(ids[0]), str(ids[1]))
    assert (body["a"]["applied"], body["b"]["applied"]) == (1, 1)
    assert body["a"]["label"].startswith("Resume.pdf (added ")
    assert body["a"]["label"] != body["b"]["label"]


def test_co_met_04_needs_two_different_sides(admin_db: str) -> None:
    with signed_in_client(new_email()) as client:
        bad = client.get(f"{INSIGHTS}/compare", params={"by": "color", "a": "x", "b": "y"})
        missing = client.get(f"{INSIGHTS}/compare", params={"by": "source", "a": "x"})
    assert bad.status_code == missing.status_code == 422


def seed_mix(
    conn: psycopg.Connection[Any], who: tuple[UUID, UUID], direct: int, agency: int
) -> None:
    for facts, n in ((EMPLOYER, direct), (AGENCY, agency)):
        for _ in range(n):
            add(conn, who, day(-1), [("applied", APPLY)], "greenhouse", facts)


def test_co_met_06_predictors_panel(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            seed_mix(conn, who, 12, 3)
            # Two interviews, the last one 5 days ago.
            for ago in (12, 5):
                at = NOW - timedelta(days=ago)
                add(
                    conn,
                    who,
                    at - timedelta(days=9),
                    [("applied", at - timedelta(days=8)), ("interview", at)],
                )
        body = get(client, f"{INSIGHTS}/predictors")
    assert body["applied"] == 17
    mix = {c["channel"]: c for c in body["channel_mix"]}
    assert counts(mix["direct_employer"]["share"]) == (12, 17)
    assert counts(mix["staffing_vendor"]["share"]) == (3, 17)
    # 17 cases: "x of n" with a range, no percent.
    assert mix["direct_employer"]["share"]["rate"] is None
    assert body["role_breadth"] == 1
    assert body["days_since_last_interview"] == 5
    assert sum(w["interviews"] for w in body["interviews_per_week"]) == 2
    assert sum(w["applied"] for w in body["applications_per_week"]) == 17
    assert "does not prove" in body["note"]


def test_co_met_06_last_interview_counts_applications_sent_before_the_window(
    admin_db: str,
) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            sent = NOW - timedelta(days=100)
            add(conn, who, sent - timedelta(days=1), [("applied", sent), ("interview", NOW)])
        body = get(client, f"{INSIGHTS}/predictors")
    assert body["applied"] == 0
    assert body["days_since_last_interview"] == 0


def test_co_met_06_a_move_to_offer_is_not_an_interview(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            seen = NOW - timedelta(days=20)
            add(
                conn,
                who,
                seen - timedelta(days=9),
                [("applied", seen - timedelta(days=8)), ("interview", seen), ("offer", NOW)],
            )
        body = get(client, f"{INSIGHTS}/predictors")
    assert body["days_since_last_interview"] == 20


def test_co_met_06_share_shows_a_percent_from_30_cases(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            seed_mix(conn, owner(conn, email), 24, 6)
        body = get(client, f"{INSIGHTS}/predictors")
    mix = {c["channel"]: c["share"] for c in body["channel_mix"]}
    assert mix["direct_employer"]["text"].startswith("80% (")
    assert body["days_since_last_interview"] is None


def test_co_met_06_never_counts_a_teammates_work(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            member = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, 'Sam') RETURNING id", (new_email(),)
            ).fetchone()
            assert member is not None
            conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'member')",
                (who[1], member[0]),
            )
            seed_mix(conn, (member[0], who[1]), 5, 5)
            at = NOW - timedelta(days=2)
            add(conn, (member[0], who[1]), at, [("applied", at), ("interview", at)])
        body = get(client, f"{INSIGHTS}/predictors")
    assert body["applied"] == 0
    assert body["days_since_last_interview"] is None
    assert body["role_breadth"] == 0
