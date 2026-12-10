"""CO-UX-09 web push: the opt-in endpoints, the sealed subscription rows, and the sender against a
fake push service (never the network). Fictional people only."""

import base64
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid7

import httpx2
import psycopg
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from careeros_api.platform import crypto
from careeros_api.platform.db import scoped_tx
from careeros_api.push import service
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World
from tests.jobs.test_alert_emails import seed_with, send_digests_for
from tests.platform import test_shared_workspace
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

CONFIG = "/api/v1/push/config"
SUBSCRIBE = "/api/v1/push/subscribe"
SUBJECT = "mailto:ops@example.com"
PUBLIC, PRIVATE = service.new_vapid_keys()
ON: dict[str, Any] = {
    "vapid_public_key": PUBLIC,
    "vapid_private_key": SecretStr(PRIVATE),
    "vapid_subject": SUBJECT,
}
KEK = crypto.load_kek(Settings(data_key=DATA_KEY))
team = test_shared_workspace.team  # the two-member workspace fixture


def fresh_email() -> str:
    return f"push-{uuid7().hex[-10:]}@example.com"


def endpoint() -> str:
    return f"https://fcm.googleapis.com/fcm/send/{uuid7().hex}"


def browser(address: str, p256dh: str = "BPhone-key", auth: str = "phone-auth") -> dict[str, Any]:
    return {"endpoint": address, "keys": {"p256dh": p256dh, "auth": auth}}


@contextmanager
def push_client(email: str | None = None) -> Iterator[TestClient]:
    with signed_in_client(email or fresh_email(), **ON) as client:
        yield client


def who(client: TestClient) -> tuple[UUID, UUID]:
    me = client.get("/api/v1/me").json()
    return UUID(me["workspace_id"]), UUID(me["id"])


