"""After a round: a debrief with promises. Before it: the interview-day checklist."""

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.interviews.schemas import RoundOut
from tests.conftest import World
from tests.interviews.test_rounds import ROUND, add, applications, at
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

DEBRIEF = {
    "went_well": "Explained the Kafka migration clearly.",
    "questions": "How do you size partitions?\nTell me about a hard bug.",
    "topic": "their move to streaming pipelines",
    "promises": [
        {"text": "Send the Zorvath design sample", "due_on": "2027-01-08"},
        {"text": "Share two references"},
    ],
}


def past_round(client: Any, application_id: str) -> dict[str, Any]:
    start = datetime.now(UTC) - timedelta(hours=2)
    return add(client, application_id, starts_at=at(start), ends_at=at(start + timedelta(hours=1)))


async def test_g8_the_checklist_starts_empty_and_keeps_what_was_ticked(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"])
        path = f"/api/v1/rounds/{made['id']}"
        ticked = client.patch(
            path, json={"checklist": ["no_ai", "id_ready", "no_ai"]}, headers={"If-Match": "1"}
        )
        read = client.get(path).json()
        cleared = client.patch(path, json={"checklist": None}, headers={"If-Match": "2"})
        unknown = client.patch(path, json={"checklist": ["coffee"]}, headers={"If-Match": "3"})
    assert made["checklist"] == []
    assert ticked.status_code == 200, ticked.text
    assert read["checklist"] == ["no_ai", "id_ready"]  # a double tick counts once
    assert read["notes"] == ROUND["notes"]  # the rest of the round is kept
    assert cleared.json()["checklist"] == []
    assert unknown.status_code == 422


async def test_g2_a_debrief_with_promises_is_saved_and_sealed_at_rest(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = past_round(client, app["id"])
        saved = client.patch(
            f"/api/v1/rounds/{made['id']}", json={"debrief": DEBRIEF}, headers={"If-Match": "1"}
        )
        read = client.get(f"/api/v1/rounds/{made['id']}").json()
    assert made["debrief"] is None
    assert saved.status_code == 200, saved.text
    debrief = read["debrief"]
    assert debrief["went_well"] == DEBRIEF["went_well"]
    assert debrief["topic"] == DEBRIEF["topic"]
    assert debrief["promises"] == [
        {"text": "Send the Zorvath design sample", "due_on": "2027-01-08", "done": False},
        {"text": "Share two references", "due_on": None, "done": False},
    ]
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT t::text FROM interview_rounds t WHERE id = %s", (made["id"],)
        ).fetchone()
    assert row is not None
    assert "zorvath" not in row[0].lower()


@pytest.mark.parametrize(
    "debrief",
    [
        {"promises": [{"text": "", "due_on": "2027-01-08"}]},  # a date with no promise
        {"promises": [{"text": "Call back", "due_on": "next week"}]},
        {"went_well": "x" * 5001},
        {"mood": "great"},
    ],
)
async def test_g2_bad_debriefs_are_refused(
    ingest_pool: AsyncConnectionPool, world: World, debrief: dict[str, Any]
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = past_round(client, app["id"])
        response = client.patch(
            f"/api/v1/rounds/{made['id']}", json={"debrief": debrief}, headers={"If-Match": "1"}
        )
    assert response.status_code == 422, response.text
    assert "debrief" in str(response.json()["error"]["details"])


async def test_g2_a_debrief_needs_a_round_that_has_started(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        # Relative to now, so the round has not started on any day the test runs.
        soon = datetime.now(UTC) + timedelta(days=30)
        future = add(client, app["id"], starts_at=at(soon), ends_at=None)
        early = client.patch(
            f"/api/v1/rounds/{future['id']}", json={"debrief": DEBRIEF}, headers={"If-Match": "1"}
        )
        left = client.get(f"/api/v1/rounds/{future['id']}").json()
    assert early.status_code == 422, early.text
    assert "debrief" in str(early.json()["error"]["details"])
    assert (left["debrief"], left["version"]) == (None, 1)


def test_g2_rounds_sealed_before_debriefs_existed_still_open() -> None:
    now = datetime.now(UTC)
    old = RoundOut.model_validate(
        {
            "id": "0193b0a0-0000-7000-8000-0000000000e1",
            "application_id": "0193b0a0-0000-7000-8000-0000000000f1",
            "round_type": "other",
            "format": None,
            "starts_at": now,
            "ends_at": None,
            "other_tz": "UTC",
            "outcome": "pending",
            "with_whom": None,
            "location": None,
            "meeting_link": None,
            "notes": None,
            "created_at": now,
            "updated_at": now,
            "version": 1,
        }
    )
    assert (old.debrief, old.checklist) == (None, [])


async def test_h7_another_workspace_cannot_write_a_debrief_or_tick_the_checklist(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = applications(ravi, marker)[0]
        made = past_round(ravi, app["id"])
    with signed_in_client("meera@example.com") as meera:
        path = f"/api/v1/rounds/{made['id']}"
        answers = [
            meera.patch(path, json={"debrief": DEBRIEF}, headers={"If-Match": "1"}),
            meera.patch(path, json={"checklist": ["no_ai"]}, headers={"If-Match": "1"}),
        ]
    assert [a.status_code for a in answers] == [404, 404]
    with signed_in_client("ravi@example.com") as ravi:
        still = ravi.get(f"/api/v1/rounds/{made['id']}").json()
    assert (still["debrief"], still["checklist"], still["version"]) == (None, [], 1)
