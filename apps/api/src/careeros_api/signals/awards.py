"""Public contract-award signals: stored by the reader, listed for everyone. Never a job."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.signals.schemas import HiringSignalListOut, HiringSignalOut


@dataclass(frozen=True)
class Award:
    key: str
    company: str
    summary: str
    source_url: str
    amount_usd: Decimal | None
    awarded_on: date


async def store(ingest_pool: AsyncConnectionPool, awards: list[Award]) -> None:
    """Reading an award again updates its row, so a changed amount is never a second signal."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        for found in awards:
            await conn.execute(
                "INSERT INTO award_signals (award_key, company, summary, source_url, amount_usd,"
                " awarded_on) VALUES (%s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (award_key) DO UPDATE SET company = excluded.company,"
                " summary = excluded.summary, source_url = excluded.source_url,"
                " amount_usd = excluded.amount_usd, awarded_on = excluded.awarded_on,"
                " updated_at = now()",
                (
                    found.key,
                    found.company,
                    found.summary,
                    found.source_url,
                    found.amount_usd,
                    found.awarded_on,
                ),
            )


async def list_awards(
    pool: AsyncConnectionPool, who: Principal, limit: int, cursor: str | None
) -> HiringSignalListOut:
    """Newest award first. The cursor carries the award day as a midnight UTC time."""
    after = read_cursor(cursor) if cursor else None
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT id, company, summary, source_url, amount_usd, awarded_on, created_at"
            " FROM award_signals"
            " WHERE (%s::date IS NULL OR (awarded_on, id) < (%s, %s))"
            " ORDER BY awarded_on DESC, id DESC LIMIT %s",
            (
                after and after[0].date(),
                after and after[0].date(),
                after and after[1],
                limit + 1,
            ),
        )
        rows = await cur.fetchall()
    items = [_out(row) for row in rows[:limit]]
    last = rows[limit - 1] if len(rows) > limit else None
    return HiringSignalListOut(
        items=items,
        next_cursor=write_cursor(datetime.combine(last["awarded_on"], time(), UTC), last["id"])
        if last
        else None,
    )


def _out(row: dict[str, Any]) -> HiringSignalOut:
    amount = row["amount_usd"]
    return HiringSignalOut(
        id=row["id"],
        kind="award",
        company=row["company"],
        summary=row["summary"],
        source_url=row["source_url"],
        happened_on=row["awarded_on"],
        amount_usd=None if amount is None else f"{amount:.2f}",
        created_at=row["created_at"],
    )
