"""Mail sync: read recent Gmail, keep only job mail (sealed), and turn it into private jobs.

Gmail and Google's token endpoint are faked by an injected HTTP client; every mail is made up.
Nothing goes over the network.
"""

import base64
import secrets
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from typing import Any
from urllib.parse import parse_qsl

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from careeros_api.identity import Principal
from careeros_api.mail import service, sync
from careeros_api.mailjobs import Message
from careeros_api.platform import crypto
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import Task
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, Person, World
from tests.mailjobs.mails import HOTLISTS, SAME_REQUIREMENT, linkedin, requirement, rows
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (an address, not a secret)
GMAIL = "/gmail/v1/users/me"
ACCESS = "fake-gmail-access"
REFRESH = "1//fake-refresh-sync"
READONLY = "https://www.googleapis.com/auth/gmail.readonly"
SETTINGS = Settings(
    env="dev",
    data_key=DATA_KEY,
    google_client_id="careeros-test.apps.googleusercontent.com",
    google_client_secret=SecretStr("fake-client-secret"),
)
KEK = crypto.load_kek(SETTINGS)
T = datetime.now(UTC)
PERSONAL = Message(
    "Mom <mom@family.example>",
    "Dinner on Sunday?",
    datetime.now(UTC),
    "Are you coming on Sunday? Bring the pie. secret-family-recipe",
)


def b64url(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


class FakeGmail:
    """The Gmail API and Google's token endpoint, as far as the sync uses them."""

    def __init__(self) -> None:
        self.raw: dict[str, dict[str, Any]] = {}
        self.newest_first: list[str] = []
        self.history_id = "1000"
        self.added: list[str] | None = []  # messages added since the stored history id
        self.token_error: str | None = None
        self.busy: dict[str, int] = {}  # message id -> how many 429 answers before a 200
        self.calls: list[tuple[str, dict[str, str]]] = []

    def add(self, msg: Message, labels: tuple[str, ...] = ("INBOX",)) -> str:
        message_id = secrets.token_hex(8)
        parts = []
        if msg.text:
            parts.append({"mimeType": "text/plain", "body": {"data": b64url(msg.text)}})
        if msg.html:
            parts.append({"mimeType": "text/html", "body": {"data": b64url(msg.html)}})
        headers = [
            {"name": "From", "value": msg.sender},
            {"name": "Subject", "value": msg.subject},
            {"name": "Date", "value": format_datetime(msg.date)},
        ]
        self.raw[message_id] = {
            "id": message_id,
            "threadId": f"t{message_id}",
            "labelIds": list(labels),
            "snippet": (msg.text or msg.subject)[:60],
            "internalDate": str(int(msg.date.timestamp() * 1000)),
            "payload": {"mimeType": "multipart/alternative", "headers": headers, "parts": parts},
        }
        self.newest_first.insert(0, message_id)
        return message_id

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        params = dict(url.params)
        if request.method == "POST" and str(url) == TOKEN_URL:
            form = dict(parse_qsl(request.content.decode()))
            self.calls.append(("token", form))
            if self.token_error:
                return httpx2.Response(400, json={"error": self.token_error})
            assert form["grant_type"] == "refresh_token"
            assert form["refresh_token"] == REFRESH
            return httpx2.Response(200, json={"access_token": ACCESS, "expires_in": 3599})
        assert url.host == "gmail.googleapis.com"
        assert request.headers["authorization"] == f"Bearer {ACCESS}"
        path = url.path
        self.calls.append((path.removeprefix(GMAIL), params))
        if path == f"{GMAIL}/profile":
            return httpx2.Response(200, json={"historyId": self.history_id})
        if path == f"{GMAIL}/history":
            if self.added is None:
                return httpx2.Response(404, json={"error": {"code": 404}})
            added = [{"message": {"id": m, "threadId": f"t{m}"}} for m in self.added]
            history = [{"id": self.history_id, "messagesAdded": added}] if added else []
            return httpx2.Response(200, json={"history": history, "historyId": self.history_id})
        if path == f"{GMAIL}/messages":
            start = int(params.get("pageToken", "0"))
            size = int(params["maxResults"])
            page = self.newest_first[start : start + size]
            body: dict[str, Any] = {"messages": [{"id": m, "threadId": f"t{m}"} for m in page]}
            if start + size < len(self.newest_first):
                body["nextPageToken"] = str(start + size)
            return httpx2.Response(200, json=body)
        message_id = path.rsplit("/", 1)[1]
        if self.busy.get(message_id):
            self.busy[message_id] -= 1
            return httpx2.Response(429, json={"error": {"code": 429}})
        assert params["format"] == "full"
        return httpx2.Response(200, json=self.raw[message_id])

    def gets(self) -> list[str]:
        return [path for path, _ in self.calls if path.startswith("/messages/")]

    def lists(self) -> list[dict[str, str]]:
        return [params for path, params in self.calls if path == "/messages"]


def at(msg: Message, minutes_ago: int) -> Message:
    return replace(msg, date=datetime.now(UTC) - timedelta(minutes=minutes_ago))


def ravi_principal(world: World) -> Principal:
    return Principal(world.ravi.user_id, world.ravi.workspace_id, b"")


def clean(admin_db: str) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "DELETE FROM applications WHERE job_id IN (SELECT id FROM jobs WHERE source = 'mail')"
        )
        conn.execute("DELETE FROM jobs WHERE source = 'mail'")
        conn.execute("DELETE FROM mail_messages")
        conn.execute("DELETE FROM mail_accounts")
        conn.execute("DELETE FROM tasks WHERE kind = %s", (sync.TASK_KIND,))


