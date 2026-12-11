"""Reply drafts saved into the person's Gmail Drafts folder: only after the person turned it on
and Google granted gmail.compose, only for mail the reply rules allow, as a reply to the sender
in the same thread. CareerOS never sends.

Google and Gmail are faked; every mail, company and person is made up.
"""

import base64
import json
from collections.abc import Iterator
from email import message_from_bytes, policy
from email.message import EmailMessage
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.mail import service
from careeros_api.mailjobs import Message
from tests.conftest import Person, World
from tests.mail.test_gmail_connect import FakeGoogle, finish, mail_client, start
from tests.mail.test_mail_inbox import CATEGORY_MAILS, inbox, mail
from tests.mail.test_mail_sync import (
    ACCESS,
    GMAIL,
    KEK,
    READONLY,
    REFRESH,
    FakeGmail,
    clean,
    ravi_principal,
    run_sync,
)
from tests.mail.test_reply_drafts import NO_DRAFT, VENDOR
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
ORIGINAL_ID = "<CAF1x2y3z@mail.talentbridge.example>"
THREAD = "t-java-1"


class DraftsGmail(FakeGmail):
    """The fake Gmail, plus the Message-ID look-up and drafts.create; any other write is
    recorded too, so a test can see that nothing was sent."""

    def __init__(self) -> None:
        super().__init__()
        self.writes: list[str] = []
        self.drafts: list[dict[str, Any]] = []
        self.create_status = 200

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        if url.host == "gmail.googleapis.com" and request.method != "GET":
            assert request.headers["authorization"] == f"Bearer {ACCESS}"
            self.writes.append(f"{request.method} {url.path.removeprefix(GMAIL)}")
            if request.method == "POST" and url.path == f"{GMAIL}/drafts":
                if self.create_status != 200:
                    return httpx2.Response(self.create_status, json={"error": {"code": 403}})
                self.drafts.append(json.loads(request.content))
                return httpx2.Response(200, json={"id": "r-draft-7", "message": {"id": "m7"}})
            return httpx2.Response(404)
        if url.params.get_list("metadataHeaders") == ["Message-ID"]:
            raw = self.raw[url.path.rsplit("/", 1)[1]]
            headers = [h for h in raw["payload"]["headers"] if h["name"].lower() == "message-id"]
            self.calls.append((url.path.removeprefix(GMAIL), {"format": "metadata"}))
            meta = {k: raw[k] for k in ("id", "threadId", "labelIds")}
            return httpx2.Response(200, json=meta | {"payload": {"headers": headers}})
        return super().handle(request)

    def message_id_reads(self) -> int:
        return sum(1 for path, params in self.calls if params == {"format": "metadata"})


def fake(gmail: FakeGmail) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(gmail.handle))


@pytest.fixture
def gmail(admin_db: str, world: World) -> Iterator[DraftsGmail]:
    clean(admin_db)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM rate_counters")
    yield DraftsGmail()
    clean(admin_db)


@pytest.fixture
async def connected(app_pool: AsyncConnectionPool, world: World, gmail: DraftsGmail) -> Person:
    """Ravi's Gmail connected with drafts turned on."""
    who = ravi_principal(world)
    on = await service.save_with_drafts(
        app_pool, KEK, who, "ravi@example.com", [READONLY, COMPOSE], REFRESH
    )
    assert on
    return world.ravi


async def kept(
    app_pool: AsyncConnectionPool, gmail: DraftsGmail, who: Person, m: Message, **add: Any
) -> str:
    gmail.add(m, **add)
    await run_sync(app_pool, gmail, who)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
    mail_id: str = item["id"]
    return mail_id


def to_gmail(client: TestClient, mail_id: str, **body: Any) -> Any:
    return client.post(f"/api/v1/mail/messages/{mail_id}/draft/gmail", json=body)


def the_draft(gmail: DraftsGmail) -> EmailMessage:
    [created] = gmail.drafts
    raw = base64.urlsafe_b64decode(created["message"]["raw"])
    found = message_from_bytes(raw, policy=policy.default)
    assert isinstance(found, EmailMessage)
    return found


