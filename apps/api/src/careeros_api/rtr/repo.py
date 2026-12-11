"""SQL for the RTR ledger. Runs as careeros_app; every query names the workspace."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

_COLUMNS = sql.SQL(
    "r.id, r.vendor, r.vendor_key, r.prime_vendor, r.end_client, r.end_client_key, r.title,"
    " r.job_id, r.mail_message_id, r.rate_per_hour, r.tax_term, r.signed_at, r.expires_on,"
    " r.blanket, r.created_at,"
    " r.user_id, r.request_mac, r.rtr_text_enc, r.notes_enc, r.override_reason_enc,"
    " j.requisition_id,"
    " CASE WHEN r.withdrawn_at IS NOT NULL THEN 'withdrawn'"
    " WHEN r.expires_on < current_date THEN 'expired' ELSE 'active' END AS status"
)
_FROM = sql.SQL("FROM rtr_records r LEFT JOIN jobs j ON j.id = r.job_id")
_STATUS = {
    "active": sql.SQL("r.withdrawn_at IS NULL AND r.expires_on >= current_date"),
    "expired": sql.SQL("r.withdrawn_at IS NULL AND r.expires_on < current_date"),
    "withdrawn": sql.SQL("r.withdrawn_at IS NOT NULL"),
}


async def lock_workspace(conn: AsyncConnection, workspace_id: UUID) -> None:
    """Two vendors logged at once must not both pass the conflict check."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('rtr_records:' || %s::text, 0))",
        (workspace_id,),
    )


async def job_requisition(conn: AsyncConnection, job_id: UUID) -> tuple[bool, UUID | None]:
    """(visible, requisition id). The foreign key ignores row-level security, so check the job is
    one this user may see."""
    cur = await conn.execute("SELECT requisition_id FROM jobs WHERE id = %s", (job_id,))
    row = await cur.fetchone()
    return (row is not None, row[0] if row else None)


async def _select(
    conn: AsyncConnection, where: sql.Composable, params: tuple[Any, ...], tail: str = ""
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("SELECT {} {} WHERE r.workspace_id = %s AND {} " + tail).format(
                _COLUMNS, _FROM, where
            ),
            params,
        )
        return await cur.fetchall()


async def get(conn: AsyncConnection, workspace_id: UUID, rtr_id: UUID) -> dict[str, Any] | None:
    rows = await _select(conn, sql.SQL("r.id = %s"), (workspace_id, rtr_id))
    return rows[0] if rows else None


async def by_key(conn: AsyncConnection, workspace_id: UUID, key: UUID) -> dict[str, Any] | None:
    rows = await _select(conn, sql.SQL("r.idempotency_key = %s"), (workspace_id, key))
    return rows[0] if rows else None


async def active(conn: AsyncConnection, workspace_id: UUID) -> list[dict[str, Any]]:
    return await _select(conn, _STATUS["active"], (workspace_id,), "ORDER BY r.signed_at, r.id")


async def list_page(
    conn: AsyncConnection,
    workspace_id: UUID,
    status: str | None,
    vendor_key: str | None,
    end_client_key: str | None,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[dict[str, Any]]:
    clauses: list[sql.Composable] = [sql.SQL("true")]
    params: list[Any] = [workspace_id]
    if status:
        clauses.append(_STATUS[status])
    for column, value in (("vendor_key", vendor_key), ("end_client_key", end_client_key)):
        if value is not None:
            clauses.append(sql.SQL("{} = %s").format(sql.Identifier("r", column)))
            params.append(value)
    if after:
        clauses.append(sql.SQL("(r.signed_at, r.id) < (%s, %s)"))
        params += list(after)
    params.append(limit)
    return await _select(
        conn,
        sql.SQL(" AND ").join(clauses),
        tuple(params),
        "ORDER BY r.signed_at DESC, r.id DESC LIMIT %s",
    )


async def insert(conn: AsyncConnection, row: dict[str, Any]) -> None:
    await conn.execute(
        "INSERT INTO rtr_records (id, workspace_id, user_id, idempotency_key, request_mac, job_id,"
        " mail_message_id,"
        " vendor, vendor_key, prime_vendor, end_client, end_client_key, title, rate_per_hour,"
        " tax_term, signed_at, expires_on, rtr_text_enc, blanket, notes_enc, override_reason_enc)"
        " VALUES (%(id)s, %(workspace_id)s, %(user_id)s, %(idempotency_key)s, %(request_mac)s,"
        " %(job_id)s, %(mail_message_id)s, %(vendor)s, %(vendor_key)s, %(prime_vendor)s,"
        " %(end_client)s,"
        " %(end_client_key)s, %(title)s, %(rate_per_hour)s, %(tax_term)s, %(signed_at)s,"
        " %(expires_on)s, %(rtr_text_enc)s, %(blanket)s, %(notes_enc)s, %(override_reason_enc)s)",
        row,
    )


async def update(
    conn: AsyncConnection, workspace_id: UUID, rtr_id: UUID, withdraw: bool, notes: bytes | None
) -> bool:
    """Withdrawing keeps the first withdrawal time; notes=None leaves the notes alone."""
    cur = await conn.execute(
        "UPDATE rtr_records SET notes_enc = coalesce(%s, notes_enc),"
        " withdrawn_at = CASE WHEN %s THEN coalesce(withdrawn_at, now()) ELSE withdrawn_at END"
        " WHERE workspace_id = %s AND id = %s",
        (notes, withdraw, workspace_id, rtr_id),
    )
    return cur.rowcount == 1
