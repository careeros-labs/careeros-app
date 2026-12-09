"""Contacts: the people a job seeker deals with, their details sealed, linked to applications."""

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

CONTACTS = "/api/v1/contacts"
PRIYA = {
    "name": "Priya Raman",
    "role": "vendor_rep",
    "company": "Example Staffing",
    "title": "Bench sales recruiter",
    "email": "priya@example.com",
    "phone": "+1 (555) 010-0101",
    "linkedin_url": "https://www.linkedin.com/in/priya-example",
    "notes": "Prime vendor for Example Bank.",
    "tags": ["prime", "Java"],
    "last_contacted_on": "2026-12-01",
}


def add(client: TestClient, **changes: Any) -> dict[str, Any]:
    response = client.post(CONTACTS, json={**PRIYA, **changes})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def applications(client: TestClient, ingest_marker: str) -> list[dict[str, Any]]:
    items = client.get("/api/v1/jobs/search", params={"q": ingest_marker}).json()["items"]
    return [client.post("/api/v1/applications", json={"job_id": j["id"]}).json() for j in items]


def test_co_con_01_a_contact_can_be_added_read_listed_changed_and_removed(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        created = client.post(CONTACTS, json=PRIYA)
        contact_id = created.json()["id"]
        read = client.get(f"{CONTACTS}/{contact_id}")
        listed = client.get(CONTACTS, params={"limit": 100}).json()["items"]
        changed = client.patch(
            f"{CONTACTS}/{contact_id}",
            json={"notes": "Asked for my rate.", "phone": None, "tags": ["prime"]},
            headers={"If-Match": '"1"'},
        )
        removed = client.delete(f"{CONTACTS}/{contact_id}", headers={"If-Match": '"2"'})
        gone = client.get(f"{CONTACTS}/{contact_id}")
    assert created.status_code == 201, created.text
    assert created.headers["etag"] == '"1"'
    body = read.json()
    assert {k: body[k] for k in PRIYA} == PRIYA
    assert (body["source"], body["version"], body["applications"]) == ("manual", 1, [])
    assert contact_id in [c["id"] for c in listed]
    assert changed.status_code == 200, changed.text
    assert changed.headers["etag"] == '"2"'
    after = changed.json()
    assert (after["notes"], after["phone"], after["tags"]) == (
        "Asked for my rate.",
        None,
        ["prime"],
    )
    assert after["email"] == PRIYA["email"]  # left out = kept
    assert removed.status_code == 204
    assert gone.status_code == 404


def test_co_con_01_blank_boxes_mean_not_set_and_tags_are_cleaned(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = add(
            client,
            name="  Sam  ",
            role="recruiter",
            company="",
            title=" ",
            email="",
            phone="",
            linkedin_url="",
            notes="",
            tags=[" java ", "Java", "", "AWS"],
            last_contacted_on=None,
        )
    assert made["name"] == "Sam"
    assert [made[k] for k in ("company", "title", "email", "phone", "linkedin_url", "notes")] == [
        None
    ] * 6
    assert made["tags"] == ["java", "AWS"]  # the same tag twice, any case, is one tag


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"name": "  "}, "name"),
        ({"name": "x" * 121}, "name"),
        ({"role": "boss"}, "role"),
        ({"email": "not-an-email"}, "email"),
        ({"phone": "call me <now>"}, "phone"),
        ({"notes": "x" * 2001}, "notes"),
        ({"tags": ["x" * 41]}, "tags"),
        ({"tags": [f"t{n}" for n in range(11)]}, "tags"),
        ({"owner": "meera"}, "owner"),
    ],
)
def test_co_con_01_bad_contacts_are_refused(
    world: World, changes: dict[str, Any], field: str
) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.post(CONTACTS, json={**PRIYA, **changes})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_failed"
    assert field in str(response.json()["error"]["details"])


