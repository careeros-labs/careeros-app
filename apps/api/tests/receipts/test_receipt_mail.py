"""The proof of an application names the confirmation mail linked to it: subject and date as the
mail row already holds them, read at query time. Nothing is read from Gmail or copied, so once the
mail is deleted the line is gone and the other proof stays."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.platform.test_shared_workspace import team  # noqa: F401 (fixture)
from tests.receipts.test_receipts import application, fresh_email, receipts
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

ARRIVED = datetime(2027, 1, 5, 10, 0, tzinfo=UTC)


def mail(admin_db: str, app: Any, category: str, subject: str, user_email: str = "") -> str:
    """A fictional kept mail linked to the application; user_email puts it in another
    person's mailbox."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        owner = conn.execute(
            "SELECT a.workspace_id, coalesce(u.id, a.user_id) FROM applications a"
            " LEFT JOIN users u ON u.email = %s WHERE a.id = %s",
            (user_email, app["id"]),
        ).fetchone()
        assert owner is not None
        row = conn.execute(
            "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address, subject,"
            " received_at, category, application_id) VALUES (%s, %s, %s, 'jobs@example.com', %s,"
            " %s, %s, %s) RETURNING id",
            (*owner, f"rm-{uuid7().hex}", subject, ARRIVED, category, app["id"]),
        ).fetchone()
    assert row is not None
    return str(row[0])


def mail_row(admin_db: str, mail_id: str) -> Any:
    with psycopg.connect(admin_db) as conn:
        return conn.execute("SELECT * FROM mail_messages WHERE id = %s", (mail_id,)).fetchone()


async def test_co_app_10_a_linked_confirmation_mail_shows_and_nothing_else(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        empty = receipts(client, app).json()
        confirmed = mail(admin_db, app, "confirmation", "Thanks for applying to Example Bank")
        mail(admin_db, app, "interview", "Let us talk on Friday")
        before = mail_row(admin_db, confirmed)
        got = receipts(client, app)
        after = mail_row(admin_db, confirmed)
    assert empty["confirmation_mails"] == []
    assert got.status_code == 200, got.text
    assert got.json()["confirmation_mails"] == [
        {
            "id": confirmed,
            "subject": "Thanks for applying to Example Bank",
            "received_at": "2027-01-05T10:00:00Z",
        }
    ]
    assert after == before  # read only: the mail row is not touched


async def test_co_app_10_deleting_the_mail_drops_the_line_and_keeps_the_proof(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        kept = client.post(f"/api/v1/applications/{app['id']}/receipts/posting")
        confirmed = mail(admin_db, app, "confirmation", "We got your application")
        shown = receipts(client, app).json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM mail_messages WHERE id = %s", (confirmed,))
        gone = receipts(client, app).json()
    assert [m["id"] for m in shown["confirmation_mails"]] == [confirmed]
    assert gone["confirmation_mails"] == []
    assert [r["id"] for r in gone["items"]] == [kept.json()["id"]]


async def test_co_app_10_a_teammates_mail_never_shows(
    ingest_pool: AsyncConnectionPool,
    team: tuple[str, str],  # noqa: F811
    admin_db: str,
) -> None:
    asha, sam = team
    marker = await seed(ingest_pool)
    with signed_in_client(asha) as client:
        app = application(client, marker)
        # Sam's mail pointing at Asha's application: the workspace key alone allows it.
        mail(admin_db, app, "confirmation", "Sam's confirmation", user_email=sam)
        got = receipts(client, app)
    assert got.status_code == 200, got.text
    assert got.json()["confirmation_mails"] == []


async def test_co_app_10_another_workspace_and_signed_out_get_nothing(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = application(ravi, marker)
        mail(admin_db, app, "confirmation", "Ravi's confirmation")
    with signed_in_client("meera@example.com") as meera:
        other = receipts(meera, app)
        meera.cookies.clear()
        signed_out = receipts(meera, app)
    assert (other.status_code, signed_out.status_code) == (404, 401)
    assert "Ravi" not in other.text
