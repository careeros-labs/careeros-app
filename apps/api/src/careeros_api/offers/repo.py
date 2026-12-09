"""SQL for offer cards. Runs as careeros_app; every query names the workspace."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_COLUMNS = sql.SQL(
    "id, user_id, application_id, rtr_id, vendor_chain, end_client, rate_amount, rate_currency,"
    " tax_term, net_days, pay_when_paid, start_date, duration_months, reply_by, status, notes_enc,"
    " assumptions_snapshot, created_at,"
    # The contract an accepted offer became (one per offer), and until when Accept can be undone.
    " (SELECT c.id FROM contracts c WHERE c.workspace_id = offers.workspace_id"
    " AND c.offer_id = offers.id) AS contract_id,"
    " (SELECT c.undo_until FROM contracts c WHERE c.workspace_id = offers.workspace_id"
    " AND c.offer_id = offers.id) AS contract_undo_until"
)


async def owns(conn: AsyncConnection, workspace_id: UUID, table: str, row_id: UUID) -> bool:
    """A foreign key ignores row-level security, so check the linked row is this workspace's."""
    cur = await conn.execute(
        sql.SQL("SELECT 1 FROM {} WHERE workspace_id = %s AND id = %s").format(
            sql.Identifier(table)
        ),
        (workspace_id, row_id),
    )
    return await cur.fetchone() is not None


async def insert(conn: AsyncConnection, row: dict[str, Any]) -> None:
    await conn.execute(
        "INSERT INTO offers (id, workspace_id, user_id, application_id, rtr_id, vendor_chain,"
        " end_client, rate_amount, rate_currency, tax_term, net_days, pay_when_paid, start_date,"
        " duration_months, reply_by, notes_enc, assumptions_snapshot) VALUES (%(id)s,"
        " %(workspace_id)s, %(user_id)s, %(application_id)s, %(rtr_id)s, %(vendor_chain)s,"
        " %(end_client)s, %(rate_amount)s, %(rate_currency)s, %(tax_term)s, %(net_days)s,"
        " %(pay_when_paid)s, %(start_date)s, %(duration_months)s, %(reply_by)s, %(notes_enc)s,"
        " %(assumptions_snapshot)s)",
        row | {"assumptions_snapshot": Jsonb(row["assumptions_snapshot"])},
    )


async def select(
    conn: AsyncConnection, workspace_id: UUID, ids: list[UUID]
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("SELECT {} FROM offers WHERE workspace_id = %s AND id = ANY(%s)").format(
                _COLUMNS
            ),
            (workspace_id, ids),
        )
        return await cur.fetchall()


async def list_page(
    conn: AsyncConnection, workspace_id: UUID, after: tuple[datetime, UUID] | None, limit: int
) -> list[dict[str, Any]]:
    since = sql.SQL("AND (created_at, id) < (%s, %s)") if after else sql.SQL("")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT {} FROM offers WHERE workspace_id = %s {}"
                " ORDER BY created_at DESC, id DESC LIMIT %s"
            ).format(_COLUMNS, since),
            (workspace_id, *(after or ()), limit),
        )
        return await cur.fetchall()


async def update(
    conn: AsyncConnection, workspace_id: UUID, offer_id: UUID, values: dict[str, Any]
) -> bool:
    """values holds only the columns the user sent."""
    sets = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in values)
    cur = await conn.execute(
        sql.SQL("UPDATE offers SET {} WHERE workspace_id = %s AND id = %s").format(sets),
        (*values.values(), workspace_id, offer_id),
    )
    return cur.rowcount == 1


async def delete(conn: AsyncConnection, workspace_id: UUID, offer_id: UUID) -> bool:
    cur = await conn.execute(
        "DELETE FROM offers WHERE workspace_id = %s AND id = %s", (workspace_id, offer_id)
    )
    return cur.rowcount == 1
