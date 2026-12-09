"""The legal log: who did what, when and from where, so we can answer a regulator or look into a
breach. It holds no content: IDs, an action name, a result, the request id and the caller's IP
address sealed with its own key (CAREEROS_LEGAL_LOG_KEY), never with a person's data key, so
shredding a person leaves the record readable. Rows outlive the account and are removed after 365
days (sweep). The app may only add rows; only the founders' export command reads them.

A middleware remembers each request, so a service records an action with one call and no request
argument. A row that cannot be written never stops the action: the person's sign-in or export
goes on, and the failure is logged as `legal_log.write_failed` with the action name, for alerts.

Example: Ravi signs in from 203.0.113.7 -> one row (auth.sign_in, ok, Ravi's user and workspace
IDs, the sealed address, req_...). His email, name and session cookie are never in it.
"""

import base64
import binascii
import hmac
import logging
import secrets
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid7

import psycopg
from fastapi import FastAPI, Request
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from starlette.types import ASGIApp, Receive, Scope, Send

from careeros_api.platform import crypto, limits
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import request_id_of
from careeros_api.settings import Settings

type Result = Literal["ok", "denied", "error"]
type ActorKind = Literal["user", "system", "agent", "support", "staff"]
# The longest IPv6 text form; anything longer is not an address and is cut.
MAX_IP = 45
EXPORT_COLUMNS = (
    "id",
    "at",
    "actor_kind",
    "actor_id",
    "workspace_id",
    "action",
    "object_type",
    "object_id",
    "result",
    "ip",
    "request_id",
)

logger = logging.getLogger(__name__)
_request: ContextVar[Request | None] = ContextVar("legal_log_request", default=None)


def load_key(settings: Settings) -> bytes:
    """Required outside dev. Dev without one gets a random key per process (its IPs then stop
    opening after a restart; dev data is fictional). Never the master key: shredding must not
    reach the legal record, and one leaked key must not open both."""
    if settings.legal_log_key is None:
        if settings.env == "dev":
            return secrets.token_bytes(32)
        raise RuntimeError(
            f"Set CAREEROS_LEGAL_LOG_KEY (32 random bytes, base64): {crypto.MAKE_ONE}"
        )
    try:
        key = base64.b64decode(settings.legal_log_key.get_secret_value(), validate=True)
    except binascii.Error:
        key = b""
    if len(key) != 32:
        raise RuntimeError("CAREEROS_LEGAL_LOG_KEY must be 32 random bytes in base64.")
    if settings.data_key is not None and hmac.compare_digest(key, crypto.load_kek(settings).key):
        raise RuntimeError("CAREEROS_LEGAL_LOG_KEY must differ from CAREEROS_DATA_KEY.")
    return key


def ip_ad(row_id: UUID) -> bytes:
    """Associated data: a sealed address opens only in its own row."""
    return f"careeros|legal_log.ip_enc|{row_id}".encode()


class _RememberRequest:
    """Pure ASGI, so the request is visible to the endpoint, its services and error handlers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = _request.set(Request(scope))
        try:
            await self.app(scope, receive, send)
        finally:
            _request.reset(token)


def install(app: FastAPI) -> None:
    app.add_middleware(_RememberRequest)


async def record(
    action: str,
    result: Result,
    *,
    actor_id: UUID | None = None,
    workspace_id: UUID | None = None,
    object_type: str | None = None,
    object_id: UUID | None = None,
    actor_kind: ActorKind = "user",
) -> None:
    """One row for the current request. Call it after the action's own transaction has ended."""
    request = _request.get()
    if request is None:
        # A worker writes its rows with record_in(), inside its own transaction.
        logger.warning("legal_log.no_request", extra={"action": action})
        return
    row_id = uuid7()
    ip = limits.client_ip(request)[:MAX_IP]
    row = {
        "id": row_id,
        "actor_kind": actor_kind,
        "actor_id": actor_id,
        "workspace_id": workspace_id,
        "action": action,
        "object_type": object_type,
        "object_id": object_id,
        "result": result,
        "ip_enc": crypto.seal(request.app.state.legal_key, ip.encode(), ip_ad(row_id)),
        "request_id": request_id_of(request),
    }
    try:
        await _insert(request.app.state.pool, row)
    except (psycopg.Error, OSError) as exc:
        logger.warning(
            "legal_log.write_failed", extra={"action": action, "error": type(exc).__name__}
        )


async def record_in(
    conn: AsyncConnection,
    action: str,
    result: Result,
    *,
    actor_id: UUID,
    workspace_id: UUID,
    object_type: str,
    object_id: UUID,
) -> None:
    """One row written by a background worker in its own open transaction, so the row and the
    action it records are kept or undone together. No request: no IP address, no request id."""
    row = {
        "id": uuid7(),
        "actor_kind": "system",
        "actor_id": actor_id,
        "workspace_id": workspace_id,
        "action": action,
        "object_type": object_type,
        "object_id": object_id,
        "result": result,
        "ip_enc": None,
        "request_id": None,
    }
    await _write(conn, row)


async def _insert(pool: AsyncConnectionPool, row: dict[str, Any]) -> None:
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        await _write(conn, row)


async def _write(conn: AsyncConnection, row: dict[str, Any]) -> None:
    await conn.execute(
        "INSERT INTO legal.legal_log (id, actor_kind, actor_id, workspace_id, action,"
        " object_type, object_id, result, ip_enc, request_id) VALUES (%(id)s, %(actor_kind)s,"
        " %(actor_id)s, %(workspace_id)s, %(action)s, %(object_type)s, %(object_id)s,"
        " %(result)s, %(ip_enc)s, %(request_id)s)",
        row,
    )


async def sweep(conn: AsyncConnection) -> int:
    """Removes up to 1000 rows older than 365 days (the scheduler calls it every few seconds)."""
    cur = await conn.execute("SELECT legal.legal_log_sweep()")
    found = await cur.fetchone()
    return int(found[0]) if found else 0


async def export(
    conn: AsyncConnection, key: bytes, since: datetime, until: datetime
) -> list[dict[str, Any]]:
    """Rows of [since, until) with the address opened; conn must be acting as careeros_owner.
    The export itself is written to the log first (admin.read)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM legal.legal_log_export(%s, %s)", (since, until))
        rows = await cur.fetchall()
    for row in rows:
        sealed = row.pop("ip_enc")
        row["ip"] = _open_ip(key, sealed, row["id"])
    return rows


def _open_ip(key: bytes, sealed: bytes | None, row_id: UUID) -> str | None:
    if sealed is None:
        return None
    try:
        return crypto.unseal(key, sealed, ip_ad(row_id)).decode()
    except crypto.UnreadableError:
        return "unreadable"
