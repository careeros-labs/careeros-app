"""Web push for the installed web app (book frontend/screens.md S32, architecture/data.md
`push_subscriptions`; CO-UX-09).

A push carries no message. The browser shows a plain "Open CareerOS" notice, so no job, company or
pay ever shows on a lock screen and nothing has to be encrypted for the push service. The browser's
keys (p256dh, auth) are still kept, sealed, in case a later push carries text. Each push is signed
with VAPID (RFC 8292): a short ES256 token naming the push service and our contact address.
"""

import base64
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID, uuid7

import httpx2
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, ConfigDict, Field

from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotConfiguredError, UrlNotAllowedError
from careeros_api.settings import Settings

# The push services of Chrome, Firefox, Safari/iPhone and Edge. The server posts to the stored
# address, so it must never be one of our own machines.
# shortcut: a new browser's push service is refused until its host is added here.
PUSH_HOSTS = frozenset({"fcm.googleapis.com", "updates.push.services.mozilla.com"})
PUSH_HOST_ENDINGS = (".push.apple.com", ".notify.windows.com")
# The book's promise: at most one urgent alert a day (CO-AUTO-09, screen S32).
ONE_PER = timedelta(days=1)
# How long a push service may hold a push for a phone that is off.
TTL_SECONDS = 12 * 3600
DEVICES = ("iPhone", "iPad", "Android", "Windows", "Mac", "Linux")

logger = logging.getLogger(__name__)
PushToPerson = Callable[[UUID, UUID], Awaitable[int]]


class PushKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: Annotated[str, Field(min_length=1, max_length=200)]
    auth: Annotated[str, Field(min_length=1, max_length=100)]


class PushSubscriptionIn(BaseModel):
    """The browser's PushSubscription: its push service address and its two keys."""

    model_config = ConfigDict(extra="forbid")
    endpoint: Annotated[str, Field(min_length=1, max_length=2000)]
    keys: PushKeys


class PushEndpointIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: Annotated[str, Field(min_length=1, max_length=2000)]


class PushConfigOut(BaseModel):
    vapid_public_key: str = Field(description="Empty = push is off on this server")


@dataclass(frozen=True)
class Vapid:
    public_key: str
    private_key: ec.EllipticCurvePrivateKey = field(repr=False)
    subject: str


def new_vapid_keys() -> tuple[str, str]:
    """(public, private), base64url, the form browsers and push libraries use."""
    key = ec.generate_private_key(ec.SECP256R1())
    return _public_of(key), _b64(key.private_numbers().private_value.to_bytes(32))


def load_vapid(settings: Settings) -> Vapid | None:
    """None = push is off. A pair that does not belong together stops the start, or every push
    would be refused without a word."""
    private = settings.vapid_private_key
    if not (settings.vapid_public_key and private and settings.vapid_subject):
        return None
    raw = base64.urlsafe_b64decode(private.get_secret_value() + "==")
    key = ec.derive_private_key(int.from_bytes(raw), ec.SECP256R1())
    if _public_of(key) != settings.vapid_public_key:
        raise RuntimeError("CAREEROS_VAPID_PUBLIC_KEY is not the pair of the private VAPID key.")
    return Vapid(settings.vapid_public_key, key, settings.vapid_subject)


def config(vapid: Vapid | None) -> PushConfigOut:
    return PushConfigOut(vapid_public_key=vapid.public_key if vapid else "")


async def subscribe(
    pool: AsyncConnectionPool,
    kek: Kek,
    vapid: Vapid | None,
    who: Principal,
    body: PushSubscriptionIn,
    user_agent: str,
) -> None:
    """The same browser again replaces its keys (one row per person and address)."""
    if vapid is None:
        raise NotConfiguredError
    if not _is_push_service(body.endpoint):
        raise UrlNotAllowedError
    device = next((d for d in DEVICES if d in user_agent), None)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)
        cur = await conn.execute(
            "SELECT id FROM push_subscriptions WHERE user_id = %s AND endpoint = %s",
            (who.user_id, body.endpoint),
        )
        found = await cur.fetchone()
        row_id = found[0] if found else uuid7()

        def seal(column: str, text: str) -> bytes:
            where = crypto.bound_to(
                "push_subscriptions", column, who.workspace_id, who.user_id, row_id
            )
            return crypto.seal(dek, text.encode(), where)

        # Sealed for row_id: when a second tab inserted first, its row (and keys) stand.
        await conn.execute(
            "INSERT INTO push_subscriptions"
            " (id, workspace_id, user_id, endpoint, p256dh_enc, auth_enc, user_agent_label)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (user_id, endpoint) DO UPDATE SET p256dh_enc = EXCLUDED.p256dh_enc,"
            " auth_enc = EXCLUDED.auth_enc, user_agent_label = EXCLUDED.user_agent_label,"
            " failed_count = 0 WHERE push_subscriptions.id = EXCLUDED.id",
            (
                row_id,
                who.workspace_id,
                who.user_id,
                body.endpoint,
                seal("p256dh_enc", body.keys.p256dh),
                seal("auth_enc", body.keys.auth),
                device,
            ),
        )


