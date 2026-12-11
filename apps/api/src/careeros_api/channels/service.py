"""Channel shares for one person: measured answers per channel, the plan in force, a suggestion
that changes nothing until approved, and the approved history. Read-only on applications."""

from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.channels import plan
from careeros_api.channels.schemas import ChannelRow, ChannelsOut, PlanIn, PlanOut
from careeros_api.identity import Principal
from careeros_api.insights import repo as insights_repo
from careeros_api.insights.service import rate_of
from careeros_api.platform.db import scoped_tx

HISTORY = 10


async def _counts(
    conn: AsyncConnection, workspace_id: Any, since: datetime
) -> dict[str, list[int]]:
    """Sent and answered per channel, by the insights rule (one rule for every panel)."""
    rows = await insights_repo.applications(conn, workspace_id, since)
    return await channel_counts(conn, workspace_id, rows, since)


async def channel_counts(
    conn: AsyncConnection, workspace_id: Any, rows: list[dict[str, Any]], since: datetime
) -> dict[str, list[int]]:
    """[sent, answered] per channel for the applications in `rows` sent since `since`."""
    rows = [row for row in rows if row["sent"] is not None and row["sent"] >= since]
    cur = await conn.execute(
        "SELECT DISTINCT job_id FROM mail_job_sources WHERE workspace_id = %s"
        " AND kind = 'vendor_requirement' AND job_id = ANY(%s)",
        (workspace_id, [row["job_id"] for row in rows]),
    )
    from_vendor_mail = {found[0] for found in await cur.fetchall()}
    counts: dict[str, list[int]] = {c: [0, 0] for c in plan.CHANNELS}
    for row in rows:
        mail, kind = row["job_id"] in from_vendor_mail, row["poster_kind"]
        channel = plan.channel_of(vendor_mail=mail, poster_kind=kind)
        counts[channel][0] += 1
        counts[channel][1] += row["replied"]
    return counts


async def _history(conn: AsyncConnection, who: Principal) -> list[PlanOut]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT shares, approved_at FROM channel_plans WHERE workspace_id = %s AND user_id = %s"
            " ORDER BY approved_at DESC, id DESC LIMIT %s",
            (who.workspace_id, who.user_id, HISTORY),
        )
        return [PlanOut(**row) for row in await cur.fetchall()]


async def channels(pool: AsyncConnectionPool, who: Principal) -> ChannelsOut:
    days = plan.rules()["window_days"]
    since = datetime.now(UTC) - timedelta(days=days)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        counts = await _counts(conn, who.workspace_id, since)
        history = await _history(conn, who)
    now = history[0] if history else PlanOut(shares=dict(plan.rules()["default"]), approved_at=None)
    # A channel added after a plan was approved starts at 0 in it.
    shares: dict[str, int] = {c: now.shares.get(c, 0) for c in plan.CHANNELS}
    suggestion, why = plan.suggest(shares, {c: (n, a) for c, (n, a) in counts.items()})
    rows = [
        ChannelRow(
            channel=c,
            label=plan.LABELS[c],
            applications=counts[c][0],
            answers=counts[c][1],
            rate=rate_of(counts[c][1], counts[c][0], mature=False),
        )
        for c in plan.CHANNELS
    ]
    return ChannelsOut(
        window_days=days,
        rows=rows,
        plan=PlanOut(shares=shares, approved_at=now.approved_at),
        suggestion=suggestion,
        why=why,
        history=history,
    )


async def approve(pool: AsyncConnectionPool, who: Principal, body: PlanIn) -> PlanOut:
    """Only the person's click saves a split; every approval is kept."""
    shares: dict[str, int] = {c: body.shares[c] for c in plan.CHANNELS}
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "INSERT INTO channel_plans (workspace_id, user_id, shares) VALUES (%s, %s, %s)"
            " RETURNING approved_at",
            (who.workspace_id, who.user_id, Jsonb(shares)),
        )
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("the new plan row was not returned")
    return PlanOut(shares=shares, approved_at=row[0])


async def export_plans(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    """Every approved split, oldest first, for "Download everything"."""
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT shares, approved_at FROM channel_plans"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY approved_at, id",
            (who.workspace_id, who.user_id),
        )
        return [PlanOut(**row).model_dump(mode="json") for row in await cur.fetchall()]
