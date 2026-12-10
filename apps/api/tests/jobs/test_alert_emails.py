"""Alert digests: new jobs for saved searches by email, and one-click unsubscribe."""

import logging
import time
from datetime import timedelta
from uuid import UUID

import anyio
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.saved import alerts
from careeros_api.platform.logs import DropQueryStrings
from careeros_api.platform.mail import Email, MemoryMailer
from careeros_api.platform.worker import queue
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

WEB = "https://app.example.com"
API = "https://api.example.com"
UNSUBSCRIBE = "/api/v1/notifications/unsubscribe"


async def send_digests_for(
    user_id: UUID,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    push: alerts.Push | None = None,
) -> list[Email]:
    """Queues due digests and runs this user's one, as the worker would."""
    mailer = MemoryMailer()
    send = alerts.make_send_digest(app_pool, mailer, WEB, API, push)
    await alerts.enqueue_due_digests(app_pool, queue_pool)
    while True:
        async with queue_pool.connection() as conn:  # committed on exit, like the worker's claim
            task = await queue.claim(conn, [alerts.TASK_KIND], "w1", timedelta(seconds=30))
        if task is None:
            return mailer.sent
        if task.user_id == user_id:
            await send(task)
        async with queue_pool.connection() as conn:
            await queue.finish(conn, task)


def alert_on(client: TestClient, marker: str) -> tuple[UUID, str]:
    made = client.post(
        "/api/v1/saved-searches",
        json={"name": "Data jobs", "filters": {"q": marker}, "notify": True},
    )
    assert made.status_code == 201
    return UUID(client.get("/api/v1/me").json()["id"]), made.json()["id"]


def token_of(email: Email) -> str:
    header = dict(email.headers)["List-Unsubscribe"]
    return header.split("token=", 1)[1].rstrip(">")


