"""Mail sync: read recent Gmail, keep only job mail (sealed), and turn it into private jobs.

Gmail and Google's token endpoint are faked by an injected HTTP client; every mail is made up.
Nothing goes over the network.
"""

import base64
import logging
import secrets
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime, parseaddr
from typing import Any
from urllib.parse import parse_qsl
from uuid import UUID, uuid7

import anyio
import httpx2
import psycopg
import pydantic
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from careeros_api.identity import Principal
from careeros_api.jobs import repo as jobs_repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.mail import service, sync
from careeros_api.mailjobs import Message, jobs_from_mail
from careeros_api.platform import crypto, limits
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import Task
from careeros_api.platform.worker.runner import run_once
from careeros_api.profile import service as profile_service
from careeros_api.profile.schemas import ContactDetails
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, Person, World
from tests.mailjobs.mails import (
    HOTLISTS,
    SAME_REQUIREMENT,
    linkedin,
    mail,
    monster,
    requirement,
    rows,
)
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
        self.history_busy = 0  # how many 429 answers the history call gives before a 200
        self.broken: set[str] = set()  # message ids whose full fetch always fails
        self.on_full: Callable[[str], None] = lambda _: None
        self.calls: list[tuple[str, dict[str, str]]] = []

    def add(
        self,
        msg: Message,
        labels: tuple[str, ...] = ("INBOX",),
        received: datetime | None = None,
        *,
        thread: str | None = None,
        headers: dict[str, str] | None = None,
        calendar: str = "",
        gmail_check: bool = True,
    ) -> str:
        """received: when Gmail got it (internalDate); the Date line is the sender's msg.date.
        thread: the Gmail thread (a new one by default); headers: more header lines; calendar:
        an invite's .ics text, sent inline as Gmail does; gmail_check=False leaves out Gmail's
        Authentication-Results."""
        message_id = secrets.token_hex(8)
        parts = []
        if msg.text:
            parts.append({"mimeType": "text/plain", "body": {"data": b64url(msg.text)}})
        if msg.html:
            parts.append({"mimeType": "text/html", "body": {"data": b64url(msg.html)}})
        if calendar:
            parts.append({"mimeType": "text/calendar", "body": {"data": b64url(calendar)}})
        # Gmail adds its own sender check to every mail it receives; here it passes unless a test
        # gives its own Authentication-Results or none. The passing default keeps the older tests
        # (auto-move, drafts) about a clean sender, as real Gmail mail from a clean sender is.
        domain = parseaddr(msg.sender)[1].rpartition("@")[2]
        passed = f"mx.google.com; dkim=pass header.i=@{domain}; dmarc=pass header.from={domain}"
        checked = {"Authentication-Results": passed} if gmail_check else {}
        header_lines = [
            {"name": "From", "value": msg.sender},
            {"name": "Subject", "value": msg.subject},
            {"name": "Date", "value": format_datetime(msg.date)},
            *(
                {"name": name, "value": value}
                for name, value in (checked | (headers or {})).items()
            ),
        ]
        self.raw[message_id] = {
            "id": message_id,
            "threadId": thread or f"t{message_id}",
            "labelIds": list(labels),
            "snippet": (msg.text or msg.subject)[:60],
            "internalDate": str(int((received or msg.date).timestamp() * 1000)),
            "payload": {
                "mimeType": "multipart/alternative",
                "headers": header_lines,
                "parts": parts,
            },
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
            if self.history_busy:
                self.history_busy -= 1
                return httpx2.Response(429, json={"error": {"code": 429}})
            if self.added is None:
                return httpx2.Response(404, json={"error": {"code": 404}})
            added = [
                {"message": {k: self.raw[m][k] for k in ("id", "threadId", "labelIds")}}
                for m in self.added
            ]
            history = [{"id": self.history_id, "messagesAdded": added}] if added else []
            return httpx2.Response(200, json={"history": history, "historyId": self.history_id})
        if path == f"{GMAIL}/messages":
            start = int(params.get("pageToken", "0"))
            size = int(params["maxResults"])
            listed = [
                m
                for m in self.newest_first
                if "-in:drafts" not in params["q"] or "DRAFT" not in self.raw[m]["labelIds"]
            ]
            page = listed[start : start + size]
            body: dict[str, Any] = {"messages": [{"id": m, "threadId": f"t{m}"} for m in page]}
            if start + size < len(listed):
                body["nextPageToken"] = str(start + size)
            return httpx2.Response(200, json=body)
        return self.message(request)

    def message(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        params = dict(url.params)
        message_id = url.path.rsplit("/", 1)[1]
        if self.busy.get(message_id):
            self.busy[message_id] -= 1
            return httpx2.Response(429, json={"error": {"code": 429}})
        raw = self.raw[message_id]
        if params["format"] == "metadata":
            wanted = set(url.params.get_list("metadataHeaders"))
            assert wanted == {"From", "To", "Subject"}
            headers = [h for h in raw["payload"]["headers"] if h["name"] in wanted]
            meta = {k: v for k, v in raw.items() if k not in ("payload", "snippet")}
            return httpx2.Response(200, json=meta | {"payload": {"headers": headers}})
        assert params["format"] == "full"
        self.on_full(message_id)
        if message_id in self.broken:
            return httpx2.Response(500, json={"error": {"code": 500}})
        return httpx2.Response(200, json=raw)

    def fulls(self) -> list[str]:
        """Ids fetched in full, in order."""
        return [
            path.rsplit("/", 1)[1]
            for path, params in self.calls
            if path.startswith("/messages/") and params.get("format") == "full"
        ]

    def metas(self) -> list[str]:
        return [
            path.rsplit("/", 1)[1]
            for path, params in self.calls
            if path.startswith("/messages/") and params.get("format") == "metadata"
        ]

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
        conn.execute("DELETE FROM tasks WHERE kind = ANY(%s)", ([sync.TASK_KIND, sync.CHECK_KIND],))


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


async def test_e5_e6_first_sync_lists_24_months_and_keeps_only_job_mail(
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
    hotlist = gmail.add(at(HOTLISTS[0], 10))
    personal = gmail.add(PERSONAL)

    await run_sync(app_pool, gmail, connected)

    [listed] = gmail.lists()
    assert listed["q"] == "newer_than:24m -in:drafts"
    assert [call for call, _ in gmail.calls if call == "/history"] == []
    assert gmail.metas() == [vendor, alert, hotlist, personal]  # oldest first
    assert gmail.fulls() == [vendor, alert, hotlist]  # the personal mail is never read in full
    kept = stored(admin_db)
    assert [(r["provider_id"], r["kind"]) for r in kept] == [
        (vendor, "vendor_requirement"),
        (alert, "job_alert"),
    ]
    assert kept[0]["from_address"] == "arjun@talentbridge.example"
    assert kept[0]["thread_id"] == f"t{vendor}"
    assert kept[0]["category"] == "recruiter_outreach"  # a vendor's requirement, by the rules
    assert kept[1]["category"] == "unknown"  # an alert is kept for its jobs, not as mail
    assert kept[1]["body_enc"] is None  # an alert's links are kept as jobs; its body is not needed
    row = account(admin_db)
    assert row["history_id"] == "1000"
    assert row["last_sync_at"] is not None
    assert row["needs_reconnect"] is False


async def test_e2_status_shows_the_share_of_kept_mail_that_could_not_be_sorted(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com") as client:
        assert client.get("/api/v1/mail/status").json()["unknown_share"] is None
    gmail.add(at(SAME_REQUIREMENT[0], 30), thread="t-req")
    gmail.add(
        at(
            Message(
                "LinkedIn <jobalerts-noreply@linkedin.com>", "3 jobs", T, html=linkedin(rows(3))
            ),
            20,
        )
    )
    gmail.add(
        at(Message("Arjun <arjun@talentbridge.example>", "Re: times", T, "Tuesday works."), 10),
        thread="t-req",
    )

    await run_sync(app_pool, gmail, connected)

    assert [r["category"] for r in stored(admin_db)] == ["recruiter_outreach", "unknown", "unknown"]
    with signed_in_client("ravi@example.com") as client:
        status = client.get("/api/v1/mail/status").json()
    assert status["counts"]["messages"] == 3
    # The alert was sorted (it is kept for its jobs); only the thread reply was not.
    assert status["unknown_share"] == pytest.approx(1 / 3)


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
    assert gmail.fulls() == [new]
    assert len(stored(admin_db)) == 2
    assert account(admin_db)["history_id"] == "1100"


async def test_e5_e6_history_too_old_falls_back_to_the_24_month_list(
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

    assert [params["q"] for params in gmail.lists()] == ["newer_than:24m -in:drafts"]
    assert gmail.metas() == [second]  # the one already kept is not fetched again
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
    gmail.add(at(SAME_REQUIREMENT[1], 30))  # oldest first: read before Gmail turns busy
    busy = gmail.add(at(SAME_REQUIREMENT[0], 20))
    gmail.busy[busy] = 99

    with pytest.raises(sync.GmailBusyError):
        await run_sync(app_pool, gmail, connected)

    assert len(stored(admin_db)) == 1
    row = account(admin_db)
    assert (row["history_id"], row["last_sync_at"]) == ("1000", None)
    assert (row["backfill_ids"], row["pending_ids"]) == ([busy], [])
    assert row["last_run"]["result"] == "busy"

    gmail.busy.clear()
    await run_sync(app_pool, gmail, connected)
    assert len(stored(admin_db)) == 2
    assert len(gmail.lists()) == 1  # the retry carries on; it does not list again
    assert account(admin_db)["history_id"] == "1000"


async def test_co_mail_one_run_reads_at_most_the_cap_oldest_first_and_the_next_carries_on(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    ids = [
        gmail.add(
            at(
                requirement("Sam Lee <sam@quickhire.example>", "pipe", rate=f"${60 + n}/hr C2C"),
                9 - n,
            )
        )
        for n in range(5)
    ]

    await run_sync(app_pool, gmail, connected, cap=3)

    assert gmail.fulls() == ids[:3]
    assert len(stored(admin_db)) == 3
    assert (account(admin_db)["history_id"], account(admin_db)["backfill_ids"]) == (
        "1000",
        ids[3:],
    )
    await run_sync(app_pool, gmail, connected, cap=3)
    assert gmail.fulls() == ids
    assert account(admin_db)["history_id"] == "1000"


async def test_co_mail_b1_no_job_mail_is_lost_past_the_cap(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    def vendor(n: int, minutes: int) -> str:
        mail = requirement("Sam Lee <sam@quickhire.example>", "pipe", rate=f"${50 + n}/hr C2C")
        return gmail.add(at(mail, minutes))

    day = 24 * 60
    jobs = [vendor(n, 13 * day + n) for n in range(3)]  # the oldest mail of the 14 days
    for n in range(444):
        gmail.add(at(replace(PERSONAL, subject=f"Family news {n}"), 13 * day - 40 * n))
        if n == 222:
            jobs.append(vendor(3, 13 * day - 40 * n - 1))
    jobs.append(vendor(4, 0))  # the newest
    assert len(gmail.newest_first) == 449

    left = []
    for _ in range(3):
        await run_sync(app_pool, gmail, connected)
        left.append(len(account(admin_db)["backfill_ids"]))

    assert left == [249, 49, 0]
    assert {r["provider_id"] for r in stored(admin_db)} == set(jobs)
    assert len(gmail.lists()) == 1  # listed once; the next runs carry on from the saved ids
    assert len(gmail.metas()) == 449
    assert account(admin_db)["backfill_ids"] == []


async def test_co_mail_b1_history_past_the_cap_is_read_in_batches_too(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    await run_sync(app_pool, gmail, connected)
    gmail.calls.clear()
    first = gmail.add(at(SAME_REQUIREMENT[0], 30))
    others = [gmail.add(at(replace(PERSONAL, subject=f"News {n}"), 20)) for n in range(4)]
    gmail.added, gmail.history_id = [first, *others], "2000"

    await run_sync(app_pool, gmail, connected, cap=2)
    assert account(admin_db)["history_id"] == "1000"
    await run_sync(app_pool, gmail, connected, cap=2)
    await run_sync(app_pool, gmail, connected, cap=2)

    assert [p for p, _ in gmail.calls if p == "/history"] == ["/history"]
    assert gmail.metas() == [first, *others]
    assert account(admin_db)["history_id"] == "2000"
    assert [r["provider_id"] for r in stored(admin_db)] == [first]


async def test_co_mail_backfill_reads_a_year_over_several_runs_and_shows_progress(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    now = datetime.now(UTC)
    for month in range(11, 4, -1):
        msg = requirement("Sam Lee <sam@quickhire.example>", "pipe", rate=f"${50 + month}/hr C2C")
        gmail.add(msg, received=now - timedelta(days=30 * month))

    def older_mail() -> object:
        with signed_in_client("ravi@example.com") as client:
            return client.get("/api/v1/mail/status").json()["older_mail"]

    assert older_mail() is None
    progress = []
    for _ in range(3):
        before = len(gmail.metas())
        await run_sync(app_pool, gmail, connected, cap=3)
        assert len(gmail.metas()) - before <= 3
        progress.append((older_mail(), account(admin_db)["history_id"]))

    assert progress == [
        ({"read": 3, "total": 7}, "1000"),
        ({"read": 6, "total": 7}, "1000"),
        (None, "1000"),
    ]
    assert len(gmail.lists()) == 1
    assert len(stored(admin_db)) == 7

    gmail.calls.clear()
    new = gmail.add(at(requirement("Sam Lee <sam@quickhire.example>", "block"), 1))
    gmail.added, gmail.history_id = [new], "1100"
    await run_sync(app_pool, gmail, connected, cap=3)

    assert gmail.lists() == []
    assert [p for p, _ in gmail.calls if p == "/history"] == ["/history"]
    assert gmail.fulls() == [new]
    assert older_mail() is None


async def test_co_mail_new_mail_during_a_backfill_is_read_in_the_next_run(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    now = datetime.now(UTC)
    old = []
    for month in range(11, 4, -1):
        msg = requirement("Sam Lee <sam@quickhire.example>", "pipe", rate=f"${50 + month}/hr C2C")
        old.append(gmail.add(msg, received=now - timedelta(days=30 * month)))
    await run_sync(app_pool, gmail, connected, cap=3)
    assert account(admin_db)["history_id"] == "1000"  # taken when the year was listed
    invite = Message(
        "Lee Park <lee@juniper.example>",
        "Interview invitation: Data Engineer",
        now,
        "We would like to invite you to an interview next week.",
    )
    new = gmail.add(invite)
    gmail.added, gmail.history_id = [new], "1100"
    before = len(gmail.metas())

    await run_sync(app_pool, gmail, connected, cap=3)

    assert gmail.metas()[before:] == [new, old[3], old[4]]  # new mail first, then older mail
    assert account(admin_db)["history_id"] == "1100"  # moves although older mail is left
    assert account(admin_db)["backfill_ids"] == old[5:]
    gmail.added = []
    for _ in range(2):
        start = len(gmail.metas())
        await run_sync(app_pool, gmail, connected, cap=3)
        assert len(gmail.metas()) - start <= 3
    assert {r["provider_id"] for r in stored(admin_db)} == {*old, new}
    row = account(admin_db)
    assert (row["backfill_ids"], row["backfill_total"], row["history_id"]) == ([], None, "1100")
    assert len(gmail.lists()) == 1


async def test_co_mail_drafts_are_never_listed_or_read(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    draft = gmail.add(at(SAME_REQUIREMENT[0], 9), labels=("DRAFT",))
    job = gmail.add(at(SAME_REQUIREMENT[1], 5))
    await run_sync(app_pool, gmail, connected)
    later_draft = gmail.add(at(SAME_REQUIREMENT[2], 1), labels=("DRAFT",))
    gmail.added, gmail.history_id = [later_draft], "1100"
    await run_sync(app_pool, gmail, connected)

    assert gmail.metas() == [job]
    assert gmail.fulls() == [job]
    assert draft not in str(gmail.lists())
    assert [r["provider_id"] for r in stored(admin_db)] == [job]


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


@pytest.fixture
async def named(app_pool: AsyncConnectionPool, world: World, admin_db: str) -> AsyncIterator[None]:
    """Ravi has a profile with his first and last name."""
    who = ravi_principal(world)
    profile = await profile_service.create_profile(app_pool, who, "Main")
    details = ContactDetails(first_name="Ravi", last_name="Kumar")
    await profile_service.put_contact(app_pool, KEK, who, profile.id, details)
    yield
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM profiles WHERE id = %s", (profile.id,))


def listed(name: str) -> Message:
    text = f"Our hotlist of available consultants, C2C. {name} | Java | Dallas | $55/hr"
    return mail("Bench Sales <sales@benchvendor.example>", "Hotlist - available consultants", text)


@pytest.mark.usefixtures("named")
@pytest.mark.parametrize("who", ["Ravi Kumar", "KUMAR, ravi"])
async def test_co_mail_16_own_name_on_a_hotlist_keeps_it_with_a_warning(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str, who: str
) -> None:
    gmail.add(at(listed(who), 3))

    await run_sync(app_pool, gmail, connected)

    [row] = stored(admin_db)
    assert row["category"] == "unknown"
    assert row["kind"] is None
    assert "Your name is on this vendor's hotlist" in row["reason"]
    with psycopg.connect(admin_db) as conn:
        assert conn.execute("SELECT count(*) FROM jobs WHERE source = 'mail'").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM mail_suggestions").fetchone() == (0,)


@pytest.mark.usefixtures("named")
@pytest.mark.parametrize(
    "cells", ["Ravi&nbsp;Kumar", "<td>Ravi</td><td>Kumar</td>", "Kumar,&nbsp;Ravi"]
)
async def test_co_mail_16_own_name_in_an_html_only_hotlist_is_kept(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str, cells: str
) -> None:
    page = f"<table><tr><td>Hotlist of available consultants</td><td>{cells}</td></tr></table>"
    gmail.add(at(replace(listed("x"), text="", html=page), 3))

    await run_sync(app_pool, gmail, connected)

    [row] = stored(admin_db)
    assert "Your name is on this vendor's hotlist" in row["reason"]


@pytest.mark.usefixtures("named")
@pytest.mark.parametrize("who", ["Ravi Kumarasamy", "Aravi Kumar", "Arjun Rao"])
async def test_co_mail_16_another_name_on_a_hotlist_is_still_not_kept(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str, who: str
) -> None:
    gmail.add(at(listed(who), 3))

    await run_sync(app_pool, gmail, connected)

    assert stored(admin_db) == []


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


async def test_co_brd_04_monster_alert_gives_alert_only_jobs_with_stated_pay(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    digest = Message("Monster <jobalerts@monster.com>", "3 new jobs", T, html=monster(rows(3)))
    gmail.add(at(digest, 60))
    gmail.add(at(digest, 5))  # the same jobs again the next day

    await run_sync(app_pool, gmail, connected)

    with signed_in_client("ravi@example.com") as client:
        cards = {card["title"]: card for card in mail_cards(client)}
    assert sorted(cards) == sorted(title for title, _, _ in rows(3))
    for card in cards.values():
        assert card["from_mail"]["alert_only"] is True
    assert cards["Backend Engineer (Python)"]["pay"]["min"]["amount"] == "60"
    assert cards["Senior Software Engineer, Platform"]["pay"] is None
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
        assert meera.get("/api/v1/mail/status").json()["counts"] == {
            "messages": 0,
            "jobs": 0,
            "by_category": [],
        }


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
        assert client.get("/api/v1/mail/status").json()["counts"] == {
            "messages": 2,
            "jobs": 2,
            "by_category": [{"category": "recruiter_outreach", "messages": 2}],
        }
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


def stored_days_ago(admin_db: str, provider_id: str, days: int) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE mail_messages SET created_at = now() - make_interval(days => %s)"
            " WHERE provider_id = %s",
            (days, provider_id),
        )


async def test_co_mail_12_kept_mail_is_never_deleted_by_default_even_when_not_syncing(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    now = datetime.now(UTC)
    eight_months = gmail.add(SAME_REQUIREMENT[0], received=now - timedelta(days=240))
    say_2000 = replace(SAME_REQUIREMENT[1], date=datetime(2000, 1, 1, tzinfo=UTC))
    recent = gmail.add(say_2000, received=now - timedelta(minutes=5))
    say_2099 = replace(SAME_REQUIREMENT[2], date=datetime(2099, 1, 1, tzinfo=UTC))
    long_ago = gmail.add(say_2099, received=now - timedelta(days=100))
    await run_sync(app_pool, gmail, connected)
    stored_days_ago(admin_db, long_ago, 400)
    google = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda _: httpx2.Response(200)))
    with signed_in_client("ravi@example.com", google_http=google) as client:
        assert client.get("/api/v1/mail/status").json()["keep_mail"] == "until_deleted"
        assert await sync.forget_old(queue_pool) == 0
        assert client.delete("/api/v1/mail").status_code == 204  # disconnected, data kept
        assert await sync.forget_old(queue_pool) == 0
        [card] = mail_cards(client)

    assert {r["provider_id"] for r in stored(admin_db)} == {eight_months, recent, long_ago}
    first = datetime.fromisoformat(card["from_mail"]["first_arrived_at"])
    assert abs(first - (now - timedelta(days=240))) < timedelta(minutes=1)  # never 2000 or 2099


async def test_co_mail_12_a_chosen_keep_time_counts_from_when_the_mail_was_stored(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    now = datetime.now(UTC)
    read_today = gmail.add(SAME_REQUIREMENT[0], received=now - timedelta(days=240))
    stored_long_ago = gmail.add(SAME_REQUIREMENT[1], received=now - timedelta(days=95))
    await run_sync(app_pool, gmail, connected)
    stored_days_ago(admin_db, stored_long_ago, 91)
    with signed_in_client("ravi@example.com") as client:
        changed = client.patch("/api/v1/mail", json={"keep_mail": "90_days"})
        assert changed.status_code == 200, changed.text
        assert (changed.json()["keep_mail"], changed.json()["paused"]) == ("90_days", False)

        assert await sync.forget_old(queue_pool) == 1

        assert [r["provider_id"] for r in stored(admin_db)] == [read_today]
        [card] = mail_cards(client)
        assert card["from_mail"]["vendors"] == 2  # the job and who sent it stay
        year = client.patch("/api/v1/mail", json={"keep_mail": "1_year"}).json()
        assert (year["keep_mail"], year["paused"]) == ("1_year", False)
        bad = client.patch("/api/v1/mail", json={"keep_mail": "forever"})
        assert bad.status_code == 422
    ravi = Principal(connected.user_id, connected.workspace_id, b"")
    await service.save(app_pool, KEK, ravi, "ravi@example.com", [READONLY], REFRESH)
    assert account(admin_db)["keep_days"] == 365  # connecting again keeps the choice


async def test_co_mail_disconnect_during_a_sync_stores_nothing(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 7))
    gmail.add(at(SAME_REQUIREMENT[1], 5))

    def disconnect_with_delete_data(_: str) -> None:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM mail_accounts")

    gmail.on_full = disconnect_with_delete_data

    await run_sync(app_pool, gmail, connected)

    assert stored(admin_db) == []
    with psycopg.connect(admin_db) as conn:
        assert conn.execute("SELECT count(*) FROM jobs WHERE source = 'mail'").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM mail_accounts").fetchone() == (0,)


async def test_co_mail_a_message_that_always_fails_is_skipped_and_recorded(
    app_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broken = gmail.add(at(SAME_REQUIREMENT[0], 9))
    unreadable = gmail.add(at(replace(SAME_REQUIREMENT[1], subject="Java Developer KABOOM"), 8))
    good = gmail.add(at(SAME_REQUIREMENT[2], 7))
    gmail.broken.add(broken)
    parse = jobs_from_mail

    def explode(msg: Message) -> list[Any]:
        if "KABOOM" in msg.subject:
            raise ValueError("parser bug")
        return parse(msg)

    monkeypatch.setattr(sync, "jobs_from_mail", explode)

    await run_sync(app_pool, gmail, connected)

    assert [r["provider_id"] for r in stored(admin_db)] == [good]
    row = account(admin_db)
    assert row["history_id"] == "1000"
    assert row["last_run"]["result"] == "skipped"
    assert row["last_run"]["skipped"] == 2
    assert sorted(row["last_run"]["skipped_ids"]) == sorted([broken, unreadable])
    assert "KABOOM" not in str(row["last_run"])
    with signed_in_client("ravi@example.com") as client:
        last_run = client.get("/api/v1/mail/status").json()["last_run"]
    assert (last_run["result"], last_run["skipped"]) == ("skipped", 2)
    assert "skipped_ids" not in last_run


def set_streak(admin_db: str, streak: int) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE mail_accounts SET skip_streak = %s", (streak,))


async def sync_one_broken(app_pool: AsyncConnectionPool, gmail: FakeGmail, who: Person) -> None:
    """One run that reads one new mail and cannot read it."""
    broken = gmail.add(at(replace(SAME_REQUIREMENT[0], subject="Java Developer SECRETSUBJECT"), 5))
    gmail.broken.add(broken)
    gmail.added = [broken]
    await run_sync(app_pool, gmail, who)


async def test_co_mail_skip_streak_grows_resets_and_holds_on_busy(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    assert account(admin_db)["skip_streak"] == 0
    await sync_one_broken(app_pool, gmail, connected)
    await sync_one_broken(app_pool, gmail, connected)
    assert account(admin_db)["skip_streak"] == 2

    busy = gmail.add(at(SAME_REQUIREMENT[1], 4))
    gmail.busy[busy] = 99
    gmail.added = [busy]
    with pytest.raises(sync.GmailBusyError):
        await run_sync(app_pool, gmail, connected)
    assert account(admin_db)["skip_streak"] == 2

    gmail.busy.clear()
    await run_sync(app_pool, gmail, connected)
    assert account(admin_db)["last_run"]["result"] == "ok"
    assert account(admin_db)["skip_streak"] == 0


async def test_co_mail_skips_repeat_logs_one_error_at_3_and_every_10_runs_after(
    app_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    fired: list[int] = []
    for streak in range(2, 14):
        set_streak(admin_db, streak - 1)
        caplog.clear()
        await sync_one_broken(app_pool, gmail, connected)
        assert account(admin_db)["skip_streak"] == streak
        alerts = [r for r in caplog.records if r.getMessage() == "mail.skips_repeat"]
        fired += [streak] * len(alerts)
        for alert in alerts:
            assert alert.levelno == logging.ERROR
            fields = vars(alert)
            assert (fields["user_id"], fields["streak"]) == (str(connected.user_id), streak)
            assert fields["errors"] == ["GmailError"]
            for value in fields.values():
                assert "SECRETSUBJECT" not in str(value)
                assert not any(mail_id in str(value) for mail_id in gmail.raw)
    assert fired == [3, 13]


async def test_co_mail_status_says_reading_is_broken_after_3_runs_with_skips(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com") as client:
        status = client.get("/api/v1/mail/status").json()
        assert (status["skip_streak"], status["reading_broken"]) == (0, False)
        set_streak(admin_db, 2)
        status = client.get("/api/v1/mail/status").json()
        assert (status["skip_streak"], status["reading_broken"]) == (2, False)
        set_streak(admin_db, 3)
        status = client.get("/api/v1/mail/status").json()
        assert (status["skip_streak"], status["reading_broken"]) == (3, True)
    clean(admin_db)
    with signed_in_client("ravi@example.com") as client:
        status = client.get("/api/v1/mail/status").json()
    assert (status["connected"], status["skip_streak"], status["reading_broken"]) == (
        False,
        0,
        False,
    )


async def test_co_mail_pause_stops_reading_until_resumed(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 7))
    with signed_in_client("ravi@example.com") as client:
        paused = client.patch("/api/v1/mail", json={"paused": True})
        assert paused.status_code == 200
        assert paused.json()["paused"] is True
        assert await sync.enqueue_due_syncs(queue_pool, every_minutes=15) == 0
        await run_sync(app_pool, gmail, connected)
        assert gmail.calls == []
        now = client.post("/api/v1/mail/sync")
        assert (now.status_code, now.json()["error"]["code"]) == (409, "mail_paused")
        assert client.patch("/api/v1/mail", json={"paused": False}).json()["paused"] is False
        del client.headers["X-CSRF-Token"]
        assert client.patch("/api/v1/mail", json={"paused": True}).status_code == 403
    assert await sync.enqueue_due_syncs(queue_pool, every_minutes=15) == 1
    await run_sync(app_pool, gmail, connected)
    assert len(stored(admin_db)) == 1
    assert account(admin_db)["last_run"]["result"] == "ok"


def test_co_mail_pause_needs_a_mailbox(world: World, gmail: FakeGmail) -> None:
    with signed_in_client("ravi@example.com") as client:
        answer = client.patch("/api/v1/mail", json={"paused": True})
    assert (answer.status_code, answer.json()["error"]["code"]) == (409, "mail_not_connected")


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
        await sync.enqueue_due_syncs(queue_pool, every_minutes=15)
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
    world: World, gmail: FakeGmail, admin_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A day-long window, so a slow machine never puts the two calls in two different minutes.
    monkeypatch.setattr(limits, "MINUTE", 86_400)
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
            " sync_requested_at = now(), needs_reconnect = false, paused = false,"
            " pending_ids = '{}', pending_history_id = NULL, last_run = '{}', skip_streak = 0,"
            " quick_checked_at = now(), quick_check_after = NULL"
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(
            app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id
        ) as conn:
            await conn.execute(
                sql.SQL("UPDATE mail_accounts SET {} = %s").format(sql.Identifier(column)),
                (value,),
            )


async def test_nfr_09_only_the_scheduler_role_lists_due_mailboxes_and_forgets_old_mail(
    app_pool: AsyncConnectionPool, connected: Person
) -> None:
    for call in (
        "SELECT * FROM mail_syncs_due(15)",
        "SELECT * FROM mail_checks_due(120)",
        "SELECT mail_forget_old()",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            async with app_pool.connection() as conn:
                await conn.execute(call)


LEASE = timedelta(seconds=30)


def set_account(admin_db: str, assignments: str) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(sql.SQL("UPDATE mail_accounts SET {}").format(sql.SQL(assignments)))


def waiting(admin_db: str, kind: str) -> int:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT count(*) FROM tasks WHERE kind = %s", (kind,)).fetchone()
    return row[0] if row else 0


async def tick(
    app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, gmail: FakeGmail
) -> int:
    """One scheduler round of quick checks, then the worker runs whatever is due; returns how
    many checks were queued."""

    async def no_wait(_: float) -> None:
        return None

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(gmail.handle))
    handlers = {
        sync.CHECK_KIND: sync.make_check_mail(app_pool, queue_pool, KEK, SETTINGS, http),
        sync.TASK_KIND: sync.make_sync_mail(app_pool, KEK, SETTINGS, http, sleep=no_wait),
    }
    queued = await sync.enqueue_due_checks(queue_pool, every_seconds=120)
    while await run_once(queue_pool, handlers, "w1", LEASE):
        pass
    return queued


async def test_e7_quick_check_without_new_mail_moves_only_the_checked_time(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 30))
    await run_sync(app_pool, gmail, connected)
    before = account(admin_db)
    gmail.calls.clear()

    assert await tick(app_pool, queue_pool, gmail) == 1

    assert [call for call, _ in gmail.calls] == ["token", "/history"]
    [(_, params)] = [c for c in gmail.calls if c[0] == "/history"]
    assert params["startHistoryId"] == "1000"
    after = account(admin_db)
    assert after["quick_checked_at"] is not None
    assert after | {"quick_checked_at": None} == before
    assert waiting(admin_db, sync.TASK_KIND) == waiting(admin_db, sync.CHECK_KIND) == 0
    assert await tick(app_pool, queue_pool, gmail) == 0  # not due again for 2 minutes


async def test_e7_new_mail_runs_the_full_sync_in_the_same_tick(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    gmail.add(at(SAME_REQUIREMENT[0], 30))
    await run_sync(app_pool, gmail, connected)
    new = gmail.add(
        at(requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"), 1)
    )
    gmail.added, gmail.history_id = [new], "1100"
    gmail.calls.clear()

    assert await tick(app_pool, queue_pool, gmail) == 1

    assert gmail.fulls() == [new]
    assert new in {r["provider_id"] for r in stored(admin_db)}
    row = account(admin_db)
    assert row["history_id"] == "1100"
    assert row["quick_checked_at"] is not None
    assert waiting(admin_db, sync.TASK_KIND) == 0


async def test_e7_history_too_old_also_runs_the_full_sync(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    await run_sync(app_pool, gmail, connected)
    new = gmail.add(at(SAME_REQUIREMENT[0], 1))
    gmail.added, gmail.history_id = None, "5000"

    await tick(app_pool, queue_pool, gmail)

    assert [r["provider_id"] for r in stored(admin_db)] == [new]
    assert account(admin_db)["history_id"] == "5000"


async def test_e7_paused_and_reconnect_mailboxes_are_not_checked(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    await run_sync(app_pool, gmail, connected)
    gmail.calls.clear()
    set_account(admin_db, "paused = true")
    assert await tick(app_pool, queue_pool, gmail) == 0
    set_account(admin_db, "paused = false, needs_reconnect = true")
    assert await tick(app_pool, queue_pool, gmail) == 0
    assert gmail.calls == []

    set_account(admin_db, "needs_reconnect = false")
    gmail.token_error = "invalid_grant"  # noqa: S105 (an OAuth error code, not a secret)
    assert await tick(app_pool, queue_pool, gmail) == 1
    row = account(admin_db)
    assert (row["needs_reconnect"], row["quick_checked_at"]) == (True, None)
    assert [call for call, _ in gmail.calls] == ["token"]
    assert await tick(app_pool, queue_pool, gmail) == 0


async def test_e7_gmail_busy_rests_quick_checks_for_that_mailbox(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    await run_sync(app_pool, gmail, connected)
    gmail.calls.clear()
    gmail.history_busy = 99

    assert await tick(app_pool, queue_pool, gmail) == 1

    assert [call for call, _ in gmail.calls] == ["token", "/history"]  # no retry inside a check
    row = account(admin_db)
    assert row["quick_checked_at"] is None
    assert row["quick_check_after"] > datetime.now(UTC) + timedelta(minutes=9)
    assert waiting(admin_db, sync.CHECK_KIND) == 0  # done, not left to retry in 30 s
    assert await tick(app_pool, queue_pool, gmail) == 0
    set_account(admin_db, "quick_check_after = now() - interval '1 second'")
    gmail.history_busy = 0
    assert await tick(app_pool, queue_pool, gmail) == 1
    assert account(admin_db)["quick_checked_at"] is not None


async def test_e7_two_ticks_at_once_never_check_one_mailbox_twice(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    await run_sync(app_pool, gmail, connected)
    counts: list[int] = []

    async def schedule() -> None:
        counts.append(await sync.enqueue_due_checks(queue_pool, every_seconds=120))

    async with anyio.create_task_group() as group:
        group.start_soon(schedule)
        group.start_soon(schedule)

    assert sorted(counts) == [0, 1]
    async with queue_pool.connection() as conn:
        task = await queue.claim(conn, [sync.CHECK_KIND], "w1", LEASE)
    assert task is not None
    assert await sync.enqueue_due_checks(queue_pool, every_seconds=120) == 0  # one is running
    assert waiting(admin_db, sync.CHECK_KIND) == 1


async def test_e7_quick_check_finds_new_mail_during_a_backfill(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    now = datetime.now(UTC)
    old = []
    for month in range(11, 4, -1):
        msg = requirement("Sam Lee <sam@quickhire.example>", "pipe", rate=f"${50 + month}/hr C2C")
        old.append(gmail.add(msg, received=now - timedelta(days=30 * month)))
    await run_sync(app_pool, gmail, connected, cap=3)
    assert account(admin_db)["backfill_ids"] == old[3:]
    invite = Message(
        "Lee Park <lee@juniper.example>",
        "Interview invitation: Data Engineer",
        now,
        "We would like to invite you to an interview next week.",
    )
    new = gmail.add(invite)
    gmail.added, gmail.history_id = [new], "1100"
    gmail.calls.clear()

    assert await tick(app_pool, queue_pool, gmail) == 1

    assert gmail.metas()[0] == new  # the new mail is read before more of the older mail
    assert new in {r["provider_id"] for r in stored(admin_db)}
    assert account(admin_db)["history_id"] == "1100"


async def test_e7_the_15_minute_full_sync_still_runs(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    await run_sync(app_pool, gmail, connected)
    assert await tick(app_pool, queue_pool, gmail) == 1
    assert await sync.enqueue_due_syncs(queue_pool, every_minutes=15) == 0
    set_account(admin_db, "last_sync_at = now() - interval '16 minutes'")

    assert await sync.enqueue_due_syncs(queue_pool, every_minutes=15) == 1
    assert await sync.enqueue_due_checks(queue_pool, every_seconds=120) == 0


async def test_e7_status_says_when_mail_was_last_checked(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    with signed_in_client("ravi@example.com") as client:
        assert client.get("/api/v1/mail/status").json()["last_checked_at"] is None
        await run_sync(app_pool, gmail, connected)
        synced = client.get("/api/v1/mail/status").json()
        assert synced["last_checked_at"] == synced["last_sync_at"]
        await tick(app_pool, queue_pool, gmail)
        checked = client.get("/api/v1/mail/status").json()
    assert checked["last_sync_at"] == synced["last_sync_at"]
    assert datetime.fromisoformat(checked["last_checked_at"]) > datetime.fromisoformat(
        synced["last_sync_at"]
    )


def test_e7_quick_check_seconds_below_a_minute_is_refused_at_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CAREEROS_MAIL_QUICK_CHECK_SECONDS", "59")
    with pytest.raises(pydantic.ValidationError):
        Settings(env="dev", data_key=DATA_KEY)
    monkeypatch.setenv("CAREEROS_MAIL_QUICK_CHECK_SECONDS", "60")
    assert Settings(env="dev", data_key=DATA_KEY).mail_quick_check_seconds == 60
    assert SETTINGS.mail_quick_check_seconds == 120


# Same opening: the other copies of one opening, side by side with the rate each one states.


async def board_posting(ingest_pool: AsyncConnectionPool, company: str, text: str) -> str:
    """One fictional public posting on the company's own board; returns its id."""
    # same shape as tests/mail/test_mail_inbox.py:posting
    key = f"zq{uuid7().hex[-10:]}"
    # Now, not the module's T: a slow run can pass T by more than the mails' "10 minutes ago".
    now = datetime.now(UTC)
    job = RawJob(key, "Java Developer", f"https://jobs.example.com/{key}", text, posted_at=now)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await jobs_repo.ensure_company(conn, company)
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host)"
            " VALUES (%s, 'lever', %s, 'x') RETURNING id",
            (company_id, f"https://jobs.lever.co/{key}"),
        )
        board = await cur.fetchone()
        assert board is not None
        await jobs_repo.upsert_postings(conn, (board[0], company_id, f"lever-{key}"), [job], now)
        cur = await conn.execute("SELECT id FROM jobs WHERE source_job_id = %s", (key,))
        row = await cur.fetchone()
    assert row is not None
    return str(row[0])


def vendor_mail(
    sender: str, client: str, rate: str, minutes_ago: int, rest: str = "| Req ID: JR-4521"
) -> Message:
    text = (
        f"Role: Java Developer | End Client: {client} | Location: Charlotte, NC | Rate: {rate}"
        f" | Duration: 12 months {rest}"
    )
    return at(mail(sender, "Java Developer | Charlotte, NC", text), minutes_ago)


def stored_copy(admin_db: str, who: Person, keys: list[str], minutes_ago: int) -> UUID:
    """A mail job of `who`'s workspace with these opening keys, as the mail sync stores one."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json,"
            " content_hash, first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
            " VALUES ('mail', %s, '', 'Java Developer', '', %s, '\\x00', now(), now(), %s, %s)"
            " RETURNING id",
            (
                uuid7().hex,
                Jsonb({"kind": "vendor_requirement", "opening_keys": keys}),
                who.workspace_id,
                who.user_id,
            ),
        ).fetchone()
        assert row is not None
        conn.execute(
            "INSERT INTO mail_job_sources (job_id, provider_id, workspace_id, user_id, kind,"
            " sender_name, sender_email, arrived_at) VALUES (%s, %s, %s, %s,"
            " 'vendor_requirement', %s, 'sam@quickhire.example',"
            " now() - make_interval(mins => %s))",
            (
                row[0],
                uuid7().hex,
                who.workspace_id,
                who.user_id,
                f"Vendor {minutes_ago}",
                minutes_ago,
            ),
        )
    job_id: UUID = row[0]
    return job_id


async def two_vendors_and_a_board(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, who: Person, gmail: FakeGmail
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Two vendors send one opening at $65 and $58 an hour C2C; the end client's own board posts
    it with the same Req ID and no pay. Returns the two vendor cards and the posting's id."""
    client = f"Example Bank {uuid7().hex[-8:]}"
    public_id = await board_posting(
        ingest_pool, client, "Java Developer, Charlotte. Req ID JR-4521"
    )
    gmail.add(vendor_mail("Arjun Rao <arjun@talentbridge.example>", client, "$65/hr C2C", 30))
    gmail.add(vendor_mail("Lina Park <lina@northstar-it.example>", client, "$58/hr on C2C", 10))
    await run_sync(app_pool, gmail, who)
    with signed_in_client("ravi@example.com") as ravi:
        cards = {card["pay"]["min"]["amount"]: card for card in mail_cards(ravi)}
    return cards["65"], cards["58"], public_id


async def test_b9_same_opening_lists_the_other_copies_with_their_stated_rates(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
) -> None:
    arjun, lina, public_id = await two_vendors_and_a_board(app_pool, ingest_pool, connected, gmail)

    with signed_in_client("ravi@example.com") as ravi:
        copies = ravi.get(f"/api/v1/jobs/{arjun['id']}").json()["same_opening"]
        from_board = ravi.get(f"/api/v1/jobs/{public_id}").json()["same_opening"]

    # Newest first: the board posting (now), Lina's mail (10 minutes ago).
    assert [c["job_id"] for c in copies] == [public_id, lina["id"]]
    board, vendor = copies
    assert board["source_kind"] == "company_site"
    assert [c["match"] for c in copies] == ["req", "req"]
    assert board["poster"].startswith("Example Bank")
    assert board["pay"] is None
    assert board["tax_terms"] == []
    assert vendor["source_kind"] == "vendor_mail"
    assert vendor["poster"] == "Lina Park"
    assert vendor["pay"]["min"] == {"amount": "58", "currency": "USD", "period": "hour"}
    assert vendor["pay"]["quote"]
    assert vendor["tax_terms"] == ["c2c"]
    arrived = datetime.fromisoformat(vendor["first_seen_at"])
    assert abs(arrived - (datetime.now(UTC) - timedelta(minutes=10))) < timedelta(minutes=1)
    # The board posting lists both vendors, Lina first.
    assert [(c["poster"], c["job_id"]) for c in from_board] == [
        ("Lina Park", lina["id"]),
        ("Arjun Rao", arjun["id"]),
    ]


async def test_h7_same_opening_never_lists_another_workspaces_copies(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
    world: World,
) -> None:
    arjun, lina, public_id = await two_vendors_and_a_board(app_pool, ingest_pool, connected, gmail)
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT raw_json->'opening_keys' FROM jobs WHERE id = %s", (arjun["id"],)
        ).fetchone()
    assert row is not None
    assert row[0]
    meeras = stored_copy(admin_db, world.meera, row[0], 1)

    with signed_in_client("ravi@example.com") as ravi:
        mine = ravi.get(f"/api/v1/jobs/{arjun['id']}").json()["same_opening"]
        assert ravi.get(f"/api/v1/jobs/{meeras}").status_code == 404
    with signed_in_client("meera@example.com") as meera:
        hers = meera.get(f"/api/v1/jobs/{meeras}").json()["same_opening"]
        on_board = meera.get(f"/api/v1/jobs/{public_id}").json()["same_opening"]
        assert meera.get(f"/api/v1/jobs/{arjun['id']}").status_code == 404
    assert str(meeras) not in {c["job_id"] for c in mine}
    assert {c["job_id"] for c in hers} == {public_id}
    assert [c["job_id"] for c in on_board] == [str(meeras)]
    assert lina["id"] in {c["job_id"] for c in mine}


async def test_b9_same_opening_shows_at_most_20_copies_newest_first(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    keys = [f"mail zq{uuid7().hex}"]
    ids = [stored_copy(admin_db, connected, keys, minutes) for minutes in range(23)]

    with signed_in_client("ravi@example.com") as ravi:
        copies = ravi.get(f"/api/v1/jobs/{ids[5]}").json()["same_opening"]

    expected = [str(i) for i in ids if i != ids[5]][:20]
    assert [c["job_id"] for c in copies] == expected


async def test_b9_title_client_and_length_alone_is_only_a_likely_copy(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    client = f"Example Bank {uuid7().hex[-8:]}"
    gmail.add(vendor_mail("Arjun Rao <arjun@talentbridge.example>", client, "$65/hr C2C", 30, ""))
    gmail.add(vendor_mail("Lina Park <lina@northstar-it.example>", client, "$58/hr C2C", 10, ""))
    await run_sync(app_pool, gmail, connected)

    with signed_in_client("ravi@example.com") as ravi:
        cards = {card["pay"]["min"]["amount"]: card for card in mail_cards(ravi)}
        [copy] = ravi.get(f"/api/v1/jobs/{cards['65']['id']}").json()["same_opening"]
    assert (copy["job_id"], copy["poster"], copy["match"]) == (
        cards["58"]["id"],
        "Lina Park",
        "likely",
    )


async def test_b9_one_title_at_one_client_without_a_duration_is_not_a_copy(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    client = f"Example Bank {uuid7().hex[-8:]}"
    for sender, rate, minutes in (("a@v1.example", "$60/hr C2C", 30), ("b@v2.example", "$55", 9)):
        text = f"Role: Data Engineer | End Client: {client} | Rate: {rate}"
        gmail.add(at(mail(sender, "Data Engineer", text), minutes))
    await run_sync(app_pool, gmail, connected)

    with signed_in_client("ravi@example.com") as ravi:
        cards = mail_cards(ravi)
        assert len(cards) == 2
        for card in cards:
            assert ravi.get(f"/api/v1/jobs/{card['id']}").json()["same_opening"] == []


def press(path: str, email: str = "ravi@example.com") -> int:
    with signed_in_client(email, limit_mail_sync_per_user=5) as client:
        return client.post(path).status_code


async def test_co_mail_backfill_reads_the_window_again_and_twice_adds_nothing(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    kept = gmail.add(at(SAME_REQUIREMENT[0], 30))
    await run_sync(app_pool, gmail, connected)
    # Mail an older version never read: old, and sent.
    old = datetime.now(UTC) - timedelta(days=500)
    older = gmail.add(
        requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"), received=old
    )
    sent = gmail.add(at(SAME_REQUIREMENT[0], 5), ("SENT",), received=old)
    gmail.calls.clear()

    assert press("/api/v1/mail/backfill") == 202
    await run_sync(app_pool, gmail, connected)

    assert [p["q"] for p in gmail.lists()] == ["newer_than:24m -in:drafts"]
    assert kept not in gmail.fulls()  # already stored: not fetched again
    assert {r["provider_id"] for r in stored(admin_db)} >= {kept, older}
    assert sent in gmail.metas()
    count = len(stored(admin_db))
    assert account(admin_db)["history_id"] == "1000"

    assert press("/api/v1/mail/backfill") == 202  # twice is safe
    await run_sync(app_pool, gmail, connected)
    assert len(stored(admin_db)) == count


def test_co_mail_backfill_needs_a_mailbox_csrf_and_is_limited(
    world: World, gmail: FakeGmail, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "MINUTE", 86_400)
    email = f"backfill-{secrets.token_hex(4)}@example.com"
    with signed_in_client(email, limit_mail_sync_per_user=1) as client:
        first = client.post("/api/v1/mail/backfill")
        assert (first.status_code, first.json()["error"]["code"]) == (409, "mail_not_connected")
        assert client.post("/api/v1/mail/backfill").status_code == 429
        del client.headers["X-CSRF-Token"]
        assert client.post("/api/v1/mail/backfill").json()["error"]["code"] == "csrf_failed"


async def test_co_mail_backfill_of_one_person_leaves_another_alone(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    await run_sync(app_pool, gmail, connected)
    assert press("/api/v1/mail/backfill", "meera@example.com") == 409  # Meera has no mailbox
    assert account(admin_db)["history_id"] == "1000"
    assert account(admin_db)["sync_requested_at"] is None


async def test_co_mail_status_says_the_window_and_how_often_it_checks(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    with signed_in_client("ravi@example.com") as client:
        status = client.get("/api/v1/mail/status").json()
    assert (status["window_months"], status["check_every_minutes"]) == (24, 15)


async def test_co_mail_new_mail_appears_after_a_pause_and_after_a_reconnect(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str, world: World
) -> None:
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as client:
        assert client.patch("/api/v1/mail", json={"paused": True}).status_code == 200
        first = gmail.add(at(SAME_REQUIREMENT[0], 3))
        gmail.added, gmail.history_id = [first], "1100"
        await run_sync(app_pool, gmail, connected)
        assert stored(admin_db) == []  # paused: nothing is read, and nothing is lost
        assert client.patch("/api/v1/mail", json={"paused": False}).status_code == 200
    await run_sync(app_pool, gmail, connected)
    assert [r["provider_id"] for r in stored(admin_db)] == [first]

    gmail.token_error = "invalid_grant"  # noqa: S105 (an OAuth error code, not a secret)
    await run_sync(app_pool, gmail, connected)
    assert account(admin_db)["needs_reconnect"] is True
    gmail.token_error = None
    second = gmail.add(requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"))
    await service.save(
        app_pool, KEK, ravi_principal(world), "ravi@example.com", [READONLY], REFRESH
    )
    await run_sync(app_pool, gmail, connected)  # connected again: lists the window, finds it
    assert second in {r["provider_id"] for r in stored(admin_db)}


async def test_co_mail_a_busy_scheduler_never_loses_new_mail_left_over_from_a_stopped_run(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    await run_sync(app_pool, gmail, connected)
    new = gmail.add(at(SAME_REQUIREMENT[0], 2))
    gmail.added, gmail.history_id = [new], "1100"
    gmail.busy[new] = 99  # Gmail keeps saying "too many requests"
    with pytest.raises(sync.GmailBusyError):
        await run_sync(app_pool, gmail, connected)
    row = account(admin_db)
    assert (row["pending_ids"], row["history_id"]) == ([new], "1000")  # kept for the next run
    gmail.busy.clear()
    await run_sync(app_pool, gmail, connected)
    assert [r["provider_id"] for r in stored(admin_db)] == [new]
    assert account(admin_db)["history_id"] == "1100"


async def test_co_mail_a_press_during_a_running_sync_is_not_overwritten_by_that_run(
    app_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await run_sync(app_pool, gmail, connected)
    older = gmail.add(
        requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"),
        received=datetime.now(UTC) - timedelta(days=500),
    )
    original = sync._read

    async def read_then_press(*args: Any, **kwargs: Any) -> Any:
        run = await original(*args, **kwargs)
        assert press("/api/v1/mail/backfill") == 202  # pressed while this run is reading
        return run

    monkeypatch.setattr(sync, "_read", read_then_press)
    await run_sync(app_pool, gmail, connected)
    monkeypatch.undo()
    assert account(admin_db)["history_id"] is None  # the run did not put its position back

    gmail.calls.clear()
    await run_sync(app_pool, gmail, connected)

    assert [p["q"] for p in gmail.lists()] == ["newer_than:24m -in:drafts"]
    assert older in {r["provider_id"] for r in stored(admin_db)}


async def test_co_mail_after_a_press_mail_that_was_waiting_is_read_first(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    await run_sync(app_pool, gmail, connected)
    old = gmail.add(
        requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"),
        received=datetime.now(UTC) - timedelta(days=500),
    )
    new = gmail.add(at(SAME_REQUIREMENT[0], 2))
    gmail.added, gmail.history_id = [new], "1100"
    gmail.busy[new] = 99
    with pytest.raises(sync.GmailBusyError):
        await run_sync(app_pool, gmail, connected)
    gmail.busy.clear()
    assert press("/api/v1/mail/backfill") == 202
    before = len(gmail.metas())

    await run_sync(app_pool, gmail, connected, cap=1)

    assert gmail.metas()[before:] == [new]  # not behind the 500-day-old mail
    gmail.added = []
    await run_sync(app_pool, gmail, connected, cap=1)
    assert {r["provider_id"] for r in stored(admin_db)} >= {new, old}
    assert account(admin_db)["history_id"] == "1100"


async def test_co_mail_jobs_from_old_alert_mail_are_closed_and_their_pages_never_queued(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    old = datetime.now(UTC) - timedelta(days=400)
    gmail.add(at(SAME_REQUIREMENT[0], 5))
    gmail.add(
        requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"), received=old
    )
    gmail.add(
        Message("LinkedIn <jobalerts-noreply@linkedin.com>", "3 jobs", T, html=linkedin(rows(3))),
        received=old,
    )

    await run_sync(app_pool, gmail, connected)

    with psycopg.connect(admin_db) as conn:
        found = conn.execute(
            "SELECT status, page_state FROM jobs WHERE source = 'mail' ORDER BY status"
        ).fetchall()
        due = conn.execute(
            "SELECT count(*) FROM jobs WHERE source = 'mail'"
            " AND page_state IS NULL AND status = 'active' AND url LIKE '%linkedin%'"
        ).fetchone()
    assert [s for s, _ in found].count("active") == 2  # both vendor jobs (old ones just sort low)
    assert [p for s, p in found if s == "expired" and p] == ["gone"] * 3  # old alert jobs
    assert due == (0,)


async def test_co_mail_a_recent_alert_reopens_a_job_an_older_alert_closed_by_age(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    rows_ = rows(3)
    alert = Message("LinkedIn <jobalerts-noreply@linkedin.com>", "3 jobs", T, html=linkedin(rows_))
    gmail.add(alert, received=datetime.now(UTC) - timedelta(days=60))
    await run_sync(app_pool, gmail, connected)
    with psycopg.connect(admin_db) as conn:
        assert conn.execute(
            "SELECT count(*) FROM jobs WHERE source = 'mail' AND status = 'expired'"
        ).fetchone() == (3,)

    gmail.add(alert, received=datetime.now(UTC) - timedelta(days=10))  # the same links, later
    await press_backfill_and_run(app_pool, connected, gmail)

    with psycopg.connect(admin_db) as conn:
        assert (
            conn.execute(
                "SELECT status, page_state FROM jobs WHERE source = 'mail' ORDER BY id"
            ).fetchall()
            == [("active", None)] * 3
        )


async def press_backfill_and_run(
    app_pool: AsyncConnectionPool, who: Person, gmail: FakeGmail
) -> None:
    assert press("/api/v1/mail/backfill") == 202
    await run_sync(app_pool, gmail, who)


async def test_co_api_02_sync_and_backfill_answer_with_a_task_only_its_owner_can_read(
    connected: Person,
) -> None:
    with signed_in_client("ravi@example.com") as client:
        sync_id = client.post("/api/v1/mail/sync").json()["task_id"]
        back = client.post("/api/v1/mail/backfill")
        assert back.status_code == 202
        assert back.json()["task_id"] == sync_id  # the waiting sync is joined, not doubled
        got = client.get(f"/api/v1/tasks/queued/{sync_id}")
        assert (got.status_code, got.json()["kind"], got.json()["state"]) == (
            200,
            "mail.sync",
            "ready",
        )
    with signed_in_client("meera@example.com") as other:
        assert other.get(f"/api/v1/tasks/queued/{sync_id}").status_code == 404
        other.cookies.clear()
        assert other.get(f"/api/v1/tasks/queued/{sync_id}").status_code == 401