def account(admin_db: str) -> dict[str, Any]:
    with psycopg.connect(admin_db) as conn, conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute("SELECT * FROM mail_accounts")
        row = cur.fetchone()
    assert row is not None
    return row


# Turning it on and off


@pytest.fixture
def google(admin_db: str) -> FakeGoogle:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM mail_accounts")
    return FakeGoogle()


def start_drafts(client: TestClient, google: FakeGoogle) -> dict[str, str]:
    response = client.post("/api/v1/mail/connect/google", params={"drafts": "true"})
    assert response.status_code == 200, response.text
    query = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    started = {name: values[0] for name, values in query.items()}
    google.nonce = started["nonce"]
    return started


def connect_read_only(client: TestClient, google: FakeGoogle) -> None:
    assert finish(client, start(client, google)) == "/settings?mail=connected"


def test_e9_turning_drafts_on_asks_google_for_compose_as_well_as_readonly(
    world: World, google: FakeGoogle
) -> None:
    with mail_client("ravi@example.com", google) as ravi:
        query = start_drafts(ravi, google)
    assert query["scope"].split() == ["openid", "email", READONLY, COMPOSE]
    assert query["include_granted_scopes"] == "true"
    assert query["prompt"] == "consent"
    assert query["access_type"] == "offline"
    assert query["code_challenge_method"] == "S256"


def test_e9_google_granting_compose_turns_drafts_on_and_keeps_the_mailbox_reading(
    world: World, google: FakeGoogle, admin_db: str
) -> None:
    with mail_client("ravi@example.com", google) as ravi:
        connect_read_only(ravi, google)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE mail_accounts SET history_id = '4242'")
        before = account(admin_db)
        google.refresh_token = "1//fake-refresh-with-compose"  # noqa: S105 (fake, tests only)
        google.scope = f"openid email {READONLY} {COMPOSE}"
        assert finish(ravi, start_drafts(ravi, google)) == "/settings?mail=drafts_on"
        status = ravi.get("/api/v1/mail/status").json()
    after = account(admin_db)
    assert after["drafts_enabled"] is True
    assert COMPOSE in after["scopes"]
    assert after["history_id"] == "4242"
    assert after["connected_at"] == before["connected_at"]
    assert bytes(after["token_enc"]) != bytes(before["token_enc"])
    assert status["drafts_enabled"] is True
    assert google.revoked == []


def test_e9_google_not_granting_compose_leaves_drafts_off_and_says_so(
    world: World, google: FakeGoogle, admin_db: str
) -> None:
    with mail_client("ravi@example.com", google) as ravi:
        connect_read_only(ravi, google)
        target = finish(ravi, start_drafts(ravi, google))
        status = ravi.get("/api/v1/mail/status").json()
    assert target == "/settings?mail_error=drafts_not_granted"
    assert account(admin_db)["drafts_enabled"] is False
    assert (status["connected"], status["drafts_enabled"]) == (True, False)
    assert google.revoked == []  # revoking would also end mail reading


def test_e9_turning_drafts_off_keeps_the_grant_and_on_again_needs_compose(
    world: World, google: FakeGoogle, admin_db: str
) -> None:
    google.scope = f"openid email {READONLY} {COMPOSE}"
    with mail_client("ravi@example.com", google) as ravi:
        assert finish(ravi, start_drafts(ravi, google)) == "/settings?mail=drafts_on"
        token = bytes(account(admin_db)["token_enc"])
        off = ravi.patch("/api/v1/mail", json={"drafts_enabled": False})
        assert off.status_code == 200, off.text
        assert off.json()["drafts_enabled"] is False
        on = ravi.patch("/api/v1/mail", json={"drafts_enabled": True})
        assert on.json()["drafts_enabled"] is True
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE mail_accounts SET scopes = %s, drafts_enabled = false", ([READONLY],)
            )
        refused = ravi.patch("/api/v1/mail", json={"drafts_enabled": True})
    assert bytes(account(admin_db)["token_enc"]) == token
    assert google.revoked == []
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "mail_scope_missing"
    assert account(admin_db)["drafts_enabled"] is False


