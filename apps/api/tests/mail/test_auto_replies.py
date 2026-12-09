"""Automatic simple replies (founders only): reply types the person turned on, at most 30 a day,
held in an outbox with an Undo window, sent by the worker only after every rule passes again on
the mail as it is then. Never for mail about ID, tax or bank papers, never a first message to a
new address, never after the person edited a draft, never to anyone but the sender.

Google and Gmail are faked; every mail, company and person is made up. Nothing goes over the
network.
"""

import asyncio
import base64
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr, ValidationError

from careeros_api.mail import outbox, outbox_repo, service, sync
from careeros_api.mail.replies import SIMPLE_REPLIES, simple_kind, simple_reply
from careeros_api.mail.schemas import MailPauseIn
from careeros_api.mailjobs import Message
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.worker.queue import Task
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, Person, World
from tests.mail.test_gmail_connect import FakeGoogle, finish, mail_client
from tests.mail.test_gmail_drafts import COMPOSE, ID_MENTION, DraftsGmail, fake, to_gmail
from tests.mail.test_mail_inbox import CATEGORY_MAILS, apply_to, company, mail, posting
from tests.mail.test_mail_sync import GMAIL, KEK, READONLY, REFRESH, clean, ravi_principal
from tests.mail.test_reply_drafts import VENDOR
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

SEND = "https://www.googleapis.com/auth/gmail.send"
ARJUN = "arjun@talentbridge.example"
THREAD = "t-java-auto"
ORIGINAL_ID = "<CAF-auto-1@mail.talentbridge.example>"
SETTINGS = Settings(
    env="dev",
    data_key=DATA_KEY,
    google_client_id="careeros-test.apps.googleusercontent.com",
    google_client_secret=SecretStr("fake-client-secret"),
    auto_reply_allowed_emails="ravi@example.com",
)
RAVI_ONLY = "ravi@example.com"


class SendGmail(DraftsGmail):
    """The fake Gmail, plus the thread look-up and messages.send."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[dict[str, Any]] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.removeprefix(GMAIL)
        if request.method == "POST" and path == "/messages/send":
            self.writes.append("POST /messages/send")
            self.sent.append(json.loads(request.content))
            return httpx2.Response(200, json={"id": f"auto-{len(self.sent)}"})
        if request.method == "GET" and path.startswith("/threads/"):
            thread = path.rsplit("/", 1)[1]
            found = sorted(
                (m for m in self.raw.values() if m["threadId"] == thread),
                key=lambda m: int(m["internalDate"]),
            )
            keys = ("id", "threadId", "labelIds", "internalDate")
            return httpx2.Response(
                200, json={"id": thread, "messages": [{k: m[k] for k in keys} for m in found]}
            )
        return super().handle(request)

    def sent_mail(self) -> EmailMessage:
        [one] = self.sent
        found = message_from_bytes(base64.urlsafe_b64decode(one["raw"]), policy=policy.default)
        assert isinstance(found, EmailMessage)
        return found


@pytest.fixture
def gmail(admin_db: str, world: World) -> Iterator[SendGmail]:
    clean(admin_db)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM rate_counters")
        conn.execute("DELETE FROM tasks WHERE kind = %s", (outbox.TASK_KIND,))
    yield SendGmail()
    clean(admin_db)


async def turn_on(app_pool: AsyncConnectionPool, world: World, *types: str) -> None:
    await service.update(
        app_pool,
        SETTINGS,
        ravi_principal(world),
        MailPauseIn.model_validate({"auto_reply_types": list(types)}),
    )


@pytest.fixture
async def on(
    app_pool: AsyncConnectionPool, world: World, gmail: SendGmail, admin_db: str
) -> Person:
    """Ravi's Gmail with drafts and the send permission, "I will review" turned on, and Arjun an
    address Ravi wrote to two days ago."""
    who = ravi_principal(world)
    scopes = [READONLY, COMPOSE, SEND]
    assert await service.save_with_drafts(app_pool, KEK, who, "ravi@example.com", scopes, REFRESH)
    await turn_on(app_pool, world, "will_review")
    exchanged(admin_db, world.ravi, ARJUN)
    return world.ravi


def exchanged(admin_db: str, who: Person, address: str, days_ago: int = 2) -> None:
    """A mail the person sent to `address` before, as the sync keeps it."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO mail_messages (workspace_id, user_id, provider_id, thread_id,"
            " from_address, subject, received_at, category, direction)"
            " VALUES (%s, %s, %s, 't-earlier', %s, 'My profile', now() - make_interval(days => %s),"
            " 'unknown', 'sent')",
            (who.workspace_id, who.user_id, f"earlier-{address}", address, days_ago),
        )