async def unsubscribe(pool: AsyncConnectionPool, who: Principal, endpoint: str) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await conn.execute(
            "DELETE FROM push_subscriptions"
            " WHERE workspace_id = %s AND user_id = %s AND endpoint = %s",
            (who.workspace_id, who.user_id, endpoint),
        )


def make_sender(pool: AsyncConnectionPool, http: httpx2.AsyncClient, vapid: Vapid) -> PushToPerson:
    """push(workspace_id, user_id) -> how many of the person's browsers took the push. At most one
    a day per person; nothing is sent while a transaction is open."""

    async def push(workspace_id: UUID, user_id: UUID) -> int:
        # When notification settings with quiet hours exist (the notifications branch), skip the
        # push inside the person's quiet hours here; the email digest still carries the news.
        async with scoped_tx(pool, user_id=user_id, workspace_id=workspace_id) as conn:
            cur = await conn.execute(
                "SELECT id, endpoint, last_ok_at > now() - %s FROM push_subscriptions"
                " WHERE workspace_id = %s AND user_id = %s",
                (ONE_PER, workspace_id, user_id),
            )
            browsers = await cur.fetchall()
        if any(recent for _, _, recent in browsers):
            return 0
        answers = [(row_id, await _post(http, vapid, url)) for row_id, url, _ in browsers]
        async with scoped_tx(pool, user_id=user_id, workspace_id=workspace_id) as conn:
            for row_id, status in answers:
                if status in (404, 410):  # the browser said no, or the address expired
                    await conn.execute("DELETE FROM push_subscriptions WHERE id = %s", (row_id,))
                elif status is not None and 200 <= status < 300:
                    await conn.execute(
                        "UPDATE push_subscriptions SET last_ok_at = now(), failed_count = 0"
                        " WHERE id = %s",
                        (row_id,),
                    )
                else:
                    logger.warning("push.failed", extra={"status": status, "row_id": str(row_id)})
                    await conn.execute(
                        "UPDATE push_subscriptions SET failed_count = failed_count + 1"
                        " WHERE id = %s",
                        (row_id,),
                    )
        return sum(1 for _, status in answers if status is not None and 200 <= status < 300)

    return push


def vapid_header(vapid: Vapid, endpoint: str) -> str:
    parts = urlsplit(endpoint)
    claims = {
        "aud": f"{parts.scheme}://{parts.netloc}",
        "exp": int(time.time()) + TTL_SECONDS,
        "sub": vapid.subject,
    }
    signing_input = ".".join(
        _b64(json.dumps(p, separators=(",", ":")).encode())
        for p in ({"typ": "JWT", "alg": "ES256"}, claims)
    )
    r, s = decode_dss_signature(
        vapid.private_key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256()))
    )
    token = f"{signing_input}.{_b64(r.to_bytes(32) + s.to_bytes(32))}"
    return f"vapid t={token}, k={vapid.public_key}"


async def _post(http: httpx2.AsyncClient, vapid: Vapid, endpoint: str) -> int | None:
    """The push service's status, or None when it could not be reached."""
    headers = {
        "Authorization": vapid_header(vapid, endpoint),
        "TTL": str(TTL_SECONDS),
        "Urgency": "high",
    }
    try:
        answer = await http.post(endpoint, headers=headers, content=b"")
    except httpx2.HTTPError:
        return None
    return answer.status_code


def _is_push_service(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ""
    return (
        parts.scheme == "https"
        and port in (None, 443)
        and not parts.username
        and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_ENDINGS))
    )


def _public_of(key: ec.EllipticCurvePrivateKey) -> str:
    return _b64(
        key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")