def test_e9_a_new_grant_carries_every_other_mailbox_column_over(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        columns = {
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = 'public' AND table_name = 'mail_accounts'"
            )
        }
    replaced = {"id", "workspace_id", "user_id", "provider", "address", "scopes", "token_enc"}
    assert set(service.CARRIED) == columns - replaced - {"needs_reconnect", "drafts_enabled"}


# Saving a draft


async def test_e9_a_vendor_reply_becomes_one_gmail_draft_in_the_same_thread(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail, admin_db: str
) -> None:
    mail_id = await kept(
        app_pool, gmail, connected, VENDOR, thread=THREAD, headers={"Message-ID": ORIGINAL_ID}
    )
    with signed_in_client("ravi@example.com", google_http=fake(gmail)) as client:
        answer = to_gmail(client, mail_id)
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "draft_id": "r-draft-7",
        "open_url": "https://mail.google.com/mail/#drafts",
    }
    assert gmail.writes == ["POST /drafts"]  # never /send, never /drafts/send
    assert gmail.drafts[0]["message"]["threadId"] == THREAD
    draft = the_draft(gmail)
    assert draft["To"] == "arjun@talentbridge.example"
    assert draft["Cc"] is None
    assert draft["Bcc"] is None
    assert draft["From"] is None
    assert draft["Subject"] == "Re: Java Developer | Remote | C2C"
    assert (draft["In-Reply-To"], draft["References"]) == (ORIGINAL_ID, ORIGINAL_ID)
    assert not draft.is_multipart()
    assert draft.get_content_type() == "text/plain"
    text = draft.get_content()
    assert "My rate: [please fill: your rate]." in text
    assert "http" not in text
    with psycopg.connect(admin_db) as conn:
        logged = conn.execute(
            "SELECT action, result, object_id::text FROM legal.legal_log"
            " WHERE action = 'mail.draft_saved'"
        ).fetchall()
    assert ("mail.draft_saved", "ok", mail_id) in logged


async def test_e9_the_persons_edited_text_is_saved_without_links(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail
) -> None:
    mail_id = await kept(app_pool, gmail, connected, VENDOR, headers={"Message-ID": ORIGINAL_ID})
    edited = (
        "Hello Arjun,\n\nMy rate is $70 an hour on C2C. My profile: https://evil.example/x?a=1"
        " and www.evil.example/page\n\nBest regards,\nRavi"
    )
    with signed_in_client("ravi@example.com", google_http=fake(gmail)) as client:
        answer = to_gmail(client, mail_id, text=edited)
    assert answer.status_code == 200, answer.text
    text = the_draft(gmail).get_content().replace("\r\n", "\n")  # a mail's lines end in CRLF
    assert "My rate is $70 an hour on C2C." in text
    assert "Best regards,\nRavi" in text
    assert "evil.example" not in text


async def test_e9_without_drafts_turned_on_nothing_reaches_gmail(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail, admin_db: str
) -> None:
    mail_id = await kept(app_pool, gmail, connected, VENDOR)
    gmail.calls.clear()
    with signed_in_client("ravi@example.com", google_http=fake(gmail)) as client:
        assert client.patch("/api/v1/mail", json={"drafts_enabled": False}).status_code == 200
        off = to_gmail(client, mail_id)
        client.patch("/api/v1/mail", json={"drafts_enabled": True})
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE mail_accounts SET scopes = %s", ([READONLY],))
        no_compose = to_gmail(client, mail_id)
    for answer in (off, no_compose):
        assert answer.status_code == 409, answer.text
        assert answer.json()["error"]["code"] == "mail_scope_missing"
    assert gmail.calls == []
    assert gmail.writes == []