async def run_sync(app_pool: AsyncConnectionPool, gmail: SendGmail, who: Person) -> None:
    http = fake(gmail)

    async def no_wait(_: float) -> None:
        return None

    handler = sync.make_sync_mail(app_pool, KEK, SETTINGS, http, sleep=no_wait)
    await handler(Task(0, sync.TASK_KIND, "test", who.workspace_id, who.user_id, {}, 1, 8, 0))


async def arrives(
    app_pool: AsyncConnectionPool,
    gmail: SendGmail,
    who: Person,
    m: Message = VENDOR,
    **add: Any,
) -> str:
    """The mail arrives in Gmail and a sync reads it; returns Gmail's id of it."""
    add.setdefault("thread", THREAD)
    add.setdefault("headers", {"Message-ID": ORIGINAL_ID})
    provider_id = gmail.add(m, **add)
    await run_sync(app_pool, gmail, who)
    return provider_id


def rows(admin_db: str) -> list[dict[str, Any]]:
    with psycopg.connect(admin_db) as conn, conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute("SELECT * FROM mail_outbox ORDER BY created_at")
        return cur.fetchall()


def due_now(admin_db: str) -> None:
    """The Undo window has passed."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE mail_outbox SET send_after = now() - interval '1 second'")


async def send_due(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    gmail: SendGmail,
    who: Person,
    settings: Settings = SETTINGS,
) -> None:
    handler = outbox.make_send_replies(app_pool, queue_pool, KEK, settings, fake(gmail))
    await handler(Task(0, outbox.TASK_KIND, "test", who.workspace_id, who.user_id, {}, 1, 8, 0))


def logged(admin_db: str, action: str) -> list[tuple[str, str]]:
    with psycopg.connect(admin_db) as conn:
        found = conn.execute(
            "SELECT result, object_id::text FROM legal.legal_log WHERE action = %s", (action,)
        ).fetchall()
    return [(r[0], r[1]) for r in found]


def refused_reasons(admin_db: str) -> list[str]:
    return [r["reason"] for r in rows(admin_db) if r["status"] == "refused"]


# The reply types


def test_e14_each_simple_reply_states_no_fact_about_the_person() -> None:
    for kind in SIMPLE_REPLIES:
        text = simple_reply(kind, "Java Developer", None, "Ravi Kumar")
        assert text is not None
        assert text.startswith("Hello,\n\nThank you for your email about the Java Developer role.")
        assert text.endswith("Best regards,\nRavi Kumar")
        for fact in ("$", "my rate", "work status", "visa", "green card", "start", "please fill"):
            assert fact not in text.lower(), (kind, fact)
    assert simple_reply("will_review", None, None, "") is None  # a gap is never sent


def test_e14_the_type_is_picked_from_the_ones_turned_on() -> None:
    no_details = "Role: Java Developer. Please share your resume."
    details = "Rate: $70/hr. Responsibilities: build APIs."
    assert simple_kind(set(), no_details) is None
    assert simple_kind({"will_review"}, no_details) == "will_review"
    assert simple_kind({"ask_details", "will_review"}, no_details) == "ask_details"
    assert simple_kind({"ask_details", "will_review"}, details) == "will_review"
    assert simple_kind({"ask_details"}, details) is None
    assert simple_kind({"not_interested"}, details) == "not_interested"


def test_e14_not_interested_is_never_on_with_another_type_and_the_hold_is_at_least_5_min() -> None:
    with pytest.raises(ValidationError):
        MailPauseIn.model_validate({"auto_reply_types": ["not_interested", "will_review"]})
    with pytest.raises(ValidationError):
        MailPauseIn.model_validate({"auto_reply_hold_minutes": 4})
    with pytest.raises(ValidationError):
        MailPauseIn.model_validate({"auto_reply_types": ["send_my_rate"]})


# Held, then sent once


async def test_e14_a_turned_on_type_is_held_then_sent_once_to_the_sender_only(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    headers = {"Message-ID": ORIGINAL_ID, "Cc": "boss@talentbridge.example"}
    await arrives(app_pool, gmail, on, headers=headers)
    [held] = rows(admin_db)
    assert (held["status"], held["reply_type"], held["thread_id"]) == (
        "held",
        "will_review",
        THREAD,
    )
    waited = held["send_after"] - held["created_at"]
    assert timedelta(minutes=9) < waited <= timedelta(minutes=10, seconds=5)
    assert b"review" not in bytes(held["body_enc"])  # sealed

    await send_due(app_pool, queue_pool, gmail, on)  # not due yet
    assert gmail.sent == []
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    await send_due(app_pool, queue_pool, gmail, on)

    assert len(gmail.sent) == 1
    assert gmail.sent[0]["threadId"] == THREAD
    sent = gmail.sent_mail()
    assert sent["To"] == ARJUN
    assert (sent["Cc"], sent["Bcc"]) == (None, None)
    assert "boss@" not in str(sent)
    assert (sent["In-Reply-To"], sent["Subject"]) == (
        ORIGINAL_ID,
        "Re: Java Developer | Remote | C2C",
    )
    assert "I will review it and get back to you soon." in sent.get_content()
    [done] = rows(admin_db)
    assert (done["status"], done["gmail_message_id"]) == ("sent", "auto-1")
    assert done["sent_at"] is not None
    assert ("ok", str(done["id"])) in logged(admin_db, "mail.auto_reply_sent")


async def test_e14_with_every_type_off_nothing_is_held_or_sent(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
    world: World,
) -> None:
    await turn_on(app_pool, world)
    await arrives(app_pool, gmail, on)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert rows(admin_db) == []
    assert gmail.sent == []


async def test_e14_undo_before_the_time_means_it_is_never_sent(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)
    [held] = rows(admin_db)
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        listed = ravi.get("/api/v1/mail/outbox").json()["items"]
        undone = ravi.post(f"/api/v1/mail/outbox/{held['id']}/undo")
    assert [i["status"] for i in listed] == ["held"]
    assert listed[0]["to_address"] == ARJUN
    assert "I will review it" in listed[0]["text"]
    assert undone.status_code == 200, undone.text
    assert undone.json()["status"] == "undone"
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    assert gmail.writes == []
    assert [r["status"] for r in rows(admin_db)] == ["undone"]
    assert ("ok", str(held["id"])) in logged(admin_db, "mail.auto_reply_undone")


async def test_e14_after_the_time_it_is_sent_once_and_undo_is_too_late(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    [row] = rows(admin_db)
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        late = ravi.post(f"/api/v1/mail/outbox/{row['id']}/undo")
    assert late.status_code == 409
    assert late.json()["error"]["code"] == "reply_not_held"
    assert len(gmail.sent) == 1
    assert rows(admin_db)[0]["status"] == "sent"


# The limits


def thirty_sent_today(admin_db: str, who: Person, count: int = outbox.DAILY_CAP) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        for n in range(count):
            mail_id = conn.execute(
                "INSERT INTO mail_messages (workspace_id, user_id, provider_id, thread_id,"
                " from_address, subject, received_at, category) VALUES"
                " (%s, %s, %s, %s, 'lina@example.com', 'Role', now(), 'recruiter_outreach')"
                " RETURNING id",
                (who.workspace_id, who.user_id, f"cap-{n}", f"t-cap-{n}"),
            ).fetchone()
            assert mail_id is not None
            conn.execute(
                "INSERT INTO mail_outbox (workspace_id, user_id, mail_id, thread_id, reply_type,"
                " body_enc, status, send_after, decided_at, sent_at, gmail_message_id) VALUES"
                " (%s, %s, %s, %s, 'will_review', '\\x00', 'sent', now(), now(), now(), %s)",
                (who.workspace_id, who.user_id, mail_id[0], f"t-cap-{n}", f"g-{n}"),
            )


async def test_e14_the_31st_reply_in_a_day_is_refused(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    thirty_sent_today(admin_db, on)
    await arrives(app_pool, gmail, on)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    assert refused_reasons(admin_db) == ["daily_limit"]
    refused = [r for r in rows(admin_db) if r["status"] == "refused"]
    assert ("denied", str(refused[0]["id"])) in logged(admin_db, "mail.auto_reply_refused")


async def test_e14_the_worker_counts_the_day_again_before_it_sends(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)
    thirty_sent_today(admin_db, on)  # sent by another route after this one was held
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    assert refused_reasons(admin_db) == ["daily_limit"]


async def test_e14_two_claims_for_one_person_take_one_lock_first_and_keep_the_cap(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    for thread in ("t-claim-a", "t-claim-b"):
        gmail.add(VENDOR, thread=thread, headers={"Message-ID": f"<{thread}@x.example>"})
    await run_sync(app_pool, gmail, on)
    held = [r["id"] for r in rows(admin_db) if r["status"] == "held"]
    assert len(held) == 2
    thirty_sent_today(admin_db, on, outbox.DAILY_CAP - 1)
    due_now(admin_db)
    person_lock = "SELECT pg_advisory_xact_lock(hashtextextended('mail_reply_claim:' || %s, 0))"

    async def claim(outbox_id: Any, wait: str = "0") -> str | None:
        async with queue_pool.connection() as conn, conn.transaction():
            await conn.execute("SELECT set_config('lock_timeout', %s, true)", (wait,))
            return await outbox_repo.claim(conn, outbox_id, outbox.DAILY_CAP)

    with psycopg.connect(admin_db) as holder:
        holder.execute(person_lock, (str(on.user_id),))
        with pytest.raises(psycopg.errors.LockNotAvailable):
            await claim(held[0], "200ms")
        holder.rollback()

    claimed = await asyncio.gather(claim(held[0]), claim(held[1]))
    assert sorted(c or "" for c in claimed) == ["refused", "sending"]
    assert refused_reasons(admin_db) == ["daily_limit"]


async def test_e14_a_reply_stuck_in_sending_is_never_sent_again_and_says_check_gmail(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)

    def sending_since(minutes: int) -> dict[str, Any]:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE mail_outbox SET status = 'sending', send_after = now() - interval '1 hour',"
                " decided_at = now() - make_interval(mins => %s)",
                (minutes,),
            )
        with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
            [item] = ravi.get("/api/v1/mail/outbox").json()["items"]
        found: dict[str, Any] = item
        return found

    fresh = sending_since(1)
    assert (fresh["status"], fresh["reason_text"]) == ("sending", None)
    stuck = sending_since(11)
    assert (stuck["status"], stuck["reason_text"]) == ("sending", outbox.MAY_HAVE_BEEN_SENT)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    thirty_sent_today(admin_db, on, outbox.DAILY_CAP - 1)
    later = mail(VENDOR.sender, "Java Developer | Austin", VENDOR.text)
    gmail.added = [gmail.add(later, thread="t-after-stuck")]
    await run_sync(app_pool, gmail, on)
    assert refused_reasons(admin_db) == ["daily_limit"]  # the stuck one still counts


async def test_e14_mail_naming_id_tax_or_bank_papers_is_refused_when_it_arrives(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
    world: World,
) -> None:
    exchanged(admin_db, world.ravi, "priya@quickhire.example")
    await arrives(app_pool, gmail, on, ID_MENTION)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    [refused] = rows(admin_db)
    assert (refused["status"], refused["reason"]) == ("refused", "reply_rules")
    assert ("denied", str(refused["id"])) in logged(admin_db, "mail.auto_reply_refused")


async def test_e14_a_mail_that_changed_before_the_send_is_checked_again_and_refused(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    provider_id = await arrives(app_pool, gmail, on)
    assert [r["status"] for r in rows(admin_db)] == ["held"]
    changed = VENDOR.text + "\nWe never ask for your passport before an offer."
    parts = gmail.raw[provider_id]["payload"]["parts"]
    parts[0]["body"]["data"] = base64.urlsafe_b64encode(changed.encode()).decode()
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    assert refused_reasons(admin_db) == ["reply_rules"]


async def test_e14_a_first_message_to_a_new_address_is_refused(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    newcomer = mail("Lina Park <lina@newvendor.example>", VENDOR.subject, VENDOR.text)
    await arrives(app_pool, gmail, on, newcomer)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    assert refused_reasons(admin_db) == ["new_address"]


async def test_e14_a_reply_draft_the_person_edited_is_theirs_to_send(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)
    with signed_in_client(
        "ravi@example.com", google_http=fake(gmail), auto_reply_allowed_emails=RAVI_ONLY
    ) as ravi:
        items = ravi.get("/api/v1/mail/messages").json()["items"]
        [item] = [i for i in items if i["direction"] == "received"]
        saved = to_gmail(ravi, item["id"], text="Hello Arjun,\n\nYes, call me.\n\nRavi")
    assert saved.status_code == 200, saved.text
    assert refused_reasons(admin_db) == ["edited"]
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []


@pytest.mark.parametrize(("label", "reason"), [("SENT", "already_replied"), ("DRAFT", "drafting")])
async def test_e14_a_draft_or_a_reply_by_hand_in_the_thread_stops_the_send(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
    label: str,
    reason: str,
) -> None:
    await arrives(app_pool, gmail, on)
    later = datetime.now(UTC) + timedelta(minutes=1)
    by_hand = mail("Ravi <ravi@example.com>", "Re: Java Developer", "Hi Arjun, yes.")
    gmail.add(by_hand, (label,), later, thread=THREAD)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    assert refused_reasons(admin_db) == [reason]


NEVER = ["rejection", "offer", "interview", "assessment", "info_request", "confirmation"]


@pytest.mark.parametrize("category", NEVER)
async def test_e14_rejection_offer_interview_and_other_kinds_are_never_answered(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
    world: World,
    category: str,
) -> None:
    m = CATEGORY_MAILS[category]
    exchanged(admin_db, world.ravi, m.sender.split("<")[1].rstrip(">"))
    await arrives(app_pool, gmail, on, m)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert rows(admin_db) == []
    assert gmail.sent == []


async def test_e14_old_mail_is_never_answered(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    four_days = datetime.now(UTC) - timedelta(days=4)
    await arrives(app_pool, gmail, on, VENDOR, received=four_days)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert rows(admin_db) == []
    assert gmail.sent == []


async def test_e14_a_thread_gets_at_most_one_automatic_reply(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)
    again = mail(VENDOR.sender, VENDOR.subject, VENDOR.text + "\nAny update?")
    gmail.added = [gmail.add(again, thread=THREAD)]
    await run_sync(app_pool, gmail, on)
    assert len(rows(admin_db)) == 1
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    await send_due(app_pool, queue_pool, gmail, on)
    assert len(gmail.sent) == 1


@pytest.mark.parametrize("state", ["paused", "needs_reconnect"])
async def test_e14_nothing_is_sent_while_mail_is_paused_or_needs_a_reconnect(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
    state: str,
) -> None:
    await arrives(app_pool, gmail, on)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(f"UPDATE mail_accounts SET {state} = true")  # noqa: S608 (fixed names)
    due_now(admin_db)
    gmail.calls.clear()
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.calls == []
    assert gmail.sent == []
    assert refused_reasons(admin_db) == ["paused"]


async def test_e14_without_the_send_permission_at_send_time_nothing_is_sent(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE mail_accounts SET scopes = %s", ([READONLY, COMPOSE],))
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    assert gmail.sent == []
    assert refused_reasons(admin_db) == ["scope_missing"]


async def test_e14_someone_taken_off_the_founders_list_gets_nothing_sent(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)
    due_now(admin_db)
    nobody = SETTINGS.model_copy(update={"auto_reply_allowed_emails": ""})
    await send_due(app_pool, queue_pool, gmail, on, nobody)
    assert gmail.sent == []
    assert refused_reasons(admin_db) == ["not_allowed"]


async def test_e14_the_scheduler_queues_one_send_task_for_a_person_with_due_replies(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    await arrives(app_pool, gmail, on)
    assert await outbox.enqueue_due(queue_pool) == 0
    due_now(admin_db)
    assert await outbox.enqueue_due(queue_pool) == 1
    assert await outbox.enqueue_due(queue_pool) == 0  # one waits already
    with psycopg.connect(admin_db) as conn:
        tasks = conn.execute(
            "SELECT user_id FROM tasks WHERE kind = %s", (outbox.TASK_KIND,)
        ).fetchall()
    assert tasks == [(on.user_id,)]


async def test_e14_the_app_may_only_undo_or_refuse_a_held_reply(
    app_pool: AsyncConnectionPool, on: Person, gmail: SendGmail, admin_db: str
) -> None:
    await arrives(app_pool, gmail, on)
    [held] = rows(admin_db)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=on.user_id, workspace_id=on.workspace_id) as conn:
            await conn.execute(
                "UPDATE mail_outbox SET status = 'sending', decided_at = now() WHERE id = %s",
                (held["id"],),
            )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=on.user_id, workspace_id=on.workspace_id) as conn:
            await conn.execute(
                "INSERT INTO mail_outbox (workspace_id, user_id, mail_id, thread_id, reply_type,"
                " body_enc, status, send_after, decided_at, sent_at, gmail_message_id)"
                " SELECT workspace_id, user_id, id, 't-forged', 'will_review', '\\x00', 'sent',"
                " now(), now(), now(), 'forged' FROM mail_messages WHERE direction = 'sent'",
            )
    assert [r["status"] for r in rows(admin_db)] == ["held"]


# Settings, the permission and the API


@pytest.fixture
def google(admin_db: str, gmail: SendGmail) -> FakeGoogle:
    return FakeGoogle()


def start_auto(client: TestClient, google: FakeGoogle) -> dict[str, str]:
    response = client.post("/api/v1/mail/connect/google", params={"auto_replies": "true"})
    assert response.status_code == 200, response.text
    query = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    started = {name: values[0] for name, values in query.items()}
    google.nonce = started["nonce"]
    return started


def test_e14_turning_auto_replies_on_asks_google_for_send_and_checks_it_was_granted(
    world: World, google: FakeGoogle, admin_db: str
) -> None:
    with mail_client("ravi@example.com", google, auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        query = start_auto(ravi, google)
        assert query["scope"].split() == ["openid", "email", READONLY, SEND]
        assert query["include_granted_scopes"] == "true"
        assert finish(ravi, query) == "/settings?mail_error=send_not_granted"
        refused = ravi.patch("/api/v1/mail", json={"auto_reply_types": ["will_review"]})
        google.scope = f"openid email {READONLY} {SEND}"
        assert finish(ravi, start_auto(ravi, google)) == "/settings?mail=auto_replies_ready"
        turned = ravi.patch(
            "/api/v1/mail", json={"auto_reply_types": ["will_review"], "auto_reply_hold_minutes": 5}
        )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "mail_scope_missing"
    assert turned.status_code == 200, turned.text
    assert turned.json()["auto_replies"] == {
        "allowed": True,
        "send_granted": True,
        "types": ["will_review"],
        "hold_minutes": 5,
    }
    assert google.revoked == []


def test_e14_people_off_the_founders_list_get_403(
    world: World, google: FakeGoogle, admin_db: str
) -> None:
    with mail_client("ravi@example.com", google, auto_reply_allowed_emails="") as ravi:
        connect = ravi.post("/api/v1/mail/connect/google", params={"auto_replies": "true"})
        listed = ravi.get("/api/v1/mail/outbox")
        undo = ravi.post("/api/v1/mail/outbox/01938c4e-0000-7000-8000-000000000000/undo")
        status = ravi.get("/api/v1/mail/status").json()
        turned_off = ravi.patch("/api/v1/mail", json={"auto_reply_types": []})
        turned_on = ravi.patch("/api/v1/mail", json={"auto_reply_types": ["will_review"]})
    for answer in (connect, listed, undo):
        assert answer.status_code == 403, answer.text
        assert answer.json()["error"]["code"] == "not_allowed"
    assert turned_on.status_code == 403
    assert turned_on.json()["error"]["code"] == "not_allowed"
    assert status["auto_replies"]["allowed"] is False
    assert turned_off.json()["error"]["code"] == "mail_not_connected"  # off is never refused


async def test_e14_turning_a_type_on_is_403_off_the_founders_list(
    app_pool: AsyncConnectionPool, on: Person, gmail: SendGmail
) -> None:
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails="") as ravi:
        answer = ravi.patch("/api/v1/mail", json={"auto_reply_types": ["ask_details"]})
    assert answer.status_code == 403
    assert answer.json()["error"]["code"] == "not_allowed"


async def test_e14_another_person_cannot_see_or_undo_ravis_replies(
    app_pool: AsyncConnectionPool, on: Person, gmail: SendGmail, admin_db: str
) -> None:
    await arrives(app_pool, gmail, on)
    [held] = rows(admin_db)
    everyone = "ravi@example.com, meera@example.com"
    with signed_in_client("meera@example.com", auto_reply_allowed_emails=everyone) as meera:
        listed = meera.get("/api/v1/mail/outbox")
        undo = meera.post(f"/api/v1/mail/outbox/{held['id']}/undo")
    assert listed.status_code == 200
    assert listed.json()["items"] == []
    assert undo.status_code == 404
    assert rows(admin_db)[0]["status"] == "held"


async def test_e14_the_outbox_needs_a_session_and_undo_the_csrf_token(
    app_pool: AsyncConnectionPool, on: Person, gmail: SendGmail, admin_db: str
) -> None:
    await arrives(app_pool, gmail, on)
    [held] = rows(admin_db)
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        del ravi.headers["X-CSRF-Token"]
        no_csrf = ravi.post(f"/api/v1/mail/outbox/{held['id']}/undo")
        ravi.cookies.clear()
        no_session = ravi.get("/api/v1/mail/outbox")
    assert no_csrf.status_code == 403
    assert no_session.status_code == 401
    assert rows(admin_db)[0]["status"] == "held"


# A fresh sign-in to turn replies on


def signed_in_long_ago(admin_db: str, who: Person) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE sessions SET reauth_at = now() - interval '11 minutes' WHERE user_id = %s",
            (who.user_id,),
        )


async def test_co_mail_05_turning_a_type_on_needs_a_sign_in_from_the_last_10_minutes(
    app_pool: AsyncConnectionPool, on: Person, gmail: SendGmail, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        signed_in_long_ago(admin_db, on)
        more = ravi.patch("/api/v1/mail", json={"auto_reply_types": ["will_review", "ask_details"]})
        same = ravi.patch("/api/v1/mail", json={"auto_reply_types": ["will_review"]})
        off = ravi.patch("/api/v1/mail", json={"auto_reply_types": []})
        back_on = ravi.patch("/api/v1/mail", json={"auto_reply_types": ["will_review"]})
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        fresh = ravi.patch(
            "/api/v1/mail", json={"auto_reply_types": ["will_review", "ask_details"]}
        )
    for refused in (more, back_on):
        assert refused.status_code == 403, refused.text
        assert refused.json()["error"]["code"] == "reauth_required"
    assert same.status_code == 200, same.text
    assert off.status_code == 200, off.text
    assert off.json()["auto_replies"]["types"] == []
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["auto_replies"]["types"] == ["will_review", "ask_details"]


async def test_co_mail_05_undo_never_needs_a_fresh_sign_in(
    app_pool: AsyncConnectionPool, on: Person, gmail: SendGmail, admin_db: str
) -> None:
    await arrives(app_pool, gmail, on)
    [held] = rows(admin_db)
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        signed_in_long_ago(admin_db, on)
        undone = ravi.post(f"/api/v1/mail/outbox/{held['id']}/undo")
    assert undone.status_code == 200, undone.text
    assert rows(admin_db)[0]["status"] == "undone"


async def test_co_mail_05_off_the_founders_list_an_old_sign_in_still_gets_not_allowed(
    app_pool: AsyncConnectionPool, on: Person, gmail: SendGmail, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails="") as ravi:
        signed_in_long_ago(admin_db, on)
        answer = ravi.patch("/api/v1/mail", json={"auto_reply_types": ["ask_details"]})
    assert answer.status_code == 403
    assert answer.json()["error"]["code"] == "not_allowed"


# Notice and log after an automatic reply


async def an_application(ingest_pool: AsyncConnectionPool) -> str:
    """Ravi's application to a fictional Java Developer job; its id."""
    job_id = await posting(ingest_pool, "Java Developer", company())
    with signed_in_client("ravi@example.com") as client:
        return str(apply_to(client, job_id)["id"])