def rows(admin_db: str, address: str) -> list[dict[str, Any]]:
    with psycopg.connect(admin_db) as conn:
        cur = conn.execute(
            "SELECT id, workspace_id, user_id, p256dh_enc, auth_enc, user_agent_label, last_ok_at,"
            " failed_count FROM push_subscriptions WHERE endpoint = %s ORDER BY created_at",
            (address,),
        )
        names = [c.name for c in cur.description or []]
        return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def test_co_ux_09_push_is_off_without_keys(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        config = client.get(CONFIG)
        made = client.post(SUBSCRIBE, json=browser(endpoint()))
    assert config.json() == {"vapid_public_key": ""}
    assert made.status_code == 503
    assert made.json()["error"]["code"] == "not_configured"


def test_co_ux_09_any_empty_key_means_off() -> None:
    assert service.load_vapid(Settings(**ON)) is not None
    for name, empty in (
        ("vapid_public_key", ""),
        ("vapid_private_key", None),
        ("vapid_private_key", SecretStr("")),
        ("vapid_subject", ""),
    ):
        assert service.load_vapid(Settings(**{**ON, name: empty})) is None, name


def test_co_ux_09_keys_that_do_not_belong_together_stop_the_start() -> None:
    other_public, _ = service.new_vapid_keys()
    with pytest.raises(RuntimeError, match="VAPID"):
        service.load_vapid(Settings(**{**ON, "vapid_public_key": other_public}))


def test_co_ux_09_config_gives_the_public_key(admin_db: str) -> None:
    with push_client() as client:
        assert client.get(CONFIG).json() == {"vapid_public_key": PUBLIC}


def test_co_ux_09_push_needs_sign_in_and_the_csrf_token(admin_db: str) -> None:
    address = endpoint()
    with push_client() as client:
        del client.headers["X-CSRF-Token"]
        no_csrf = [
            client.post(SUBSCRIBE, json=browser(address)).status_code,
            client.request("DELETE", SUBSCRIBE, json={"endpoint": address}).status_code,
        ]
        client.cookies.clear()
        signed_out = [
            client.get(CONFIG).status_code,
            client.post(SUBSCRIBE, json=browser(address)).status_code,
            client.request("DELETE", SUBSCRIBE, json={"endpoint": address}).status_code,
        ]
    assert no_csrf == [403, 403]
    assert signed_out == [401, 401, 401]
    assert rows(admin_db, address) == []


async def test_co_ux_09_one_sealed_row_per_browser(
    admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    address = endpoint()
    iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"
    with push_client() as client:
        first = client.post(SUBSCRIBE, json=browser(address))
        again = client.post(
            SUBSCRIBE, json=browser(address, "BNew-key", "new-auth"), headers={"User-Agent": iphone}
        )
        workspace_id, user_id = who(client)
    assert (first.status_code, again.status_code) == (204, 204)
    (row,) = rows(admin_db, address)
    assert row["user_agent_label"] == "iPhone"
    assert b"BNew-key" not in row["p256dh_enc"]
    assert b"new-auth" not in row["auth_enc"]
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=workspace_id) as conn:
        dek = await crypto.data_key(conn, KEK, user_id)
    opened = [
        crypto.unseal(
            dek,
            row[f"{name}_enc"],
            crypto.bound_to("push_subscriptions", f"{name}_enc", workspace_id, user_id, row["id"]),
        )
        for name in ("p256dh", "auth")
    ]
    assert opened == [b"BNew-key", b"new-auth"]


@pytest.mark.parametrize(
    "address",
    [
        "http://fcm.googleapis.com/fcm/send/abc",
        "https://fcm.googleapis.com.evil.example/x",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost/push",
        "https://user@fcm.googleapis.com/fcm/send/abc",
        "https://fcm.googleapis.com:8443/fcm/send/abc",
        "not a link",
    ],
)
def test_co_ux_09_only_known_push_services(admin_db: str, address: str) -> None:
    with push_client() as client:
        made = client.post(SUBSCRIBE, json=browser(address))
    assert made.status_code == 422
    assert made.json()["error"]["code"] == "url_not_allowed"


def test_co_ux_09_the_big_push_services_are_allowed(admin_db: str) -> None:
    with push_client() as client:
        for address in (
            "https://updates.push.services.mozilla.com/wpush/v2/abc",
            "https://web.push.apple.com/QGx-abc",
            "https://wns2-par02p.notify.windows.com/w/?token=abc",
        ):
            assert client.post(SUBSCRIBE, json=browser(address)).status_code == 204, address


def test_co_ux_09_another_person_cannot_remove_your_browser(admin_db: str) -> None:
    address = endpoint()
    with push_client() as ravi:
        assert ravi.post(SUBSCRIBE, json=browser(address)).status_code == 204
        with push_client() as meera:
            gone = meera.request("DELETE", SUBSCRIBE, json={"endpoint": address})
            assert gone.status_code == 204  # says nothing about whose address it is
            assert len(rows(admin_db, address)) == 1
            # The same address for another person is their own row.
            assert meera.post(SUBSCRIBE, json=browser(address)).status_code == 204
            assert len(rows(admin_db, address)) == 2
        assert ravi.request("DELETE", SUBSCRIBE, json={"endpoint": address}).status_code == 204
    left = rows(admin_db, address)
    assert len(left) == 1  # only Meera's


async def test_co_ux_09_a_teammate_never_sees_or_removes_your_browser(
    admin_db: str, app_pool: AsyncConnectionPool, team: tuple[str, str]
) -> None:
    asha, sam = team
    address = endpoint()
    with push_client(sam) as client:
        assert client.post(SUBSCRIBE, json=browser(address)).status_code == 204
    with push_client(asha) as client:
        client.request("DELETE", SUBSCRIBE, json={"endpoint": address})
        workspace_id, user_id = who(client)
    assert len(rows(admin_db, address)) == 1
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=workspace_id) as conn:
        cur = await conn.execute("SELECT count(*) FROM push_subscriptions")
        assert await cur.fetchone() == (0,)


class FakePushService:
    """Answers each push with the status given for its address (default 201) and keeps them."""

    def __init__(self, answers: dict[str, int | Exception] | None = None) -> None:
        self.answers = answers or {}
        self.seen: list[httpx2.Request] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append(request)
        answer = self.answers.get(str(request.url), 201)
        if isinstance(answer, Exception):
            raise answer
        return httpx2.Response(answer)


def sender(app_pool: AsyncConnectionPool, fake: FakePushService) -> service.PushToPerson:
    vapid = service.load_vapid(Settings(**ON))
    assert vapid is not None
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(fake.handle))
    return service.make_sender(app_pool, http, vapid)


def check_vapid(request: httpx2.Request) -> dict[str, Any]:
    """The VAPID token is signed by our private key, for this push service; -> its claims."""
    scheme, _, rest = request.headers["authorization"].partition(" ")
    parts = dict(p.strip().split("=", 1) for p in rest.split(","))
    head, body, signature = parts["t"].split(".")
    assert (scheme, parts["k"]) == ("vapid", PUBLIC)
    raw = base64.urlsafe_b64decode(signature + "==")
    public = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), base64.urlsafe_b64decode(PUBLIC + "==")
    )
    public.verify(
        encode_dss_signature(int.from_bytes(raw[:32]), int.from_bytes(raw[32:])),
        f"{head}.{body}".encode(),
        ec.ECDSA(hashes.SHA256()),
    )
    assert json.loads(base64.urlsafe_b64decode(head + "==")) == {"typ": "JWT", "alg": "ES256"}
    return dict(json.loads(base64.urlsafe_b64decode(body + "==")))