async def test_co_ntf_02_digest_lists_new_matches_once(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    with signed_in_client("dana@example.com") as client:
        marker = "zq" + client.cookies["__Host-csrf"][:10].lower().replace("-", "x")
        user_id, _ = alert_on(client, marker)
    await seed_with(ingest_pool, marker)
    first = await send_digests_for(user_id, app_pool, queue_pool)
    again = await send_digests_for(user_id, app_pool, queue_pool)
    assert len(first) == 1
    assert again == []
    email = first[0]
    assert email.to == "dana@example.com"
    assert email.subject == "3 new jobs for your saved searches"
    assert "Data jobs: 3 new" in email.body
    assert "Java Developer" in email.body
    assert f"{WEB}/jobs/" in email.body
    assert f"{WEB}/unsubscribe#token=" in email.body
    headers = dict(email.headers)
    assert headers["List-Unsubscribe"].startswith(f"<{API}{UNSUBSCRIBE}?token=")
    assert headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


async def seed_with(ingest_pool: AsyncConnectionPool, marker: str) -> None:
    """The shared seed makes its own marker; rename its jobs so this test's search finds them."""
    theirs = await seed(ingest_pool)
    async with ingest_pool.connection() as conn:
        await conn.execute(
            "UPDATE jobs SET title = replace(title, %s, %s) WHERE title LIKE %s",
            (theirs, marker, f"%{theirs}"),
        )


async def test_co_ntf_04_one_click_unsubscribe_turns_alerts_off(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    with signed_in_client("omid@example.com") as client:
        marker = "zq" + client.cookies["__Host-csrf"][:10].lower().replace("-", "x")
        user_id, search_id = alert_on(client, marker)
        await seed_with(ingest_pool, marker)
        (email,) = await send_digests_for(user_id, app_pool, queue_pool)
        token = token_of(email)
        looked = client.get(f"{UNSUBSCRIBE}?token={token}")
        still_on = client.get("/api/v1/saved-searches").json()[0]["notify"]
        # A mail program sends no cookies and no CSRF token.
        client.cookies.clear()
        del client.headers["X-CSRF-Token"]
        clicked = client.post(
            f"{UNSUBSCRIBE}?token={token}",
            content="List-Unsubscribe=One-Click",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        twice = client.post(f"{UNSUBSCRIBE}?token={token}")
    with signed_in_client("omid@example.com") as client:
        searches = {s["id"]: s for s in client.get("/api/v1/saved-searches").json()}
    assert looked.status_code == 405  # opening the link never unsubscribes
    assert still_on is True
    assert (clicked.status_code, clicked.content, twice.status_code) == (204, b"", 204)
    assert searches[search_id]["notify"] is False


async def test_co_ntf_04_page_sends_the_token_in_the_body(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    with signed_in_client("rhea@example.com") as client:
        marker = "zq" + client.cookies["__Host-csrf"][:10].lower().replace("-", "x")
        user_id, _ = alert_on(client, marker)
        await seed_with(ingest_pool, marker)
        (email,) = await send_digests_for(user_id, app_pool, queue_pool)
        wrong = client.post(UNSUBSCRIBE, json={"token": "not-a-real-token"})
        on_after_wrong = client.get("/api/v1/saved-searches").json()[0]["notify"]
        right = client.post(UNSUBSCRIBE, json={"token": token_of(email)})
        off = client.get("/api/v1/saved-searches").json()[0]["notify"]
    assert (wrong.status_code, on_after_wrong) == (204, True)
    assert (right.status_code, off) == (204, False)


async def test_co_ntf_02_no_new_jobs_means_no_email(
    app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    with signed_in_client("tara@example.com") as client:
        user_id, search_id = alert_on(client, "zqnothingmatchesthis")
    assert await send_digests_for(user_id, app_pool, queue_pool) == []
    with psycopg.connect(admin_db) as conn:
        sent = conn.execute(
            "SELECT last_sent_at IS NOT NULL FROM saved_searches WHERE id = %s", (search_id,)
        ).fetchone()
    assert sent == (True,)


class BrokenMailer:
    def send(self, email: Email) -> None:
        raise OSError("mail server down")


class SlowMailer(MemoryMailer):
    def send(self, email: Email) -> None:
        time.sleep(0.6)  # a slow SMTP server; a blocking call, as smtplib is
        super().send(email)


async def claim_for(user_id: UUID, queue_pool: AsyncConnectionPool) -> queue.Task:
    while True:
        async with queue_pool.connection() as conn:
            task = await queue.claim(conn, [alerts.TASK_KIND], "w1", timedelta(seconds=30))
        assert task is not None
        if task.user_id == user_id:
            return task


async def test_co_ntf_02_a_failed_send_keeps_the_alerts_due(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
    admin_db: str,
) -> None:
    with signed_in_client("ines@example.com") as client:
        marker = "zq" + client.cookies["__Host-csrf"][:10].lower().replace("-", "x")
        user_id, search_id = alert_on(client, marker)
    await seed_with(ingest_pool, marker)
    await alerts.enqueue_due_digests(app_pool, queue_pool)
    task = await claim_for(user_id, queue_pool)
    send = alerts.make_send_digest(app_pool, BrokenMailer(), WEB, API)
    with pytest.raises(OSError, match="mail server down"):
        await send(task)
    with psycopg.connect(admin_db) as conn:
        sent = conn.execute(
            "SELECT last_sent_at FROM saved_searches WHERE id = %s", (search_id,)
        ).fetchone()
    assert sent == (None,)  # the retry will find the same new jobs


async def test_co_ntf_02_a_slow_mail_server_does_not_stop_the_worker(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    with signed_in_client("jalen@example.com") as client:
        marker = "zq" + client.cookies["__Host-csrf"][:10].lower().replace("-", "x")
        user_id, _ = alert_on(client, marker)
    await seed_with(ingest_pool, marker)
    await alerts.enqueue_due_digests(app_pool, queue_pool)
    task = await claim_for(user_id, queue_pool)
    mailer = SlowMailer()
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while not mailer.sent:
            ticks += 1
            await anyio.sleep(0.05)

    async with anyio.create_task_group() as group:
        group.start_soon(tick)
        await alerts.make_send_digest(app_pool, mailer, WEB, API)(task)
    assert len(mailer.sent) == 1
    assert ticks >= 5  # the loop kept running while the mail was being sent


def test_nfr_security_access_log_drops_the_token() -> None:
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "POST", f"{UNSUBSCRIBE}?token=secret-ab12", "1.1", 204),
        None,
    )
    assert DropQueryStrings().filter(record)
    assert "secret-ab12" not in record.getMessage()
    assert UNSUBSCRIBE in record.getMessage()
