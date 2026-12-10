"""CO-INT-08: after a round, a thank-you draft and at most two follow-up reminders. Drafts only."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import ApplicationJobOut
from careeros_api.interviews.after import Nudge, add_business_days, draft, nudges
from careeros_api.interviews.schemas import Debrief, RoundOut
from tests.conftest import World
from tests.interviews.test_debrief_checklist import past_round
from tests.interviews.test_rounds import applications
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

# Tuesday 2 March 2027, a round that ended at 3 pm UTC.
ENDED = datetime(2027, 3, 2, 15, tzinfo=UTC)


def a_round(debrief: Debrief | None = None, outcome: str = "pending") -> RoundOut:
    return RoundOut(
        id=uuid4(),
        application_id=uuid4(),
        round_type="client_technical",
        format=None,
        starts_at=ENDED - timedelta(hours=1),
        ends_at=ENDED,
        other_tz="UTC",
        outcome=outcome,  # type: ignore[arg-type]
        with_whom=None,
        location=None,
        meeting_link=None,
        notes=None,
        debrief=debrief,
        created_at=ENDED,
        updated_at=ENDED,
        version=1,
    )


def kinds(one: RoundOut, now: datetime) -> list[tuple[str, date]]:
    return [(n.kind, n.due_on) for n in nudges(one, now)]


def greeting(with_whom: str | None, interviewer: str | None = None) -> str:
    one = a_round(Debrief(interviewer=interviewer)).model_copy(update={"with_whom": with_whom})
    job = ApplicationJobOut(id=uuid4(), title="Data Engineer", company_name="Acme", workplace=None)
    return draft(one, job, Nudge("thank_you", date(2027, 3, 2))).body.split("\n")[0]


def test_co_int_08_the_greeting_names_the_person_not_their_firm() -> None:
    assert greeting("Sam Lee (Example Staffing)") == "Hello Sam,"
    assert greeting("Priya, Example Staffing") == "Hello Priya,"
    assert greeting("(panel)") == "Hello,"
    assert greeting(None) == "Hello,"
    # the interviewer the person wrote down wins, minus any bracket or contact part
    assert greeting("Sam Lee (Example Staffing)", "Priya Rao") == "Hello Priya Rao,"
    assert greeting(None, "Priya Rao (Acme), priya@example.com") == "Hello Priya Rao,"


def test_co_int_08_business_days_skip_weekends() -> None:
    assert add_business_days(date(2027, 3, 2), 5) == date(2027, 3, 9)  # Tue + 5 = next Tue
    assert add_business_days(date(2027, 3, 5), 1) == date(2027, 3, 8)  # Fri + 1 = Mon


def test_co_int_08_thank_you_is_due_as_the_round_ends_and_goes_after_a_week() -> None:
    assert kinds(a_round(), ENDED - timedelta(minutes=1)) == []  # not over yet
    assert kinds(a_round(), ENDED + timedelta(hours=1)) == [("thank_you", date(2027, 3, 2))]
    assert kinds(a_round(), ENDED + timedelta(days=8)) == [("follow_up", date(2027, 3, 9))]
    sent = Debrief(thank_you_sent=True)
    assert kinds(a_round(sent), ENDED + timedelta(hours=1)) == []


def test_co_int_08_follow_up_waits_for_the_date_the_recruiter_gave_plus_a_business_day() -> None:
    given = Debrief(thank_you_sent=True, reply_by=date(2027, 3, 5))  # a Friday
    assert kinds(a_round(given), datetime(2027, 3, 7, tzinfo=UTC)) == []  # Sunday
    assert kinds(a_round(given), datetime(2027, 3, 8, 9, tzinfo=UTC)) == [
        ("follow_up", date(2027, 3, 8))
    ]


def test_co_int_08_at_most_two_follow_ups_five_business_days_apart() -> None:
    one = Debrief(thank_you_sent=True, follow_ups_sent=[date(2027, 3, 9)])
    assert kinds(a_round(one), datetime(2027, 3, 15, tzinfo=UTC)) == []
    assert kinds(a_round(one), datetime(2027, 3, 16, tzinfo=UTC)) == [
        ("follow_up", date(2027, 3, 16))
    ]
    two = Debrief(thank_you_sent=True, follow_ups_sent=[date(2027, 3, 9), date(2027, 3, 16)])
    assert kinds(a_round(two), datetime(2027, 6, 1, tzinfo=UTC)) == []


def test_co_int_08_an_answer_stops_the_reminders() -> None:
    assert kinds(a_round(outcome="passed"), ENDED + timedelta(days=30)) == []


async def test_co_int_08_drafts_come_from_the_rounds_facts_and_nothing_is_sent(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = past_round(client, app["id"])
        path = f"/api/v1/rounds/{made['id']}"
        client.patch(
            path,
            json={"debrief": {"topic": "their move to streaming", "interviewer": "Priya"}},
            headers={"If-Match": "1"},
        )
        got = client.get(f"{path}/drafts")
        today = client.get("/api/v1/today").json()
        sent = client.patch(
            path,
            json={"debrief": {"topic": "x", "thank_you_sent": True}},
            headers={"If-Match": "2"},
        )
        after = client.get(f"{path}/drafts").json()
    assert got.status_code == 200, got.text
    draft = got.json()["thank_you"]
    assert "their move to streaming" in draft["body"]
    assert "Priya" in draft["body"]
    assert draft["subject"]
    assert got.json()["follow_up"] is None
    assert [(n["round_id"], n["kind"]) for n in today["round_nudges"]] == [
        (made["id"], "thank_you")
    ]
    assert sent.status_code == 200, sent.text
    assert after["thank_you"] is None


async def test_co_int_08_drafts_need_sign_in_and_the_owner(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        made: dict[str, Any] = past_round(ravi, applications(ravi, marker)[0]["id"])
        path = f"/api/v1/rounds/{made['id']}/drafts"
        ravi.cookies.clear()
        anonymous = ravi.get(path)
    with signed_in_client("meera@example.com") as meera:
        other = meera.get(path)
    assert (other.status_code, anonymous.status_code) == (404, 401)