@pytest.fixture
def gmail(admin_db: str, world: World) -> Iterator[FakeGmail]:
    clean(admin_db)
    yield FakeGmail()
    clean(admin_db)


@pytest.fixture
async def connected(app_pool: AsyncConnectionPool, world: World, gmail: FakeGmail) -> Person:
    await service.save(
        app_pool, KEK, ravi_principal(world), "ravi@example.com", [READONLY], REFRESH
    )
    return world.ravi


async def run_sync(
    app_pool: AsyncConnectionPool, gmail: FakeGmail, who: Person, cap: int = 200
) -> list[float]:
    """Runs one mail.sync task as the worker would; returns the back-off waits it asked for."""
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(gmail.handle))
    handler = sync.make_sync_mail(app_pool, KEK, SETTINGS, http, cap=cap, sleep=sleep)
    task = Task(0, sync.TASK_KIND, "test", who.workspace_id, who.user_id, {}, 1, 8, 0)
    await handler(task)
    return waits


def stored(admin_db: str) -> list[dict[str, Any]]:
    with psycopg.connect(admin_db) as conn, conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute("SELECT * FROM mail_messages ORDER BY received_at")
        return cur.fetchall()


def account(admin_db: str) -> dict[str, Any]:
    with psycopg.connect(admin_db) as conn, conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute("SELECT * FROM mail_accounts")
        row = cur.fetchone()
    assert row is not None
    return row


def mail_cards(client: TestClient) -> list[dict[str, Any]]:
    """Every job card in the person's search that came from mail (the run shares one database)."""
    cards: list[dict[str, Any]] = []
    params: dict[str, Any] = {"limit": 100}
    while True:
        page = client.get("/api/v1/jobs/search", params=params).json()
        cards += [card for card in page["items"] if card["from_mail"] is not None]
        if not page["next_cursor"]:
            return cards
        params["cursor"] = page["next_cursor"]