async def test_co_ux_09_sends_an_empty_signed_push_to_each_browser(
    admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    phone, laptop = endpoint(), endpoint()
    with push_client() as client:
        for address in (phone, laptop):
            assert client.post(SUBSCRIBE, json=browser(address)).status_code == 204
        workspace_id, user_id = who(client)
    fake = FakePushService()
    reached = await sender(app_pool, fake)(workspace_id, user_id)
    assert reached == 2
    assert sorted(str(r.url) for r in fake.seen) == sorted([phone, laptop])
    for request in fake.seen:
        assert request.method == "POST"
        assert request.content == b""  # no message: nothing to read on a lock screen
        assert int(request.headers["ttl"]) > 0
        claims = check_vapid(request)
        assert claims["aud"] == "https://fcm.googleapis.com"
        assert claims["sub"] == SUBJECT
        assert time.time() < claims["exp"] <= time.time() + 24 * 3600
    assert all(r["last_ok_at"] is not None for r in rows(admin_db, phone) + rows(admin_db, laptop))


async def test_co_ux_09_at_most_one_push_a_day(
    admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    with push_client() as client:
        assert client.post(SUBSCRIBE, json=browser(endpoint())).status_code == 204
        workspace_id, user_id = who(client)
    fake = FakePushService()
    push = sender(app_pool, fake)
    assert await push(workspace_id, user_id) == 1
    assert await push(workspace_id, user_id) == 0
    assert len(fake.seen) == 1


async def test_co_ux_09_gone_browsers_are_forgotten_and_failures_counted(
    admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    gone, missing, broken, offline = endpoint(), endpoint(), endpoint(), endpoint()
    with push_client() as client:
        for address in (gone, missing, broken, offline):
            assert client.post(SUBSCRIBE, json=browser(address)).status_code == 204
        workspace_id, user_id = who(client)
    fake = FakePushService(
        {gone: 410, missing: 404, broken: 500, offline: httpx2.ConnectError("no route")}
    )
    assert await sender(app_pool, fake)(workspace_id, user_id) == 0
    assert rows(admin_db, gone) == rows(admin_db, missing) == []
    assert [r["failed_count"] for r in rows(admin_db, broken) + rows(admin_db, offline)] == [1, 1]


async def test_co_ux_09_nobody_subscribed_sends_nothing(
    admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    with push_client() as client:
        workspace_id, user_id = who(client)
    fake = FakePushService()
    assert await sender(app_pool, fake)(workspace_id, user_id) == 0
    assert fake.seen == []


async def test_co_ux_09_only_a_fast_lane_digest_pushes(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    pushed: list[tuple[UUID, UUID]] = []

    async def push(workspace_id: UUID, user_id: UUID) -> int:
        pushed.append((workspace_id, user_id))
        return 1

    people = {}
    for fast in (True, False):
        with push_client() as client:
            marker = "zq" + uuid7().hex[-10:]
            made = client.post(
                "/api/v1/saved-searches",
                json={"name": "Data", "filters": {"q": marker}, "notify": True, "fast_lane": fast},
            )
            assert made.status_code == 201, made.text
            people[fast] = who(client)
        await seed_with(ingest_pool, marker)
    for _, user_id in people.values():
        await send_digests_for(user_id, app_pool, queue_pool, push)
    assert pushed == [people[True]]


async def test_co_ux_09_a_broken_push_never_loses_the_digest_email(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    async def broken_push(workspace_id: UUID, user_id: UUID) -> int:
        raise RuntimeError("the push service is down")

    with push_client() as client:
        marker = "zq" + uuid7().hex[-10:]
        made = client.post(
            "/api/v1/saved-searches",
            json={"name": "Data", "filters": {"q": marker}, "notify": True, "fast_lane": True},
        )
        assert made.status_code == 201, made.text
        _, user_id = who(client)
    await seed_with(ingest_pool, marker)
    sent = await send_digests_for(user_id, app_pool, queue_pool, broken_push)
    assert len(sent) == 1
    assert "Data: 3 new" in sent[0].body
