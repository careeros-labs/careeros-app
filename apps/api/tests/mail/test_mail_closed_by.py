"""A closed application says which mail closed it: the sender, the mail's own date and what it
was, so the list can say "Not selected · by mail from X on Dec 8" instead of a day it was marked.
Only while the newest move into the stage is that mail's; a later move by the person wins."""

from datetime import datetime

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person
from tests.mail.test_mail_auto_move import (
    LEVER,
    auto_off_after,  # noqa: F401 (fixture)
    confirmed_rejections,
    move,
    proven,  # noqa: F401 (fixture)
    stage,
    thread,
    turn_on,
)
from tests.mail.test_mail_inbox import (
    apply_to,
    company,
    connected,  # noqa: F401 (fixture)
    gmail,  # noqa: F401 (fixture)
    posting,
    rejection,
)
from tests.mail.test_mail_sync import FakeGmail, run_sync
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio


async def test_f3_a_rejection_by_mail_names_its_mail_until_the_person_moves_it(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,  # noqa: F811
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        assert stage(client, app)["closed_by_mail"] is None  # open: nothing closed it
        confirmed_rejections(admin_db, connected, app["id"], 10)
        thread(gmail, name, rejection(name), "t-closed-by")
        await run_sync(app_pool, gmail, connected)
        closed = stage(client, app)
        listed = next(
            a
            for a in client.get("/api/v1/applications?stage=rejected").json()["items"]
            if a["id"] == app["id"]
        )
        withdrawn = move(client, closed, "withdrawn")
    assert closed["stage"] == "rejected"
    by_mail = closed["closed_by_mail"]
    assert (by_mail["from_address"], by_mail["category"]) == (LEVER, "rejection")
    # The mail's own date, not the day the stage was marked.
    assert datetime.fromisoformat(by_mail["received_at"]) < datetime.fromisoformat(
        closed["stage_changed_at"]
    )
    assert listed["closed_by_mail"] == by_mail
    assert withdrawn["closed_by_mail"] is None  # the person's own move is the newest


async def test_f3_deleting_the_closing_mail_drops_it_from_the_application(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,  # noqa: F811
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 10)
        thread(gmail, name, rejection(name), "t-closed-gone")
        await run_sync(app_pool, gmail, connected)
        closed = stage(client, app)
        mail_id = _closing_mail(admin_db, app["id"])
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM mail_messages WHERE id = %s", (mail_id,))
        after = stage(client, app)
    assert closed["closed_by_mail"] is not None
    # Read through a join at query time: no sender or date is left behind once the mail is gone.
    assert after["stage"] == "rejected"
    assert after["closed_by_mail"] is None


def _closing_mail(admin_db: str, application_id: str) -> str:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT data->>'mail_id' FROM application_events WHERE application_id = %s"
            " AND actor = 'system' ORDER BY at DESC LIMIT 1",
            (application_id,),
        ).fetchone()
    assert row is not None
    return str(row[0])
