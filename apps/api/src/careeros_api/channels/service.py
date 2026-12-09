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
from careeros_api.followups.repo import REPLY_EVENT, REPLY_STAGES
from careeros_api.identity import Principal
from careeros_api.insights.service import rate_of
from careeros_api.platform.db import scoped_tx

HISTORY = 10
NOT_SENT = ["saved", "withdrawn"]
# sent: when it was applied for (like insights). A reply is the follow-ups rule.
_SENT = """
SELECT f.facts->'poster_kind'->>'value' AS poster_kind,
  EXISTS (SELECT 1 FROM mail_job_sources m WHERE m.workspace_id = a.workspace_id
    AND m.job_id = a.job_id AND m.kind = 'vendor_requirement') AS vendor_mail,
  (a.stage = ANY(%(reply)s) OR t.replied) AS answered
FROM applications a
JOIN LATERAL (
  SELECT least(a.applied_at, min(e.at) FILTER (WHERE e.to_stage <> ALL(%(not_sent)s))) AS sent,
    coalesce(bool_or({reply_event}), false) AS replied
  FROM application_events e
  WHERE e.workspace_id = a.workspace_id AND e.application_id = a.id
) t ON true
LEFT JOIN job_facts f ON f.job_id = a.job_id
WHERE a.workspace_id = %(ws)s AND t.sent >= %(since)s
""".replace("{reply_event}", REPLY_EVENT)


async def _counts(
    conn: AsyncConnection, workspace_id: Any, since: datetime
) -> dict[str, list[int]]:
    counts: dict[str, list[int]] = {c: [0, 0] for c in plan.CHANNELS}
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _SENT,
            {
                "ws": workspace_id,
                "since": since,
                "reply": list(REPLY_STAGES),
                "not_sent": NOT_SENT,
            },
        )
        for row in await cur.fetchall():
            channel = plan.channel_of(
                vendor_mail=row["vendor_mail"], poster_kind=row["poster_kind"]
            )
            counts[channel][0] += 1
            counts[channel][1] += bool(row["answered"])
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
