"""Signing in with an emailed link, the session cookie, CSRF protection and /me."""

import re
import smtplib
import ssl
from collections.abc import Iterator
from uuid import UUID

import anyio
import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from careeros_api.identity.router import web_origin
from careeros_api.main import create_app
from careeros_api.platform.mail import Email, MemoryMailer, SmtpMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, LEGAL_LOG_KEY, World, as_role

ALLOWED = (
    "ravi@example.com,meera@example.com,lina@example.com,sam@example.com,nadia@example.com,"
    "omar@example.com"
)


@pytest.fixture
def mailer() -> MemoryMailer:
    return MemoryMailer()


@pytest.fixture
def client(world: World, mailer: MemoryMailer, admin_db: str) -> Iterator[TestClient]:
    # Other tests sign in as the same people; start from no links so the 3-an-hour limit is fresh.
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM magic_link_tokens")
    settings = Settings(
        env="dev",
        database_url=as_role("careeros_app"),
        secret_key=SecretStr("test-only-secret"),
        data_key=DATA_KEY,
        allowed_emails=ALLOWED,
        public_url="https://careeros.example",
    )
    with TestClient(create_app(settings, mailer), base_url="https://testserver") as c:
        yield c


def sign_in(client: TestClient, mailer: MemoryMailer, email: str) -> str:
    assert client.post("/auth/email/start", json={"email": email}).status_code == 202
    match = re.search(r"#token=(\S+)", mailer.sent[-1].body)
    assert match is not None
    response = client.post("/auth/email/verify", json={"token": match.group(1)})
    assert response.status_code == 200, response.text
    return match.group(1)


def test_co_adm_01_magic_link_signs_in_and_me_shows_the_user(
    client: TestClient, mailer: MemoryMailer, world: World
) -> None:
    sign_in(client, mailer, "Ravi@Example.com ")
    me = client.get("/api/v1/me").json()
    assert me["email"] == "ravi@example.com"
    assert me["workspace_id"] == str(world.ravi.workspace_id)
    assert mailer.sent[-1].body.count("https://careeros.example/sign-in/link#token=") == 1


def test_co_adm_01_first_sign_in_creates_user_and_personal_workspace(
    client: TestClient, mailer: MemoryMailer
) -> None:
    sign_in(client, mailer, "lina@example.com")
    me = client.get("/api/v1/me").json()
    assert me["email"] == "lina@example.com"
    assert me["role"] == "student"


def test_co_adm_01_link_works_only_once(client: TestClient, mailer: MemoryMailer) -> None:
    token = sign_in(client, mailer, "meera@example.com")
    again = client.post("/auth/email/verify", json={"token": token})
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "magic_link_used_or_expired"


def test_co_adm_01_unknown_email_gets_same_answer_and_no_mail(
    client: TestClient, mailer: MemoryMailer
) -> None:
    response = client.post("/auth/email/start", json={"email": "stranger@example.com"})
    assert response.status_code == 202
    assert mailer.sent == []


def test_co_adm_01_me_requires_sign_in(client: TestClient) -> None:
    response = client.get("/api/v1/me")
    assert response.status_code == 401
    body = response.json()["error"]
    assert body["code"] == "unauthenticated"
    assert body["request_id"].startswith("req_")


def test_h7_each_user_sees_only_their_own_account(
    client: TestClient, mailer: MemoryMailer, world: World
) -> None:
    sign_in(client, mailer, "ravi@example.com")
    ravi = client.get("/api/v1/me").json()
    client.cookies.clear()
    sign_in(client, mailer, "meera@example.com")
    meera = client.get("/api/v1/me").json()
    assert ravi["id"] == str(world.ravi.user_id)
    assert meera["id"] == str(world.meera.user_id)


def test_co_adm_01_sign_out_needs_csrf_then_ends_the_session(
    client: TestClient, mailer: MemoryMailer
) -> None:
    sign_in(client, mailer, "ravi@example.com")
    blocked = client.post("/auth/logout")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "csrf_failed"
    forged = client.post("/auth/logout", headers={"X-CSRF-Token": "abc.def"})
    assert forged.status_code == 403
    session_cookie = client.cookies["__Host-session"]
    token = client.cookies["__Host-csrf"]
    assert client.post("/auth/logout", headers={"X-CSRF-Token": token}).status_code == 204
    client.cookies.set("__Host-session", session_cookie)
    assert client.get("/api/v1/me").status_code == 401


