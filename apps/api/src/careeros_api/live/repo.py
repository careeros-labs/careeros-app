"""SQL for live events. publish runs as careeros_app in the writer's own transaction; the
relay's two functions run as careeros_relay."""

from datetime import timedelta
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

# The API processes LISTEN on it (service.Hub).
CHANNEL = sql.Identifier("careeros_events")
KEEP = timedelta(days=7)
RELAY_BATCH = 1000


async def publish(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, kind: str, data: dict[str, Any]
) -> None:
    """Announces a change to the person's open pages. Ids, kinds and counts only: never sealed
    text, pay or company names.

    The bell (notify.service, GET /notifications) will publish its urgent items through here as
    ids and counts; pages then ask GET /notifications again, so the stream never becomes a second
    place the items come from.
    """
    await conn.execute(
        "INSERT INTO live_events (workspace_id, user_id, type, data) VALUES (%s, %s, %s, %s)",
        (workspace_id, user_id, kind, Jsonb(data)),
    )


async def newest(conn: AsyncConnection, user_id: UUID) -> int:
    cur = await conn.execute(
        "SELECT coalesce(max(seq), 0) FROM live_events WHERE user_id = %s AND seq IS NOT NULL",
        (user_id,),
    )
    row = await cur.fetchone()
    return int(row[0]) if row else 0


async def is_kept(conn: AsyncConnection, user_id: UUID, seq: int) -> bool:
    cur = await conn.execute(
        "SELECT 1 FROM live_events WHERE user_id = %s AND seq = %s", (user_id, seq)
    )
    return await cur.fetchone() is not None


async def count_after(conn: AsyncConnection, user_id: UUID, seq: int, cap: int) -> int:
    """How many came after seq, counting no further than cap."""
    cur = await conn.execute(
        "SELECT count(*) FROM (SELECT 1 FROM live_events WHERE user_id = %s AND seq > %s"
        " LIMIT %s) AS missed",
        (user_id, seq, cap),
    )
    row = await cur.fetchone()
    return int(row[0]) if row else 0


async def after(conn: AsyncConnection, user_id: UUID, seq: int, limit: int) -> list[dict[str, Any]]:
    """Numbered events after seq, oldest first. Rows the relay has not numbered never show."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT seq, type, data, created_at FROM live_events"
            " WHERE user_id = %s AND seq > %s ORDER BY seq LIMIT %s",
            (user_id, seq, limit),
        )
        return await cur.fetchall()


async def number_new(conn: AsyncConnection) -> int:
    """Gives committed rows the next seq numbers, then wakes the API processes (one NOTIFY, no
    payload, sent at commit). The lock makes batches run one after another even if two relays
    overlap, so a later commit always gets a bigger seq."""
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext('live_events_relay'))")
        cur = await conn.execute(
            "UPDATE live_events SET seq = nextval('live_events_seq') WHERE id IN ("
            " SELECT id FROM live_events WHERE seq IS NULL ORDER BY id LIMIT %s FOR UPDATE)",
            (RELAY_BATCH,),
        )
        if cur.rowcount:
            await conn.execute(sql.SQL("NOTIFY {}").format(CHANNEL))
    return cur.rowcount


async def forget_old(conn: AsyncConnection) -> int:
    async with conn.transaction():
        cur = await conn.execute("DELETE FROM live_events WHERE created_at < now() - %s", (KEEP,))
    return cur.rowcount