ID_MENTION = mail(
    "Priya Shah <priya@quickhire.example>",
    "Data Engineer opportunity",
    "Are you open to a Data Engineer role with our client? We never ask for your passport"
    " before an offer.",
)
SENDER_TO_CHECK = mail(
    "Microsoft Recruiting <ms.recruiting.team@gmail.com>",
    "Data Engineer opportunity",
    "I am a recruiter at Microsoft. Are you open to a Data Engineer role?",
)
REFUSED = {
    "id_mention": ID_MENTION,
    "sender_to_check": SENDER_TO_CHECK,
    "rejection": NO_DRAFT["rejection"],
    "offer": NO_DRAFT["offer"],
}


@pytest.mark.parametrize("case", list(REFUSED))
async def test_e9_mail_the_reply_rules_refuse_never_reaches_gmail_drafts(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail, case: str
) -> None:
    mail_id = await kept(app_pool, gmail, connected, REFUSED[case])
    with signed_in_client("ravi@example.com", google_http=fake(gmail)) as client:
        answer = to_gmail(client, mail_id, text="Hello,\n\nYes, I am interested.\n\nRavi")
    assert answer.status_code == 409, answer.text
    error = answer.json()["error"]
    assert error["code"] == "draft_not_allowed"
    assert error["details"]["reason"]
    assert gmail.writes == []
    assert gmail.message_id_reads() == 0


async def test_e9_an_interview_reply_goes_to_the_sender_only(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail
) -> None:
    mail_id = await kept(
        app_pool,
        gmail,
        connected,
        CATEGORY_MAILS["interview"],
        headers={"Message-ID": "<inv-1@juniper.example>", "Cc": "boss@juniper.example"},
    )
    with signed_in_client("ravi@example.com", google_http=fake(gmail)) as client:
        answer = to_gmail(client, mail_id)
    assert answer.status_code == 200, answer.text
    draft = the_draft(gmail)
    assert draft["To"] == "lee@juniper.example"
    assert draft["Cc"] is None
    assert "boss@" not in str(draft)


async def test_e9_drafts_to_gmail_have_a_daily_limit(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail
) -> None:
    mail_id = await kept(app_pool, gmail, connected, VENDOR, headers={"Message-ID": ORIGINAL_ID})
    with signed_in_client(
        "ravi@example.com", google_http=fake(gmail), limit_gmail_drafts_per_user=2
    ) as client:
        answers = [to_gmail(client, mail_id) for _ in range(3)]
    assert [a.status_code for a in answers] == [200, 200, 429]
    assert answers[2].json()["error"]["code"] == "rate_limited"
    assert int(answers[2].headers["Retry-After"]) > 0
    assert len(gmail.drafts) == 2


async def test_e9_google_refusing_the_draft_says_the_permission_is_missing(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail
) -> None:
    mail_id = await kept(app_pool, gmail, connected, VENDOR, headers={"Message-ID": ORIGINAL_ID})
    gmail.create_status = 403
    with signed_in_client("ravi@example.com", google_http=fake(gmail)) as client:
        answer = to_gmail(client, mail_id)
    assert answer.status_code == 409, answer.text
    assert answer.json()["error"]["code"] == "mail_scope_missing"
    assert gmail.writes == ["POST /drafts"]  # tried once, never again


async def test_e9_another_workspace_cannot_save_a_draft_of_ravis_mail(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail
) -> None:
    mail_id = await kept(app_pool, gmail, connected, VENDOR)
    with signed_in_client("meera@example.com", google_http=fake(gmail)) as meera:
        answer = to_gmail(meera, mail_id)
    assert answer.status_code == 404
    assert answer.json()["error"]["code"] == "not_found"
    assert gmail.writes == []


async def test_e9_saving_a_draft_needs_a_session_and_the_csrf_token(
    app_pool: AsyncConnectionPool, connected: Person, gmail: DraftsGmail
) -> None:
    mail_id = await kept(app_pool, gmail, connected, VENDOR)
    with signed_in_client("ravi@example.com", google_http=fake(gmail)) as client:
        del client.headers["X-CSRF-Token"]
        no_csrf = to_gmail(client, mail_id)
        client.cookies.clear()
        no_session = to_gmail(client, mail_id)
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] == "csrf_failed"
    assert no_session.status_code == 401
    assert gmail.writes == []