def test_co_adm_01_cross_site_requests_are_refused(client: TestClient) -> None:
    response = client.post(
        "/auth/email/start",
        json={"email": "ravi@example.com"},
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_api_errors_use_the_stable_shape_for_bad_input(client: TestClient) -> None:
    response = client.post("/auth/email/start", json={"email": "not-an-email"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


def test_co_adm_01_expired_link_is_refused(
    client: TestClient, mailer: MemoryMailer, admin_db: str
) -> None:
    client.post("/auth/email/start", json={"email": "meera@example.com"})
    match = re.search(r"#token=(\S+)", mailer.sent[-1].body)
    assert match is not None
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE magic_link_tokens SET expires_at = now() - interval '1 second'")
    response = client.post("/auth/email/verify", json={"token": match.group(1)})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "magic_link_used_or_expired"


def test_co_adm_01_fourth_link_in_an_hour_is_not_sent(
    client: TestClient, mailer: MemoryMailer, admin_db: str
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM magic_link_tokens WHERE email = 'lina@example.com'")
    for _ in range(4):
        assert (
            client.post("/auth/email/start", json={"email": "lina@example.com"}).status_code == 202
        )
    assert len([m for m in mailer.sent if m.to == "lina@example.com"]) == 3


def test_co_adm_01_verify_from_another_site_is_refused(client: TestClient) -> None:
    response = client.post(
        "/auth/email/verify",
        json={"token": "x" * 43},
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


@pytest.mark.parametrize(
    ("origin", "refused"),
    [
        ("https://evil.example", True),
        ("null", True),
        ("https://careeros.example.evil.example", True),
        ("https://careeros.example", False),  # the web app's own origin (settings.public_url)
        (None, False),  # no browser headers at all: the token or CSRF check still applies
    ],
)
def test_co_adm_01_without_sec_fetch_site_the_origin_must_be_ours(
    client: TestClient, origin: str | None, refused: bool
) -> None:
    headers = {"Origin": origin} if origin else {}
    response = client.post("/auth/email/verify", json={"token": "x" * 43}, headers=headers)
    assert (response.json()["error"]["code"] == "csrf_failed") is refused


def test_co_adm_01_user_without_a_personal_workspace_gets_one(
    client: TestClient, mailer: MemoryMailer, admin_db: str
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("INSERT INTO users (email) VALUES ('sam@example.com') ON CONFLICT DO NOTHING")
    sign_in(client, mailer, "sam@example.com")
    assert client.get("/api/v1/me").json()["email"] == "sam@example.com"


def users_with(admin_db: str, email: str) -> list[tuple[object, bool]]:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT id, deleted_at IS NOT NULL FROM users WHERE lower(email) = %s", (email,)
        ).fetchall()
    return [(row[0], row[1]) for row in rows]


def test_co_adm_01_magic_link_for_an_account_being_deleted_is_refused_and_makes_no_user(
    client: TestClient, mailer: MemoryMailer, admin_db: str
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("INSERT INTO users (email, deleted_at) VALUES ('nadia@example.com', now())")
    assert client.post("/auth/email/start", json={"email": "Nadia@Example.com"}).status_code == 202
    match = re.search(r"#token=(\S+)", mailer.sent[-1].body)
    assert match is not None
    response = client.post("/auth/email/verify", json={"token": match.group(1)})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "magic_link_used_or_expired"
    assert "__Host-session" not in client.cookies
    assert [deleted for _, deleted in users_with(admin_db, "nadia@example.com")] == [True]


def test_co_adm_01_after_the_hard_delete_the_address_signs_up_as_a_new_user(
    client: TestClient, mailer: MemoryMailer, admin_db: str
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO users (email, deleted_at) VALUES ('omar@example.com', now()) RETURNING id"
        ).fetchone()
        assert row is not None
        conn.execute("DELETE FROM users WHERE id = %s", (row[0],))
    sign_in(client, mailer, "omar@example.com")
    me = client.get("/api/v1/me").json()
    assert me["email"] == "omar@example.com"
    assert me["id"] != str(row[0])
    assert users_with(admin_db, "omar@example.com") == [(UUID(me["id"]), False)]


async def wait_for_lock(admin_db: str, pid: int) -> None:
    async with await psycopg.AsyncConnection.connect(admin_db, autocommit=True) as conn:
        with anyio.fail_after(5):
            while True:
                cur = await conn.execute(
                    "SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", (pid,)
                )
                if await cur.fetchone() == ("Lock",):
                    return
                await anyio.sleep(0.01)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("email", "existing"), [("tara@example.com", False), ("ishan@example.com", True)]
)
async def test_co_adm_01_two_sign_ins_at_once_give_one_user_and_no_error(
    admin_db: str, email: str, existing: bool
) -> None:
    if existing:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("INSERT INTO users (email) VALUES (%s)", (email,))
    call = "SELECT user_id FROM identity_sign_in('email', %s, %s)"
    app = as_role("careeros_app")
    second_row: list[tuple[UUID] | None] = []
    async with (
        await psycopg.AsyncConnection.connect(app) as first,
        await psycopg.AsyncConnection.connect(app) as second,
    ):
        first_row = await (await first.execute(call, (email, email))).fetchone()

        async def second_sign_in() -> None:
            second_row.append(await (await second.execute(call, (email, email))).fetchone())
            await second.commit()

        async with anyio.create_task_group() as tasks:
            tasks.start_soon(second_sign_in)
            await wait_for_lock(admin_db, second.info.backend_pid)
            await first.commit()
    assert first_row is not None
    assert second_row == [first_row]
    assert users_with(admin_db, email) == [(first_row[0], False)]


@pytest.mark.parametrize(
    "missing",
    [{"secret_key": None}, {"smtp_host": None}, {"legal_log_key": None}],
    ids=["no-secret", "no-smtp", "no-legal-log-key"],
)
def test_server_refuses_to_start_without_secret_or_mailer(
    world: World, missing: dict[str, object]
) -> None:
    values: dict[str, object] = {
        "env": "production",
        "database_url": as_role("careeros_app"),
        "secret_key": SecretStr("s"),
        "data_key": DATA_KEY,
        "legal_log_key": LEGAL_LOG_KEY,
        "smtp_host": "smtp.example.com",
        "smtp_user": "u",
        "smtp_password": SecretStr("p"),
    }
    settings = Settings.model_validate(values | missing)
    with pytest.raises(RuntimeError), TestClient(create_app(settings)):
        pass


def test_co_adm_01_mail_outage_gives_the_same_answer(world: World) -> None:
    class BrokenMailer:
        def send(self, email: Email) -> None:
            raise smtplib.SMTPServerDisconnected("down")

    settings = Settings(
        env="dev",
        database_url=as_role("careeros_app"),
        secret_key=SecretStr("test-only-secret"),
        data_key=DATA_KEY,
        allowed_emails=ALLOWED,
    )
    with TestClient(create_app(settings, BrokenMailer()), base_url="https://testserver") as c:
        assert c.post("/auth/email/start", json={"email": "meera@example.com"}).status_code == 202


def test_smtp_mailer_checks_the_server_certificate(monkeypatch: pytest.MonkeyPatch) -> None:
    contexts: list[ssl.SSLContext] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            pass

        def __enter__(self) -> FakeSmtp:
            return self

        def __exit__(self, *exc: object) -> None:
            pass

        def starttls(self, context: ssl.SSLContext) -> None:
            contexts.append(context)

        def login(self, user: str, password: str) -> None:
            pass

        def send_message(self, message: object) -> None:
            pass

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    SmtpMailer("smtp.example.com", 587, "u", "p", "CareerOS <a@example.com>").send(
        Email(to="ravi@example.com", subject="s", body="b")
    )
    assert contexts[0].verify_mode == ssl.CERT_REQUIRED
    assert contexts[0].check_hostname


@pytest.mark.parametrize(
    ("public_url", "origin"),
    [
        ("https://careeros.example", "https://careeros.example"),
        ("https://CareerOS.Example:443/app/", "https://careeros.example"),
        ("http://localhost:80", "http://localhost"),
        ("http://localhost:5173", "http://localhost:5173"),
        ("https://[::1]:8443", "https://[::1]:8443"),
    ],
)
def test_co_adm_01_web_origin_is_written_as_a_browser_sends_it(
    public_url: str, origin: str
) -> None:
    assert web_origin(public_url) == origin