@pytest.mark.parametrize(
    "link",
    [
        "https://example.com/in/priya",
        "javascript:alert(1)",
        "http://127.0.0.1/in/priya",
        "https://evil.com\\.linkedin.com/in/priya",
        "https://evil.com%2elinkedin.com/in/priya",
        "https://linkedin.com@evil.com/in/priya",
        "https://EVIL.com\\.LinkedIn.com/in/priya",
    ],
)
def test_co_con_01_linkedin_links_must_be_public_linkedin_pages(world: World, link: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = add(client)
        created = client.post(CONTACTS, json={**PRIYA, "linkedin_url": link})
        changed = client.patch(
            f"{CONTACTS}/{made['id']}", json={"linkedin_url": link}, headers={"If-Match": "1"}
        )
    for response in (created, changed):
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "url_not_allowed"
        assert response.json()["error"]["details"]["field"] == "linkedin_url"


def test_co_con_01_an_old_version_gets_409_and_changes_nothing(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        path = f"{CONTACTS}/{add(client)['id']}"
        first = client.patch(path, json={"notes": "first"}, headers={"If-Match": '"1"'})
        stale = client.patch(path, json={"notes": "second"}, headers={"If-Match": '"1"'})
        stale_delete = client.delete(path, headers={"If-Match": '"1"'})
        no_tag = client.patch(path, json={"notes": "third"})
        cleared = client.patch(path, json={"name": None}, headers={"If-Match": '"2"'})
        now = client.get(path).json()
    assert first.status_code == 200
    assert (stale.status_code, stale_delete.status_code) == (409, 409)
    assert stale.json()["error"]["code"] == "conflict"
    assert (no_tag.status_code, cleared.status_code) == (422, 422)
    assert (now["notes"], now["version"]) == ("first", 2)


async def test_co_con_01_a_contact_links_to_the_workspaces_own_applications(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("meera@example.com") as meera:
        theirs = applications(meera, marker)[0]
    with signed_in_client("ravi@example.com") as client:
        first, second = applications(client, marker)[:2]
        made = add(client, application_ids=[first["id"]])
        path = f"{CONTACTS}/{made['id']}"
        moved = client.patch(
            path, json={"application_ids": [second["id"], first["id"]]}, headers={"If-Match": "1"}
        )
        foreign = client.patch(
            path, json={"application_ids": [theirs["id"]]}, headers={"If-Match": "2"}
        )
        unlinked = client.patch(path, json={"application_ids": []}, headers={"If-Match": "2"})
    assert [a["application_id"] for a in made["applications"]] == [first["id"]]
    assert made["applications"][0]["job"]["title"] == first["job"]["title"]
    assert moved.status_code == 200, moved.text
    assert {a["application_id"] for a in moved.json()["applications"]} == {
        first["id"],
        second["id"],
    }
    assert foreign.status_code == 422  # Meera's application is not Ravi's to link
    assert "application_ids" in str(foreign.json()["error"]["details"])
    assert unlinked.json()["applications"] == []


async def test_co_con_01_a_link_goes_when_its_application_goes(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, application_ids=[app["id"]])
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM applications WHERE id = %s", (app["id"],))
        after = client.get(f"{CONTACTS}/{made['id']}").json()
    assert after["applications"] == []
    assert after["name"] == PRIYA["name"]  # the person stays


def test_co_con_01_the_list_pages_newest_first(world: World) -> None:
    with signed_in_client("arjun@example.com") as client:
        made = [add(client, name=f"Person {n}")["id"] for n in range(3)]
        first = client.get(CONTACTS, params={"limit": 2}).json()
        rest = client.get(CONTACTS, params={"limit": 2, "cursor": first["next_cursor"]}).json()
    seen = [c["id"] for c in first["items"] + rest["items"] if c["id"] in made]
    assert seen == made[::-1]
    assert first["next_cursor"] is not None


def test_h7_another_workspace_never_sees_or_changes_contacts(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = add(ravi)
    with signed_in_client("meera@example.com") as meera:
        path = f"{CONTACTS}/{made['id']}"
        answers = [
            meera.get(path),
            meera.patch(path, json={"notes": "mine now"}, headers={"If-Match": "1"}),
            meera.delete(path, headers={"If-Match": "1"}),
        ]
        listed = meera.get(CONTACTS, params={"limit": 100}).json()["items"]
    assert [a.status_code for a in answers] == [404] * 3
    assert made["id"] not in [c["id"] for c in listed]
    with signed_in_client("ravi@example.com") as ravi:
        still = ravi.get(f"{CONTACTS}/{made['id']}").json()
    assert (still["notes"], still["version"]) == (PRIYA["notes"], 1)


def test_h8_names_and_details_are_sealed_at_rest(world: World, admin_db: str) -> None:
    secret = {"name": "Zorvath Quillby", "email": "zorvath@quillby.example", "notes": "Quillby"}
    with signed_in_client("ravi@example.com") as client:
        made = add(client, **secret)
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT t::text FROM contacts t WHERE id = %s", (made["id"],)).fetchone()
    assert row is not None
    assert "quillby" not in row[0].lower()
    assert {k: made[k] for k in secret} == secret


def test_co_con_01_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get(CONTACTS)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_h7_a_link_can_never_join_two_workspaces(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("meera@example.com") as meera:
        theirs = applications(meera, marker)[0]
    with signed_in_client("ravi@example.com") as ravi:
        mine = add(ravi)
    # As the database admin, past the code and row-level security: the database itself refuses,
    # whichever workspace the row claims.
    for owner in (world.ravi, world.meera):
        with psycopg.connect(admin_db) as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO contact_applications (workspace_id, user_id, contact_id,"
                " application_id) VALUES (%s, %s, %s, %s)",
                (owner.workspace_id, owner.user_id, mine["id"], theirs["id"]),
            )
