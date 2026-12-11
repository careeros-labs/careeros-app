"""Track this job: one click on a vendor requirement mail saves its job as an application at the
right stage, links the mail, and can be undone. Gmail is the fake from test_mail_sync; every
mail, company and person is made up."""

from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person
from tests.mail.test_mail_inbox import inbox, mail
from tests.mail.test_mail_sync import FakeGmail, at, run_sync, vendor_mail
from tests.mail.test_reply_drafts import VENDOR, connected, gmail  # noqa: F401  (fixtures)
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

NAMED = vendor_mail("Lina Park <lina@northstar-it.example>", "Example Bank", "$58/hr C2C", 10)
# The same opening (title, client, length) from another vendor, at another rate.
COPY = vendor_mail("Sam Lee <sam@bridgeworks.example>", "Example Bank", "$62/hr C2C", 5)


def track_url(mail_id: str) -> str:
    return f"/api/v1/mail/messages/{mail_id}/track"


def counts(admin_db: str, who: Person) -> tuple[Any, ...]:
    """(applications, jobs) of the person's workspace; other tests leave rows, so compare."""
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT (SELECT count(*) FROM applications WHERE workspace_id = %(w)s),"
            " (SELECT count(*) FROM jobs WHERE owner_workspace_id = %(w)s)",
            {"w": who.workspace_id},
        ).fetchone()
    assert row is not None
    return row


async def synced(app_pool: AsyncConnectionPool, fake: FakeGmail, who: Person, *mails: Any) -> None:
    for m in mails:
        fake.add(m)
    await run_sync(app_pool, fake, who)


async def test_co_mail_08_one_click_makes_the_application_and_links_the_mail(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    await synced(app_pool, gmail, connected, NAMED)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        answer = client.post(track_url(item["id"]))
        [after] = inbox(client)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["outcome"] == "tracked"
    assert body["application"]["stage"] == "screening"
    assert body["mail"]["application"]["id"] == body["application"]["id"]
    assert after["application"]["id"] == body["application"]["id"]
    job = body["job"]
    assert job["title"] == "Java Developer"
    assert job["end_client"]["value"] == "Example Bank"
    assert job["end_client"]["quote"]  # where it came from
    assert (job["pay"]["min"] or job["pay"]["max"])["amount"] == "58"
    assert job["tax_terms"]["value"] == ["c2c"]
    assert job["locations"] == ["Charlotte, NC"]
    assert job["my_application"]["id"] == body["application"]["id"]
    assert after["suggestions"] == []


async def test_co_mail_08_a_fact_the_mail_does_not_state_stays_empty(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    await synced(app_pool, gmail, connected, VENDOR)  # no client, no rate
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        body = client.post(track_url(item["id"])).json()
    job = body["job"]
    assert job["end_client"]["value"] is None
    assert job["pay"] is None
    assert job["workplace"] == "remote"  # it said Remote


async def test_co_mail_08_pressing_twice_makes_one_application(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
) -> None:
    await synced(app_pool, gmail, connected, NAMED)
    before = counts(admin_db, connected)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        first = client.post(track_url(item["id"])).json()
        second = client.post(track_url(item["id"])).json()
    assert second["outcome"] == "already_linked"
    assert second["application"]["id"] == first["application"]["id"]
    assert counts(admin_db, connected) == (before[0] + 1, before[1])


async def test_co_mail_08_the_same_opening_from_another_vendor_links_the_first_application(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
) -> None:
    await synced(app_pool, gmail, connected, NAMED, COPY)
    before = counts(admin_db, connected)
    with signed_in_client("ravi@example.com") as client:
        first, second = sorted(inbox(client), key=lambda m: m["received_at"])
        made = client.post(track_url(first["id"])).json()
        linked = client.post(track_url(second["id"])).json()
    assert made["outcome"] == "tracked"
    assert linked["outcome"] == "same_opening"
    assert linked["application"]["id"] == made["application"]["id"]
    assert counts(admin_db, connected) == (before[0] + 1, before[1])


async def test_co_mail_08_a_vendor_that_says_it_submitted_you_starts_at_submitted(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
) -> None:
    sent = vendor_mail(
        "Lina Park <lina@northstar-it.example>",
        "Example Bank",
        "$58/hr C2C",
        10,
        rest="| I have submitted your profile to the client.",
    )
    await synced(app_pool, gmail, connected, sent)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE mail_messages SET category = 'confirmation'")
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        body = client.post(track_url(item["id"])).json()
    assert body["application"]["stage"] == "submitted_by_vendor"


async def test_co_mail_08_a_mail_with_no_job_in_it_is_refused(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    note = at(mail("Ann Cole <ann@example.org>", "Interview invite", "Please pick a time."), 5)
    await synced(app_pool, gmail, connected, note)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        answer = client.post(track_url(item["id"]))
    assert answer.status_code == 422, answer.text
    assert answer.json()["error"]["code"] == "mail_has_no_job"


async def test_h7_another_persons_mail_gives_404(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    await synced(app_pool, gmail, connected, NAMED)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
    with signed_in_client("meera@example.com") as meera:
        post = meera.post(track_url(item["id"]))
        delete = meera.delete(track_url(item["id"]))
    for answer in (post, delete):
        assert answer.status_code == 404, answer.text
        assert answer.json()["error"]["code"] == "not_found"


async def test_co_mail_08_tracking_needs_sign_in_and_csrf(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    await synced(app_pool, gmail, connected, NAMED)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        url = track_url(item["id"])
        no_csrf = client.post(url, headers={"X-CSRF-Token": ""})
        no_csrf_undo = client.delete(url, headers={"X-CSRF-Token": ""})
        client.cookies.clear()
        anonymous = client.post(url)
    assert (no_csrf.status_code, no_csrf_undo.status_code, anonymous.status_code) == (403, 403, 401)


async def test_co_mail_08_undo_removes_only_what_the_click_made(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
) -> None:
    await synced(app_pool, gmail, connected, NAMED, COPY)
    before = counts(admin_db, connected)
    with signed_in_client("ravi@example.com") as client:
        first, second = sorted(inbox(client), key=lambda m: m["received_at"])
        made = client.post(track_url(first["id"])).json()
        client.post(track_url(second["id"]))  # only links to the same application
        # Undo on the mail that only linked: it unlinks and keeps the application.
        undo_link = client.delete(track_url(second["id"]))
        assert undo_link.status_code == 200, undo_link.text
        assert undo_link.json()["application"] is None
        assert client.get(f"/api/v1/applications/{made['application']['id']}").status_code == 200
        # Undo on the mail that made it: the application goes.
        undo_made = client.delete(track_url(first["id"]))
        assert undo_made.status_code == 200, undo_made.text
        assert undo_made.json()["application"] is None
        gone = client.get(f"/api/v1/applications/{made['application']['id']}")
    assert gone.status_code == 404
    assert counts(admin_db, connected) == before  # the jobs came from the sync, not the click


async def test_co_mail_08_undo_keeps_an_application_that_has_moved_on(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    await synced(app_pool, gmail, connected, NAMED)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        made = client.post(track_url(item["id"])).json()["application"]
        client.patch(
            f"/api/v1/applications/{made['id']}",
            json={"stage": "interview"},
            headers={"If-Match": f'"{made["version"]}"'},
        )
        undo = client.delete(track_url(item["id"]))
        [after] = inbox(client)
    assert undo.status_code == 409, undo.text
    assert undo.json()["error"]["code"] == "application_has_history"
    assert after["application"]["id"] == made["id"]  # still linked
