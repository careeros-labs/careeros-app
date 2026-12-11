"""CO-INT-04: the question log after a round. Questions marked "felt weak" and tagged by skill, the
interviewer, a reminder 2 hours after the round ends, and weak questions back for review after
1, 3, 7 and 14 days. All of it sealed with the round. Fictional people and jobs."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.interviews.review import asks_for_questions, reviews_due
from careeros_api.interviews.schemas import InterviewOut
from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.interviews.test_rounds import add, applications, at
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio
# Pure tests use this fixed moment. Never the clock at import: a long run can cross midnight UTC
# before a test starts. Tests that call the API read the clock when they run.
NOW = datetime(2026, 12, 10, 15, 30, tzinfo=UTC)
LOG = {
    "questions": "How do you size Kafka partitions?\nTell me about a hard bug.",
    "interviewer": "Sam Lee, sam@example.com",
    "marks": [
        {"question": "How do you size Kafka partitions?", "skill": "Kafka", "weak": True},
        {"question": "Tell me about a hard bug.", "skill": " "},
        {"question": "A line that is not in the list", "weak": True},
    ],
}


def ended(client: TestClient, application_id: str, ago: timedelta) -> dict[str, Any]:
    """A one-hour round that ended `ago`."""
    end = datetime.now(UTC) - ago
    return add(client, application_id, starts_at=at(end - timedelta(hours=1)), ends_at=at(end))


def log(client: TestClient, round_id: str, debrief: dict[str, Any], version: int = 1) -> Any:
    answer = client.patch(
        f"/api/v1/rounds/{round_id}", json={"debrief": debrief}, headers={"If-Match": f"{version}"}
    )
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_co_int_04_questions_are_marked_weak_and_tagged_and_sealed(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = applications(client, marker)[0]
        made = ended(client, app["id"], timedelta(hours=3))
        log(client, made["id"], LOG)
        read = client.get(f"/api/v1/rounds/{made['id']}").json()["debrief"]
    assert read["interviewer"] == "Sam Lee, sam@example.com"
    # A mark for a line no longer in the list is dropped; a blank skill means none.
    assert read["marks"] == [
        {
            "question": "How do you size Kafka partitions?",
            "skill": "Kafka",
            "weak": True,
            "reviews": 0,
        },
        {"question": "Tell me about a hard bug.", "skill": None, "weak": False, "reviews": 0},
    ]
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT t::text FROM interview_rounds t WHERE id = %s", (made["id"],)
        ).fetchone()
    assert row is not None
    assert "kafka" not in row[0].lower()
    assert "sam@example.com" not in row[0]


async def test_co_int_04_a_round_asks_for_its_questions_2_hours_after_it_ends(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = applications(client, marker)[0]
        due = ended(client, app["id"], timedelta(hours=3))
        ended(client, app["id"], timedelta(hours=1))  # too early to ask
        ended(client, app["id"], timedelta(days=8))  # too late: the reminder has gone
        logged = ended(client, app["id"], timedelta(hours=5))
        log(client, logged["id"], {"questions": "Why this team?"})
        today = client.get("/api/v1/today").json()
    assert [r["id"] for r in today["debriefs_due"]] == [due["id"]]
    assert today["counts"]["debriefs_due"] == 1


async def test_co_int_04_weak_questions_come_back_after_1_3_7_14_days(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = applications(client, marker)[0]
        made = ended(client, app["id"], timedelta(days=2))
        log(client, made["id"], LOG)
        first = client.get("/api/v1/today").json()["reviews_due"]
        path = f"/api/v1/rounds/{made['id']}/question-reviews"
        body = {"question": "How do you size Kafka partitions?", "step": 0}
        done = client.post(path, json=body)
        again = client.post(path, json=body)  # a double click counts once
        after = client.get("/api/v1/today").json()
        not_weak = client.post(path, json={"question": "Tell me about a hard bug.", "step": 0})
    assert [(q["question"], q["skill"], q["step"]) for q in first] == [
        ("How do you size Kafka partitions?", "Kafka", 0)
    ]
    assert first[0]["round_id"] == made["id"]
    # The first review is the day after the round ended (the round itself says which day).
    ended_day = datetime.fromisoformat(made["ends_at"]).astimezone(UTC).date()
    assert first[0]["due_on"] == (ended_day + timedelta(days=1)).isoformat()
    assert first[0]["job"]["title"] == app["job"]["title"]
    assert done.status_code == 200, done.text
    assert done.json()["debrief"]["marks"][0]["reviews"] == 1
    assert done.headers["ETag"] == '"3"'
    assert (again.status_code, again.json()["version"]) == (200, 3)
    assert after["reviews_due"] == []  # the next review is on day 3
    assert after["counts"]["reviews_due"] == 0
    assert not_weak.status_code == 422


def interview(days_ago: int, reviews: int, weak: bool = True) -> InterviewOut:
    end = NOW - timedelta(days=days_ago)
    return InterviewOut.model_validate(
        {
            "id": "0193b0a0-0000-7000-8000-0000000000e1",
            "application_id": "0193b0a0-0000-7000-8000-0000000000f1",
            "round_type": "client_technical",
            "format": None,
            "starts_at": end - timedelta(hours=1),
            "ends_at": end,
            "other_tz": "UTC",
            "outcome": "pending",
            "with_whom": None,
            "location": None,
            "meeting_link": None,
            "notes": None,
            "debrief": {
                "questions": "Why Kafka?",
                "marks": [{"question": "Why Kafka?", "weak": weak, "reviews": reviews}],
            },
            "created_at": NOW,
            "updated_at": NOW,
            "version": 1,
            "job": {
                "id": "0193b0a0-0000-7000-8000-00000000a001",
                "title": "Data Engineer",
                "company_name": "Example Bank",
                "workplace": None,
            },
        }
    )


@pytest.mark.parametrize(
    ("days_ago", "reviews", "weak", "due"),
    [
        (0, 0, True, False),  # the first review is the day after
        (1, 0, True, True),
        (2, 1, True, False),
        (3, 1, True, True),
        (6, 2, True, False),
        (7, 2, True, True),
        (13, 3, True, False),
        (30, 3, True, True),  # a missed review stays due
        (30, 4, True, False),  # all four done: learned
        (30, 0, False, False),  # only weak questions come back
    ],
)
def test_co_int_04_review_days(days_ago: int, reviews: int, weak: bool, due: bool) -> None:
    found = reviews_due([interview(days_ago, reviews, weak)], NOW, ZoneInfo("UTC"))
    assert bool(found) is due
    if found:
        assert found[0].due_on <= NOW.date()


def test_co_int_04_review_days_follow_the_persons_own_clock() -> None:
    chicago = ZoneInfo("America/Chicago")
    one = interview(0, 0)
    one.ends_at = datetime(2026, 1, 5, 10, 0, tzinfo=chicago)  # 16:00 UTC
    one.starts_at = one.ends_at - timedelta(hours=1)
    evening = datetime(2026, 1, 5, 19, 0, tzinfo=chicago)  # already 6 Jan in UTC
    morning = datetime(2026, 1, 6, 8, 0, tzinfo=chicago)
    assert reviews_due([one], evening, chicago) == []
    assert [q.due_on for q in reviews_due([one], morning, chicago)] == [date(2026, 1, 6)]
    # Without a saved zone the day is UTC's, as before.
    assert reviews_due([one], evening, ZoneInfo("UTC")) != []


def test_co_int_04_the_reminder_waits_2_hours_and_stops_after_a_week() -> None:
    one = interview(0, 0)
    one.debrief = None
    end = one.ends_at or NOW
    assert not asks_for_questions(one, end + timedelta(hours=1, minutes=59))
    assert asks_for_questions(one, end + timedelta(hours=2))
    assert not asks_for_questions(one, end + timedelta(days=7))


async def test_co_int_04_asked_before_carries_the_skill_and_weak_mark(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        first, second = applications(client, marker)[:2]
        past = ended(client, first["id"], timedelta(days=4))
        log(client, past["id"], LOG)
        coming = add(
            client, second["id"], starts_at=at(datetime.now(UTC) + timedelta(days=7)), ends_at=None
        )
        prep = client.get(f"/api/v1/rounds/{coming['id']}/prep", params={"minutes": 30}).json()
    asked = [(a["question"], a["skill"], a["felt_weak"]) for a in prep["asked_before"]]
    assert asked == [
        ("How do you size Kafka partitions?", "Kafka", True),
        ("Tell me about a hard bug.", None, False),
    ]


async def test_h7_another_person_cannot_mark_my_review_or_see_my_reviews(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as mine:
        app = applications(mine, marker)[0]
        made = ended(mine, app["id"], timedelta(days=2))
        log(mine, made["id"], LOG)
    with signed_in_client(fresh_email()) as other:
        tried = other.post(
            f"/api/v1/rounds/{made['id']}/question-reviews",
            json={"question": "How do you size Kafka partitions?", "step": 0},
        )
        theirs = other.get("/api/v1/today").json()
    assert tried.status_code == 404
    assert (theirs["reviews_due"], theirs["debriefs_due"]) == ([], [])


def test_co_int_04_marking_a_review_needs_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        answer = client.post(
            "/api/v1/rounds/0193b0a0-0000-7000-8000-0000000000e1/question-reviews",
            json={"question": "Why?", "step": 0},
        )
    assert answer.status_code == 401