def link(admin_db: str, provider_id: str, application_id: str) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE mail_messages SET application_id = %s WHERE provider_id = %s",
            (application_id, provider_id),
        )


def notes(admin_db: str, application_id: str) -> list[tuple[str, bytes]]:
    with psycopg.connect(admin_db) as conn:
        found = conn.execute(
            "SELECT actor, note_enc FROM application_events"
            " WHERE application_id = %s AND type = 'note'",
            (application_id,),
        ).fetchall()
    return [(r[0], bytes(r[1])) for r in found]


async def test_co_mail_07_a_sent_reply_is_told_on_its_application_and_in_the_outbox(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    provider_id = await arrives(app_pool, gmail, on)
    application_id = await an_application(ingest_pool)
    link(admin_db, provider_id, application_id)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    await send_due(app_pool, queue_pool, gmail, on)
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        [sent] = ravi.get("/api/v1/mail/outbox").json()["items"]
        timeline = ravi.get(f"/api/v1/applications/{application_id}/timeline").json()["items"]
    line = sent["text"].split("\n\n")[1]
    assert line.endswith("I will review it and get back to you soon.")
    told = f"We replied to {ARJUN} about the Java Developer role. What we said: {line}"
    assert sent["notice"] == told
    [event] = [e for e in timeline if e["type"] == "note"]
    assert (event["note"], event["actor"]) == (told, "system")
    [(_, sealed)] = notes(admin_db, application_id)
    assert ARJUN.encode() not in sealed  # sealed like a person's note
    assert b"Best regards" not in sealed  # the reply's line only, never more


async def test_co_mail_07_an_unlinked_mail_adds_nothing_to_any_application(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
) -> None:
    application_id = await an_application(ingest_pool)
    await arrives(app_pool, gmail, on)
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        [sent] = ravi.get("/api/v1/mail/outbox").json()["items"]
    assert len(gmail.sent) == 1
    assert sent["notice"].startswith(f"We replied to {ARJUN}. What we said: Thank you")
    assert notes(admin_db, application_id) == []


@pytest.mark.parametrize("ending", ["undone", "refused"])
async def test_co_mail_07_an_undone_or_refused_reply_adds_nothing(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
    world: World,
    ending: str,
) -> None:
    provider_id = await arrives(app_pool, gmail, on)
    application_id = await an_application(ingest_pool)
    link(admin_db, provider_id, application_id)
    [held] = rows(admin_db)
    if ending == "undone":
        with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
            assert ravi.post(f"/api/v1/mail/outbox/{held['id']}/undo").status_code == 200
    else:
        await turn_on(app_pool, world)  # every type off: refused when its time comes
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    with signed_in_client("ravi@example.com", auto_reply_allowed_emails=RAVI_ONLY) as ravi:
        [listed] = ravi.get("/api/v1/mail/outbox").json()["items"]
    assert (listed["status"], listed["notice"]) == (ending, None)
    assert gmail.sent == []
    assert notes(admin_db, application_id) == []


async def test_co_mail_07_a_failed_timeline_note_keeps_the_sent_mark_and_its_log(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    on: Person,
    gmail: SendGmail,
    admin_db: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken(conn: Any, *_: Any) -> None:
        await conn.execute("SELECT 1 / 0")  # a database error inside the note's own step

    monkeypatch.setattr(outbox, "system_note", broken)
    provider_id = await arrives(app_pool, gmail, on)
    link(admin_db, provider_id, await an_application(ingest_pool))
    due_now(admin_db)
    await send_due(app_pool, queue_pool, gmail, on)
    [done] = rows(admin_db)
    assert (done["status"], len(gmail.sent)) == ("sent", 1)
    assert ("ok", str(done["id"])) in logged(admin_db, "mail.auto_reply_sent")