async def test_e5_e6_first_sync_lists_14_days_and_keeps_only_job_mail(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    vendor = gmail.add(at(SAME_REQUIREMENT[0], 30))
    alert = gmail.add(
        at(
            Message(
                "LinkedIn <jobalerts-noreply@linkedin.com>", "3 jobs", T, html=linkedin(rows(3))
            ),
            20,
        )
    )
    gmail.add(at(HOTLISTS[0], 10))
    gmail.add(PERSONAL)

    await run_sync(app_pool, gmail, connected)

    [listed] = gmail.lists()
    assert listed["q"] == "newer_than:14d"
    assert [call for call, _ in gmail.calls if call == "/history"] == []
    kept = stored(admin_db)
    assert [(r["provider_id"], r["kind"]) for r in kept] == [
        (vendor, "vendor_requirement"),
        (alert, "job_alert"),
    ]
    assert kept[0]["from_address"] == "arjun@talentbridge.example"
    assert kept[0]["thread_id"] == f"t{vendor}"
    assert kept[0]["category"] is None
    assert kept[1]["body_enc"] is None  # an alert's links are kept as jobs; its body is not needed
    row = account(admin_db)
    assert row["history_id"] == "1000"
    assert row["last_sync_at"] is not None
    assert row["needs_reconnect"] is False


async def test_e5_e6_next_sync_reads_only_the_history_since_the_last(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 30))
    await run_sync(app_pool, gmail, connected)
    gmail.calls.clear()
    new = gmail.add(
        at(requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"), 1)
    )
    gmail.added, gmail.history_id = [new], "1100"

    await run_sync(app_pool, gmail, connected)

    assert gmail.lists() == []
    [(_, params)] = [c for c in gmail.calls if c[0] == "/history"]
    assert params["startHistoryId"] == "1000"
    assert params["historyTypes"] == "messageAdded"
    assert gmail.gets() == [f"/messages/{new}"]
    assert len(stored(admin_db)) == 2
    assert account(admin_db)["history_id"] == "1100"


async def test_e5_e6_history_too_old_falls_back_to_the_14_day_list(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    first = gmail.add(at(SAME_REQUIREMENT[0], 30))
    await run_sync(app_pool, gmail, connected)
    gmail.calls.clear()
    second = gmail.add(
        at(requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"), 1)
    )
    gmail.added, gmail.history_id = None, "5000"

    await run_sync(app_pool, gmail, connected)

    assert [params["q"] for params in gmail.lists()] == ["newer_than:14d"]
    assert gmail.gets() == [f"/messages/{second}"]  # the one already kept is not fetched again
    assert {r["provider_id"] for r in stored(admin_db)} == {first, second}
    assert account(admin_db)["history_id"] == "5000"


async def test_co_mail_quota_429_backs_off_then_reads_the_message(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    busy = gmail.add(at(SAME_REQUIREMENT[0], 30))
    gmail.busy[busy] = 2

    waits = await run_sync(app_pool, gmail, connected)

    assert waits == [1, 2]
    assert [r["provider_id"] for r in stored(admin_db)] == [busy]


async def test_co_mail_quota_still_busy_keeps_what_was_read_and_retries_later(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    busy = gmail.add(at(SAME_REQUIREMENT[1], 30))
    gmail.add(at(SAME_REQUIREMENT[0], 20))  # newest first: read before Gmail turns busy
    gmail.busy[busy] = 99

    with pytest.raises(sync.GmailBusyError):
        await run_sync(app_pool, gmail, connected)

    assert len(stored(admin_db)) == 1
    row = account(admin_db)
    assert (row["history_id"], row["last_sync_at"]) == (None, None)  # the retry lists again


async def test_co_mail_one_run_reads_at_most_the_cap(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    for n in range(5):
        gmail.add(
            at(requirement("Sam Lee <sam@quickhire.example>", "pipe", rate=f"${60 + n}/hr C2C"), n)
        )

    await run_sync(app_pool, gmail, connected, cap=3)

    assert len(gmail.gets()) == 3
    assert len(stored(admin_db)) == 3


async def test_co_mail_12_bodies_and_snippets_are_stored_sealed(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str, world: World
) -> None:
    marker = "signature-line-7Q2"
    msg = at(SAME_REQUIREMENT[0], 5)
    gmail.add(replace(msg, text=f"{msg.text}\nThanks,\nArjun {marker}"))

    await run_sync(app_pool, gmail, connected)

    [row] = stored(admin_db)
    assert marker.encode() not in bytes(row["body_enc"])
    assert b"Java Developer" not in bytes(row["snippet_enc"])
    ravi = world.ravi
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as conn:
        dek = await crypto.data_key(conn, KEK, ravi.user_id)
    bound = crypto.bound_to(
        "mail_messages", "body_enc", world.ravi.workspace_id, world.ravi.user_id, row["id"]
    )
    assert marker in crypto.unseal(dek, bytes(row["body_enc"]), bound).decode()
    with psycopg.connect(admin_db) as db:
        texts = db.execute("SELECT raw_text FROM jobs WHERE source = 'mail'").fetchall()
    assert texts
    assert all(marker not in text for (text,) in texts)


async def test_e6_b9_three_vendors_one_requirement_make_one_job(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 7))
    gmail.add(at(SAME_REQUIREMENT[2], 2))
    gmail.add(at(SAME_REQUIREMENT[1], 31))  # the first to arrive is read last

    await run_sync(app_pool, gmail, connected)

    with signed_in_client("ravi@example.com") as client:
        [card] = mail_cards(client)
        detail = client.get(f"/api/v1/jobs/{card['id']}").json()
    assert card["title"] == "Java Developer"
    from_mail = card["from_mail"]
    assert from_mail["vendors"] == 3
    assert from_mail["alert_only"] is False
    assert sorted(from_mail["vendor_names"]) == ["Arjun Rao", "Lina Park", "Meera Shah"]
    first = datetime.fromisoformat(from_mail["first_arrived_at"])
    assert abs(first - (datetime.now(UTC) - timedelta(minutes=31))) < timedelta(minutes=1)
    assert detail["from_mail"] == from_mail
    assert detail["pay"] is not None


async def test_e6_hotlist_makes_no_job_and_is_not_kept(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    for hotlist in HOTLISTS:
        gmail.add(at(hotlist, 3))

    await run_sync(app_pool, gmail, connected)

    assert stored(admin_db) == []
    with psycopg.connect(admin_db) as conn:
        assert conn.execute("SELECT count(*) FROM jobs WHERE source = 'mail'").fetchone() == (0,)


async def test_e5_alert_digest_gives_alert_only_jobs_merged_by_link(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    digest = Message(
        "LinkedIn <jobalerts-noreply@linkedin.com>", "3 jobs", T, html=linkedin(rows(3))
    )
    gmail.add(at(digest, 60))
    gmail.add(at(digest, 5))  # the same jobs again the next day

    await run_sync(app_pool, gmail, connected)

    with signed_in_client("ravi@example.com") as client:
        cards = mail_cards(client)
    assert len(cards) == 3
    assert {card["title"] for card in cards} == {
        "Backend Engineer (Python)",
        "Senior Software Engineer, Platform",
        "Python Developer",
    }
    for card in cards:
        assert card["from_mail"]["alert_only"] is True
        assert card["from_mail"]["vendors"] == 0
        assert card["company_as_given"]["value"] in {
            "Northwind Analytics",
            "Bluestem Health",
            "Prairie Fintech",
        }
    with psycopg.connect(admin_db) as conn:
        assert conn.execute("SELECT count(*) FROM mail_job_sources").fetchone() == (6,)


async def test_h7_another_workspace_never_sees_mail_jobs(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 7))
    await run_sync(app_pool, gmail, connected)
    with psycopg.connect(admin_db) as conn:
        [(job_id,)] = conn.execute("SELECT id FROM jobs WHERE source = 'mail'").fetchall()

    with signed_in_client("meera@example.com") as meera:
        assert mail_cards(meera) == []
        assert meera.get(f"/api/v1/jobs/{job_id}").status_code == 404
        assert meera.get("/api/v1/mail/status").json()["counts"] == {"messages": 0, "jobs": 0}


async def test_co_mail_01_co_ux_11_delete_data_removes_mail_and_mail_only_jobs_not_applied(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 7))
    gmail.add(at(requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"), 3))
    await run_sync(app_pool, gmail, connected)

    google = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda _: httpx2.Response(200)))
    with signed_in_client("ravi@example.com", google_http=google) as client:
        cards = mail_cards(client)
        assert len(cards) == 2
        assert client.get("/api/v1/mail/status").json()["counts"] == {"messages": 2, "jobs": 2}
        applied = cards[0]["id"]
        assert client.post("/api/v1/applications", json={"job_id": applied}).status_code == 201

        assert client.delete("/api/v1/mail", params={"delete_data": "true"}).status_code == 204

        assert client.get(f"/api/v1/jobs/{applied}").status_code == 200
        assert client.get(f"/api/v1/jobs/{cards[1]['id']}").status_code == 404
    assert stored(admin_db) == []
    with psycopg.connect(admin_db) as conn:
        assert conn.execute("SELECT count(*) FROM mail_job_sources").fetchone() == (0,)


async def test_co_mail_01_disconnect_without_delete_data_keeps_the_mail_jobs(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 7))
    await run_sync(app_pool, gmail, connected)
    google = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda _: httpx2.Response(200)))
    with signed_in_client("ravi@example.com", google_http=google) as client:
        assert client.delete("/api/v1/mail").status_code == 204
        assert len(mail_cards(client)) == 1
    assert len(stored(admin_db)) == 1


async def test_co_mail_12_job_mail_bodies_are_kept_at_most_90_days(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 91 * 24 * 60))
    gmail.add(at(SAME_REQUIREMENT[1], 5))

    await run_sync(app_pool, gmail, connected)

    assert len(stored(admin_db)) == 1
    with signed_in_client("ravi@example.com") as client:
        [card] = mail_cards(client)
    assert card["from_mail"]["vendors"] == 2  # who sent it stays; the old body does not


async def test_co_mail_invalid_grant_marks_reconnect_and_stops_syncing(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 7))
    gmail.token_error = "invalid_grant"  # noqa: S105 (an OAuth error code, not a secret)

    await run_sync(app_pool, gmail, connected)

    assert account(admin_db)["needs_reconnect"] is True
    assert stored(admin_db) == []
    gmail.calls.clear()
    await run_sync(app_pool, gmail, connected)
    assert gmail.calls == []
    with signed_in_client("ravi@example.com") as client:
        status = client.get("/api/v1/mail/status").json()
    assert (status["connected"], status["needs_reconnect"]) == (True, True)


