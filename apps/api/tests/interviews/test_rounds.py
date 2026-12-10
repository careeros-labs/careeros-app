"""Interview rounds: one row per round of an application, exact times, private notes sealed."""

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

ROUND = {
    "round_type": "vendor_screen",
    "format": "phone",
    "starts_at": "2027-03-16T10:00:00-05:00",
    "ends_at": "2027-03-16T10:30:00-05:00",
    "other_tz": "America/Chicago",
    "with_whom": "Priya (Example Staffing)",
    "location": None,
    "meeting_link": "https://meet.example.com/abc-defg",
    "notes": "Ask about the client and the rate.",
}


def applications(client: TestClient, ingest_marker: str) -> list[dict[str, Any]]:
    items = client.get("/api/v1/jobs/search", params={"q": ingest_marker}).json()["items"]
    made = [client.post("/api/v1/applications", json={"job_id": job["id"]}) for job in items]
    return [response.json() for response in made]


def add(client: TestClient, application_id: str, **changes: Any) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/applications/{application_id}/rounds", json={**ROUND, **changes}
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def at(moment: datetime) -> str:
    return moment.isoformat()


async def test_co_int_03_a_round_can_be_added_read_listed_changed_and_removed(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        created = client.post(f"/api/v1/applications/{app['id']}/rounds", json=ROUND)
        # a double click, even with other notes, is the same round, returned unchanged
        again = client.post(
            f"/api/v1/applications/{app['id']}/rounds", json={**ROUND, "notes": "Second body"}
        )
        round_id = created.json()["id"]
        read = client.get(f"/api/v1/rounds/{round_id}")
        listed = client.get(f"/api/v1/applications/{app['id']}/rounds").json()["items"]
        changed = client.patch(
            f"/api/v1/rounds/{round_id}",
            json={"notes": "They asked about Kafka.", "format": "video", "location": None},
            headers={"If-Match": '"1"'},
        )
        removed = client.delete(f"/api/v1/rounds/{round_id}", headers={"If-Match": '"2"'})
        gone = client.get(f"/api/v1/rounds/{round_id}")
        app_after = client.get(f"/api/v1/applications/{app['id']}").json()
    assert (created.status_code, again.status_code) == (201, 200)  # a double click adds one round
    assert again.json()["id"] == round_id
    assert again.json()["notes"] == ROUND["notes"]
    assert created.headers["etag"] == '"1"'
    body = read.json()
    assert body["application_id"] == app["id"]
    assert {k: body[k] for k in ("round_type", "format", "other_tz", "with_whom", "notes")} == {
        k: ROUND[k] for k in ("round_type", "format", "other_tz", "with_whom", "notes")
    }
    assert body["meeting_link"] == ROUND["meeting_link"]
    assert body["outcome"] == "pending"
    assert body["version"] == 1
    assert [r["id"] for r in listed] == [round_id]
    assert changed.status_code == 200, changed.text
    assert changed.headers["etag"] == '"2"'
    assert changed.json()["notes"] == "They asked about Kafka."
    assert changed.json()["format"] == "video"
    assert changed.json()["with_whom"] == ROUND["with_whom"]  # left out = kept
    assert changed.json()["updated_at"] >= changed.json()["created_at"]
    assert removed.status_code == 204
    assert gone.status_code == 404
    assert app_after["stage"] == "saved"  # adding a round never moves the stage by itself


async def test_co_int_03_an_old_version_gets_409_and_changes_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"])
        path = f"/api/v1/rounds/{made['id']}"
        first = client.patch(path, json={"notes": "first"}, headers={"If-Match": '"1"'})
        stale = client.patch(path, json={"notes": "second"}, headers={"If-Match": '"1"'})
        stale_delete = client.delete(path, headers={"If-Match": '"1"'})
        no_tag = client.patch(path, json={"notes": "third"})
        now = client.get(path).json()
    assert first.status_code == 200
    assert (stale.status_code, stale_delete.status_code) == (409, 409)
    assert stale.json()["error"]["code"] == "conflict"
    assert no_tag.status_code == 422
    assert (now["notes"], now["version"]) == ("first", 2)


async def test_co_int_03_a_chicago_time_reads_back_as_the_same_instant(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        # 10 am in Chicago on 16 March 2027 is daylight time (UTC-5), so 15:00 UTC.
        made = add(client, app["id"], starts_at="2027-03-16T10:00:00-05:00", ends_at=None)
        winter = add(client, app["id"], starts_at="2027-01-12T10:00:00-06:00", ends_at=None)
        read = client.get(f"/api/v1/rounds/{made['id']}").json()
    assert datetime.fromisoformat(read["starts_at"]) == datetime(2027, 3, 16, 15, tzinfo=UTC)
    assert datetime.fromisoformat(winter["starts_at"]) == datetime(2027, 1, 12, 16, tzinfo=UTC)
    assert read["other_tz"] == "America/Chicago"
    assert read["ends_at"] is None


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"starts_at": "2027-03-16T10:00:00"}, "starts_at"),  # no zone: which 10 am?
        ({"other_tz": "Mars/Olympus"}, "other_tz"),
        ({"other_tz": "../../etc/passwd"}, "other_tz"),
        ({"ends_at": "2027-03-16T09:00:00-05:00"}, "ends_at"),  # ends before it starts
        ({"round_type": "coffee_chat"}, "round_type"),
        ({"format": "carrier_pigeon"}, "format"),
        ({"outcome": "passed"}, "outcome"),  # a result only after the round has started
        ({"notes": "x" * 5001}, "notes"),
    ],
)
async def test_co_int_03_bad_rounds_are_refused(
    ingest_pool: AsyncConnectionPool, world: World, changes: dict[str, Any], field: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        response = client.post(
            f"/api/v1/applications/{app['id']}/rounds", json={**ROUND, **changes}
        )
        listed = client.get(f"/api/v1/applications/{app['id']}/rounds").json()["items"]
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_failed"
    assert field in str(response.json()["error"]["details"])
    assert listed == []


async def test_co_int_03_required_fields_cannot_be_cleared_and_results_need_a_past_round(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    past = datetime.now(UTC) - timedelta(hours=3)
    # Relative to now, so "a round that has not started" stays true on any day the test runs.
    soon = datetime.now(UTC) + timedelta(days=30)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        future = add(
            client, app["id"], starts_at=at(soon), ends_at=at(soon + timedelta(minutes=30))
        )
        held = add(client, app["id"], starts_at=at(past), ends_at=at(past + timedelta(hours=1)))
        cleared = client.patch(
            f"/api/v1/rounds/{future['id']}", json={"starts_at": None}, headers={"If-Match": "1"}
        )
        early = client.patch(
            f"/api/v1/rounds/{future['id']}", json={"outcome": "passed"}, headers={"If-Match": "1"}
        )
        moved_early = client.patch(
            f"/api/v1/rounds/{future['id']}",
            json={"ends_at": at(soon - timedelta(minutes=1))},
            headers={"If-Match": "1"},
        )
        clash = client.patch(
            f"/api/v1/rounds/{held['id']}",
            json={"starts_at": future["starts_at"], "ends_at": None},
            headers={"If-Match": "1"},
        )
        passed = client.patch(
            f"/api/v1/rounds/{held['id']}", json={"outcome": "passed"}, headers={"If-Match": "1"}
        )
    assert (cleared.status_code, early.status_code, moved_early.status_code) == (422, 422, 422)
    assert clash.status_code == 422, clash.text  # the same round twice
    assert "starts_at" in str(clash.json()["error"]["details"])
    assert passed.status_code == 200, passed.text
    assert passed.json()["outcome"] == "passed"


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "http://127.0.0.1/meet",
        "http://localhost:8000/x",
        "https://user:pass@meet.example.com/x",
        "ftp://meet.example.com/x",
    ],
)
async def test_co_int_03_meeting_links_must_be_public_web_addresses(
    ingest_pool: AsyncConnectionPool, world: World, link: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"])
        created = client.post(
            f"/api/v1/applications/{app['id']}/rounds",
            json={**ROUND, "meeting_link": link, "round_type": "client_technical"},
        )
        changed = client.patch(
            f"/api/v1/rounds/{made['id']}", json={"meeting_link": link}, headers={"If-Match": "1"}
        )
    for response in (created, changed):
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "url_not_allowed"
        assert response.json()["error"]["details"]["field"] == "meeting_link"


async def test_co_int_03_upcoming_rounds_are_soonest_first_across_applications(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    now = datetime.now(UTC)
    with signed_in_client("meera@example.com") as client:
        first, second = applications(client, marker)[:2]
        ended = add(client, first["id"], starts_at=at(now - timedelta(days=1)), ends_at=None)
        going_on = add(
            client,
            second["id"],
            starts_at=at(now - timedelta(minutes=30)),
            ends_at=at(now + timedelta(minutes=30)),
        )
        next_week = add(client, first["id"], starts_at=at(now + timedelta(days=7)), ends_at=None)
        tomorrow = add(client, second["id"], starts_at=at(now + timedelta(days=1)), ends_at=None)
        mine = {r["id"] for r in (ended, going_on, next_week, tomorrow)}
        upcoming = client.get("/api/v1/interviews", params={"upcoming": "true", "limit": 100})
        past = client.get("/api/v1/interviews", params={"upcoming": "false", "limit": 100})
    items = [r for r in upcoming.json()["items"] if r["id"] in mine]
    assert [r["id"] for r in items] == [going_on["id"], tomorrow["id"], next_week["id"]]
    assert items[0]["job"]["id"] == second["job"]["id"]
    assert items[0]["job"]["title"] == second["job"]["title"]
    assert items[0]["job"]["company_name"] == second["job"]["company_name"]
    assert items[0]["notes"] == ROUND["notes"]
    assert [r["id"] for r in past.json()["items"] if r["id"] in mine] == [ended["id"]]


async def test_h7_another_workspace_never_sees_or_changes_rounds(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = applications(ravi, marker)[0]
        made = add(ravi, app["id"])
    with signed_in_client("meera@example.com") as meera:
        path = f"/api/v1/rounds/{made['id']}"
        answers = [
            meera.get(path),
            meera.patch(path, json={"notes": "mine now"}, headers={"If-Match": "1"}),
            meera.delete(path, headers={"If-Match": "1"}),
            meera.get(f"/api/v1/applications/{app['id']}/rounds"),
            meera.post(f"/api/v1/applications/{app['id']}/rounds", json=ROUND),
        ]
        listed = meera.get("/api/v1/interviews", params={"limit": 100}).json()["items"]
    assert [a.status_code for a in answers] == [404] * 5
    assert made["id"] not in [r["id"] for r in listed]
    with signed_in_client("ravi@example.com") as ravi:
        still = ravi.get(f"/api/v1/rounds/{made['id']}").json()
    assert (still["notes"], still["version"]) == (ROUND["notes"], 1)


async def test_co_int_03_rounds_go_with_their_application(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"])
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM applications WHERE id = %s", (app["id"],))
        left = conn.execute("SELECT count(*) FROM interview_rounds WHERE id = %s", (made["id"],))
        assert left.fetchone() == (0,)


async def test_h7_a_round_must_be_in_its_applications_workspace(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
    meera = world.meera
    # As the database admin, past the code and row-level security: the database itself refuses.
    with psycopg.connect(admin_db) as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            "INSERT INTO interview_rounds (workspace_id, user_id, application_id, round_type,"
            " starts_at, other_tz, private_enc) VALUES (%s, %s, %s, 'other', now(), 'UTC', '')",
            (meera.workspace_id, meera.user_id, app["id"]),
        )


async def test_co_int_03_names_links_and_notes_are_sealed_at_rest(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    secret = {
        "with_whom": "Zorvath Quillby",
        "location": "42 Quillby Lane",
        "meeting_link": "https://meet.example.com/zorvath-quillby",
        "notes": "Quillby asked about salary history",
    }
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"], **secret)
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT t::text, private_enc IS NOT NULL FROM interview_rounds t WHERE id = %s",
            (made["id"],),
        ).fetchone()
    assert row is not None
    assert "quillby" not in row[0].lower()
    assert row[1] is True
    assert {k: made[k] for k in secret} == secret
