"""The person links a kept mail to any of their own applications, changes the link, or removes it.

Gmail is the fake from test_mail_sync; every mail, company and person is made up.
"""

from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person, World
from tests.mail.test_mail_inbox import (
    CATEGORY_MAILS,
    INVITE,
    apply_to,
    company,
    connected,  # noqa: F401  (fixture)
    gmail,  # noqa: F401  (fixture)
    inbox,
    posting,
    rejection,
)
from tests.mail.test_mail_sync import FakeGmail, run_sync
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio


def link_url(mail_id: str) -> str:
    return f"/api/v1/mail/messages/{mail_id}"


async def test_co_mail_04_linking_an_unmatched_invite_lets_its_round_be_added(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    gmail.add(CATEGORY_MAILS["interview"], calendar=INVITE)
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as client:
        app = apply_to(client, await posting(ingest_pool, "Data Engineer", company()))
        [item] = inbox(client)
        assert item["application"] is None
        linked = client.patch(link_url(item["id"]), json={"application_id": app["id"]})
        [add] = [s for s in linked.json()["suggestions"] if s["kind"] == "round"]
        added = client.post(f"/api/v1/mail/suggestions/{add['id']}/confirm")
        rounds = client.get(f"/api/v1/applications/{app['id']}/rounds").json()["items"]
    assert linked.status_code == 200, linked.text
    assert linked.json()["application"]["id"] == app["id"]
    assert added.status_code == 200, added.text
    assert len(rounds) == 1


async def test_co_mail_04_relink_replaces_the_link_and_its_move_and_unlink_removes_it(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        matched = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        other = apply_to(client, await posting(ingest_pool, "Data Analyst", company()))
        gmail.add(rejection(name))
        await run_sync(app_pool, gmail, connected)
        [item] = inbox(client)
        assert item["application"]["id"] == matched["id"]
        moved = client.patch(link_url(item["id"]), json={"application_id": other["id"]})
        cleared = client.patch(link_url(item["id"]), json={"application_id": None})
        [after] = inbox(client)
    assert moved.status_code == 200, moved.text
    assert moved.json()["application"]["id"] == other["id"]
    # The move suggested for the first application goes; the new one gets its own.
    assert [(s["kind"], s["application"]["id"]) for s in moved.json()["suggestions"]] == [
        ("stage", other["id"])
    ]
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["application"] is None
    assert after["application"] is None
    assert after["suggestions"] == []


async def test_h7_linking_to_another_persons_application_gives_404(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
) -> None:
    job_id = await posting(ingest_pool, "Platform Engineer", company())
    with signed_in_client("meera@example.com") as meera:
        theirs = apply_to(meera, job_id)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        member = conn.execute(
            "INSERT INTO users (email, name) VALUES (%s, 'Sam') RETURNING id",
            (f"sam-{uuid7().hex[-8:]}@example.com",),
        ).fetchone()
        assert member is not None
        conn.execute(
            "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'member')",
            (connected.workspace_id, member[0]),
        )
        sams = conn.execute(
            "INSERT INTO applications (workspace_id, user_id, job_id) VALUES (%s, %s, %s)"
            " RETURNING id",
            (connected.workspace_id, member[0], job_id),
        ).fetchone()
        assert sams is not None
    gmail.add(rejection(company()))
    try:
        await run_sync(app_pool, gmail, connected)
        with signed_in_client("ravi@example.com") as client:
            [item] = inbox(client)
            other_workspace = client.patch(
                link_url(item["id"]), json={"application_id": theirs["id"]}
            )
            same_workspace = client.patch(
                link_url(item["id"]), json={"application_id": str(sams[0])}
            )
            unknown = client.patch(link_url(item["id"]), json={"application_id": str(uuid7())})
            [after] = inbox(client)
        with signed_in_client("meera@example.com") as meera:
            not_hers = meera.patch(link_url(item["id"]), json={"application_id": theirs["id"]})
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "DELETE FROM mail_messages WHERE workspace_id = %s", (connected.workspace_id,)
            )
            conn.execute("DELETE FROM applications WHERE user_id = %s", (member[0],))
            conn.execute("DELETE FROM memberships WHERE user_id = %s", (member[0],))
            conn.execute("DELETE FROM users WHERE id = %s", (member[0],))
    for answer in (other_workspace, same_workspace, unknown, not_hers):
        assert answer.status_code == 404, answer.text
        assert answer.json()["error"]["code"] == "not_found"
    assert after["application"] is None


async def test_co_mail_04_linking_needs_sign_in_and_csrf(world: World) -> None:
    body = {"application_id": None}
    with signed_in_client("ravi@example.com") as client:
        no_csrf = client.patch(link_url(str(uuid7())), json=body, headers={"X-CSRF-Token": ""})
        client.cookies.clear()
        anonymous = client.patch(link_url(str(uuid7())), json=body)
    assert (no_csrf.status_code, anonymous.status_code) == (403, 401)