async def test_co_mail_scheduler_queues_due_mailboxes_and_sync_now(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    async def queued() -> list[Task]:
        await sync.enqueue_due_syncs(app_pool, queue_pool, every_minutes=15)
        found = []
        async with queue_pool.connection() as conn:
            while task := await queue.claim(conn, [sync.TASK_KIND], "w1", timedelta(seconds=30)):
                found.append(task)
                await queue.finish(conn, task)
        return found

    [task] = await queued()  # connected, never synced
    assert (task.workspace_id, task.user_id) == (connected.workspace_id, connected.user_id)
    await run_sync(app_pool, gmail, connected)
    assert await queued() == []

    with signed_in_client("ravi@example.com") as client:
        assert client.post("/api/v1/mail/sync").status_code == 202
        status = client.get("/api/v1/mail/status").json()
    assert status["last_sync_at"] is not None
    assert len(await queued()) == 1


def test_co_mail_sync_now_needs_a_mailbox_and_is_limited_to_one_a_minute(
    world: World, gmail: FakeGmail, admin_db: str
) -> None:
    email = f"sync-{secrets.token_hex(4)}@example.com"
    with signed_in_client(email, limit_mail_sync_per_user=1) as client:
        first = client.post("/api/v1/mail/sync")
        assert first.status_code == 409
        assert first.json()["error"]["code"] == "mail_not_connected"
        second = client.post("/api/v1/mail/sync")
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "rate_limited"
        del client.headers["X-CSRF-Token"]
        assert client.post("/api/v1/mail/sync").json()["error"]["code"] == "csrf_failed"


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("token_enc", b"x"),
        ("address", "x@example.com"),
        ("scopes", ["x"]),
        ("user_id", None),
        ("provider", "google"),
        ("connected_at", None),
    ],
)
async def test_nfr_09_app_may_update_only_the_sync_columns_of_a_mailbox(
    app_pool: AsyncConnectionPool, connected: Person, column: str, value: object
) -> None:
    ravi = connected
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as conn:
        await conn.execute(
            "UPDATE mail_accounts SET last_sync_at = now(), history_id = '1',"
            " sync_requested_at = now(), needs_reconnect = false"
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(
            app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id
        ) as conn:
            await conn.execute(
                sql.SQL("UPDATE mail_accounts SET {} = %s").format(sql.Identifier(column)),
                (value,),
            )
