"""Insights: the person's own job-search numbers, with honest ranges. Fictional data only.

Each test signs in a new person, so other tests' applications never mix into the numbers.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from careeros_api.insights.service import rate_of, replied_by
from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

INSIGHTS = "/api/v1/insights"
NOW = datetime.now(UTC)
# Noon, so a few days later is still the same time of day and day counts are exact.
APPLY = (NOW - timedelta(days=40)).replace(hour=12, minute=0, second=0, microsecond=0)
EMPLOYER = {"tax_terms": {"value": ["c2c", "w2"]}, "poster_kind": {"value": "employer"}}
AGENCY = {"tax_terms": {"value": "unknown"}, "poster_kind": {"value": "staffing_agency"}}

Path = list[tuple[str, datetime]]


def new_email() -> str:
    return f"ins-{uuid7().hex[-10:]}@example.com"


def owner(conn: psycopg.Connection[Any], email: str) -> tuple[UUID, UUID]:
    row = conn.execute(
        "SELECT u.id, m.workspace_id FROM users u JOIN memberships m ON m.user_id = u.id"
        " WHERE u.email = %s",
        (email,),
    ).fetchone()
    assert row is not None
    return row[0], row[1]


def add(
    conn: psycopg.Connection[Any],
    who: tuple[UUID, UUID],
    saved: datetime,
    path: Path,
    source: str = "greenhouse",
    facts: dict[str, Any] | None = None,
) -> None:
    """One application: saved at `saved`, then each (stage, when) of `path` in order."""
    key = uuid7().hex
    job = conn.execute(
        "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
        " first_seen_at, last_seen_at) VALUES (%s, %s, %s, 'Fictional Engineer', 'x', '{}', %s,"
        " now(), now()) RETURNING id",
        (source, key, f"https://jobs.example.com/{key}", key.encode()),
    ).fetchone()
    assert job is not None
    if facts is not None:
        conn.execute(
            "INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)"
            " VALUES (%s, 1, 'test', %s, now())",
            (job[0], Jsonb(facts)),
        )
    steps = [("saved", saved), *path]
    applied_at = next((at for stage, at in path if stage == "applied"), None)
    app = conn.execute(
        "INSERT INTO applications (workspace_id, user_id, job_id, stage, stage_changed_at,"
        " applied_at, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (who[1], who[0], job[0], steps[-1][0], steps[-1][1], applied_at, saved),
    ).fetchone()
    assert app is not None
    previous = None
    for stage, at in steps:
        conn.execute(
            "INSERT INTO application_events (workspace_id, application_id, at, actor,"
            " from_stage, to_stage) VALUES (%s, %s, %s, 'user', %s, %s)",
            (who[1], app[0], at, previous, stage),
        )
        previous = stage


def day(n: int) -> datetime:
    return APPLY + timedelta(days=n)


def seed_forty(conn: psycopg.Connection[Any], who: tuple[UUID, UUID]) -> None:
    """40 applications sent 40 days ago: 23 on Greenhouse (direct employer, C2C or W2) with 9
    replies, 3 interviews and 1 offer; 17 on Lever (staffing agency, tax terms unknown) with 3
    rejections. Reply delays in days: 1 2 3 5 6 8 10 12 20 and 4 15 30."""
    greenhouse: list[Path] = [
        *([("rejected", day(d))] for d in (1, 2)),
        *([("screening", day(d))] for d in (3, 5, 6, 8)),
        *([("screening", day(d)), ("interview", day(d + 3))] for d in (10, 12)),
        [("screening", day(20)), ("interview", day(21)), ("offer", day(25))],
        *([] for _ in range(10)),
        *([("ghosted", day(30))] for _ in range(4)),
    ]
    lever: list[Path] = [
        *([("rejected", day(d))] for d in (4, 15, 30)),
        *([] for _ in range(12)),
        *([("withdrawn", day(5))] for _ in range(2)),
    ]
    for path in greenhouse:
        add(conn, who, day(-1), [("applied", APPLY), *path], "greenhouse", EMPLOYER)
    for path in lever:
        add(conn, who, day(-1), [("applied", APPLY), *path], "lever", AGENCY)
    # Saved 10 days ago, never sent: counts as saved, never as applied.
    add(conn, who, NOW - timedelta(days=10), [])
    # Sent 100 days ago: outside every period.
    add(conn, who, NOW - timedelta(days=101), [("applied", NOW - timedelta(days=100))])


def by_key(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {row["key"]: row for row in rows}


def counts(rate: dict[str, Any]) -> tuple[int, int]:
    return rate["numerator"], rate["denominator"]


def test_co_met_01_02_counts_rates_and_wilson_ranges(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            seed_forty(conn, owner(conn, email))
        response = client.get(INSIGHTS, params={"days": 90})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["days"], body["applied"], body["saved"]) == (90, 40, 41)
    stages = {row["stage"]: row["count"] for row in body["stages"]}
    assert len(stages) == 12
    assert {k: v for k, v in stages.items() if v} == {
        "applied": 22,
        "screening": 4,
        "interview": 2,
        "offer": 1,
        "rejected": 5,
        "ghosted": 4,
        "withdrawn": 2,
    }

    reply = body["applied_to_reply"]
    assert counts(reply) == (12, 40)
    assert reply["rate"] == pytest.approx(0.3)
    assert reply["wilson_low"] == pytest.approx(0.1807, abs=1e-4)
    assert reply["wilson_high"] == pytest.approx(0.4543, abs=1e-4)
    assert (reply["enough_data"], reply["maturity"], reply["text"]) == (
        True,
        "final",
        "30% (18-45%)",
    )
    interview = body["applied_to_interview"]
    assert counts(interview) == (3, 40)
    assert interview["wilson_low"] == pytest.approx(0.0258, abs=1e-4)
    assert interview["wilson_high"] == pytest.approx(0.1986, abs=1e-4)
    assert interview["text"] == "8% (3-20%)"
    # Under 5: "x of n" only, no percent, no range; offers need 60 days to be final.
    assert body["interview_to_offer"] == {
        "numerator": 1,
        "denominator": 3,
        "rate": None,
        "wilson_low": None,
        "wilson_high": None,
        "enough_data": False,
        "maturity": "still_open",
        "text": "1 of 3",
    }

    by_day = {row["day"]: counts(row["rate"]) for row in body["replied_by_day"]}
    assert by_day == {7: (6, 40), 14: (9, 40), 30: (12, 40)}
    assert (body["median_days_to_first_reply"], body["timed_replies"]) == (7.0, 12)

    source = by_key(body["by_source"])
    assert [row["key"] for row in body["by_source"]] == ["greenhouse", "lever"]
    greenhouse = source["greenhouse"]
    assert greenhouse["applied"] == 23
    # 5 to 29: "x of n" with a range, still no percent.
    assert greenhouse["applied_to_reply"]["text"] == "9 of 23 (22-59%)"
    assert greenhouse["applied_to_reply"]["rate"] is None
    assert greenhouse["applied_to_reply"]["wilson_low"] == pytest.approx(0.2216, abs=1e-4)
    assert greenhouse["applied_to_reply"]["wilson_high"] == pytest.approx(0.5921, abs=1e-4)
    assert counts(greenhouse["applied_to_interview"]) == (3, 23)
    assert counts(source["lever"]["applied_to_reply"]) == (3, 17)
    assert counts(source["lever"]["applied_to_interview"]) == (0, 17)
    assert source["lever"]["applied_to_interview"]["wilson_low"] == 0.0

    assert [(r["key"], r["applied"]) for r in body["by_tax_term"]] == [
        ("c2c", 23),
        ("w2", 23),
        ("unknown", 17),
    ]
    poster = by_key(body["by_poster_kind"])
    assert counts(poster["employer"]["applied_to_reply"]) == (9, 23)
    assert counts(poster["staffing_agency"]["applied_to_reply"]) == (3, 17)

    weeks = {row["week_start"]: row["applied"] for row in body["weekly"]}
    monday = APPLY.date() - timedelta(days=APPLY.weekday())
    assert weeks[monday.isoformat()] == 40
    assert sum(weeks.values()) == 40
    assert all(date.fromisoformat(w).weekday() == 0 for w in weeks)


def test_co_met_01_period_filter_and_a_job_moved_straight_to_interview(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            for ago, n in ((3, 2), (20, 2), (60, 4)):
                sent = NOW - timedelta(days=ago)
                for _ in range(n):
                    add(conn, who, sent - timedelta(hours=1), [("applied", sent)])
            # Never marked Applied: the move to Interview shows it was sent by then.
            add(conn, who, NOW - timedelta(days=21), [("interview", NOW - timedelta(days=20))])
        applied = {
            days: client.get(INSIGHTS, params={"days": days}).json()["applied"]
            for days in (7, 30, 90)
        }
        default = client.get(INSIGHTS).json()
        bad = client.get(INSIGHTS, params={"days": 10})
    assert applied == {7: 2, 30: 5, 90: 9}
    assert (default["days"], default["applied"]) == (30, 5)
    assert counts(default["applied_to_interview"]) == (1, 5)
    assert default["applied_to_interview"]["maturity"] == "still_open"
    assert bad.status_code == 422


def test_co_met_02_empty_account_has_no_rates_and_never_sees_other_people(admin_db: str) -> None:
    busy, empty = new_email(), new_email()
    with signed_in_client(busy), psycopg.connect(admin_db, autocommit=True) as conn:
        seed_forty(conn, owner(conn, busy))
    with signed_in_client(empty) as client:
        body = client.get(INSIGHTS).json()
    nothing = {
        "numerator": 0,
        "denominator": 0,
        "rate": None,
        "wilson_low": None,
        "wilson_high": None,
        "enough_data": False,
        "maturity": "still_open",
        "text": "0 of 0",
    }
    assert (body["applied"], body["saved"]) == (0, 0)
    assert all(row["count"] == 0 for row in body["stages"])
    for name in ("applied_to_reply", "applied_to_interview", "interview_to_offer"):
        assert body[name] == nothing
    assert [row["rate"] for row in body["replied_by_day"]] == [nothing] * 3
    assert (body["median_days_to_first_reply"], body["timed_replies"]) == (None, 0)
    assert body["by_source"] == body["by_tax_term"] == body["by_poster_kind"] == []
    assert body["weekly"]
    assert all(row["applied"] == 0 for row in body["weekly"])


def test_co_met_02_ranges_stay_inside_zero_and_one() -> None:
    none, all_five = rate_of(0, 5, mature=True), rate_of(5, 5, mature=True)
    assert (none.wilson_low, all_five.wilson_high) == (0.0, 1.0)
    assert none.text == "0 of 5 (0-43%)"
    assert all_five.text == "5 of 5 (57-100%)"


def test_co_met_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get(INSIGHTS)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_co_met_02_replied_by_day_never_flips_once_counted() -> None:
    sent = datetime(2026, 12, 1, 0, 1, tzinfo=UTC)
    reply = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)  # calendar day 7
    same_day = datetime(2026, 12, 8, 23, 0, tzinfo=UTC)
    next_day = datetime(2026, 12, 9, 0, 1, tzinfo=UTC)
    waiting = [{"sent": sent, "first_reply_at": None}]
    answered = [{"sent": sent, "first_reply_at": reply}]
    # On day 7 itself the case is not judged yet, so a reply later that day changes nothing.
    assert replied_by(waiting, same_day, 7).rate.denominator == 0
    assert replied_by(answered, same_day, 7).rate.denominator == 0
    assert replied_by(answered, next_day, 7).rate.numerator == 1
    assert replied_by(waiting, next_day, 7).rate.numerator == 0


def test_co_met_01_a_logged_reply_counts_as_a_reply(admin_db: str) -> None:
    """ "They replied" from the timeline is a reply even when the stage did not change."""
    email = new_email()
    with signed_in_client(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            who = owner(conn, email)
            sent = NOW - timedelta(days=40)
            for _ in range(2):
                add(conn, who, sent - timedelta(hours=1), [("applied", sent)])
            first = conn.execute(
                "SELECT a.id FROM applications a WHERE a.workspace_id = %s ORDER BY a.id LIMIT 1",
                (who[1],),
            ).fetchone()
            assert first is not None
            conn.execute(
                "INSERT INTO application_events (workspace_id, application_id, at, actor, type)"
                " VALUES (%s, %s, %s, 'user', 'reply_received')",
                (who[1], first[0], sent + timedelta(days=5)),
            )
        body = client.get(INSIGHTS, params={"days": 90}).json()
    assert counts(body["applied_to_reply"]) == (1, 2)
    assert body["timed_replies"] == 1  # its reply time counts too (no median from one reply)
