"""CO-PROF-09 with CO-FND-04: who the person gave their submit card to. Each copy, print or save
for a named vendor is a `consents` row (no new table): grantee, which fields, when. The consent
record is append-only (CO-PRIV-01: the app may never change a row), so withdrawing adds a second
row that names the share it withdraws. After 14 days with no activity in CareerOS (no other session
used, no share, no "still looking" answer), sharing waits for that answer (LinkedIn likewise drops
a stale "Open to Work"); see still_looking_due."""

from datetime import timedelta
from typing import Any, cast
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.bench.schemas import CardField, ShareIn, ShareListOut, ShareOut
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError

QUIET = timedelta(days=14)
_SHARE = "data_kind = 'submit_card' AND purpose = 'vendor_submission'"
# The same rules with the table names the queries give: s = a share, w = its withdrawal. The
# consent log uses them too, so it offers a withdraw only where withdraw() accepts one.
SHARE_SQL = "s.data_kind = 'submit_card' AND s.purpose = 'vendor_submission'"
WITHDRAWN_SQL = (
    "w.user_id = s.user_id AND w.data_kind = 'submit_card'"
    " AND w.purpose = 'vendor_submission_withdrawn' AND w.scope = s.id::text"
)
_CHECK_IN = "grantee = 'careeros' AND data_kind = 'job_search' AND purpose = 'still_looking'"


class StillLookingError(AppError):
    status = 409
    code = "still_looking"
    message = (
        "It has been 14 days since you last shared your card. Tell CareerOS you are still"
        " looking before you share it again."
    )


# Kept in the same scope text after the fields, so the CardField list stays as it was.
CURRENT_JOB = ";current_job"


def _out(row: Any) -> ShareOut:
    how, _, fields = row[2].partition(":")
    fields, current, _ = fields.partition(CURRENT_JOB)
    return ShareOut(
        id=row[0],
        grantee=row[1],
        how=how,
        fields=cast(list[CardField], fields.split(",")),
        shows_current_job=bool(current),
        shared_at=row[3],
        withdrawn_at=row[4],
    )


async def still_looking_due(conn: AsyncConnection, who: Principal) -> bool:
    """CO-PROF-09: 14 days with no activity before this visit. Every request moves this session's
    last_seen_at to now, so this session counts from when it started; a session idles out after
    14 days (identity IDLE), so someone back after 14+ days is in a new one. Activity is any other
    session's last use, a card share or a "still looking" answer. Nobody new is ever asked.
    While due, the card waits and auto-apply prepares nothing new."""
    cur = await conn.execute(
        "SELECT coalesce((SELECT created_at FROM sessions WHERE id = %s), now()),"  # noqa: S608
        " (SELECT max(last_seen_at) FROM sessions WHERE user_id = %s AND id <> %s),"
        " (SELECT max(granted_at) FROM consents WHERE user_id = %s"
        f" AND (({_SHARE}) OR ({_CHECK_IN})))",
        (who.session_hash, who.user_id, who.session_hash, who.user_id),
    )
    row = await cur.fetchone()
    if row is None:
        return False
    started, other_sessions, card = row
    last = max((t for t in (other_sessions, card) if t is not None), default=None)
    return last is not None and last < started - QUIET


async def shares(pool: AsyncConnectionPool, who: Principal) -> ShareListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT s.id, s.grantee, s.scope, s.granted_at, (SELECT min(w.granted_at)"  # noqa: S608
            f" FROM consents w WHERE {WITHDRAWN_SQL}) FROM consents s"
            f" WHERE s.user_id = %s AND s.workspace_id = %s AND {SHARE_SQL}"
            " ORDER BY s.granted_at DESC, s.id DESC",
            (who.user_id, who.workspace_id),
        )
        items = [_out(row) for row in await cur.fetchall()]
        return ShareListOut(items=items, still_looking_needed=await still_looking_due(conn, who))


async def share(pool: AsyncConnectionPool, who: Principal, body: ShareIn) -> ShareOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if await still_looking_due(conn, who):
            raise StillLookingError
        cur = await conn.execute(
            "INSERT INTO consents (workspace_id, user_id, grantee, data_kind, purpose, scope,"
            " channel) VALUES (%s, %s, %s, 'submit_card', 'vendor_submission', %s, 'web')"
            " RETURNING id, grantee, scope, granted_at, NULL",
            (
                who.workspace_id,
                who.user_id,
                body.grantee,
                f"{body.how}:{','.join(body.fields)}"
                + (CURRENT_JOB if body.shows_current_job else ""),
            ),
        )
        return _out(await cur.fetchone())


async def withdraw(pool: AsyncConnectionPool, who: Principal, share_id: UUID) -> ShareOut:
    """Only an open share of the submit card; a new row says it is withdrawn."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        # Two withdrawals at once would add two rows; the lock makes the second one see the first.
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended('card_share:' || %s::text, 0))",
            (share_id,),
        )
        cur = await conn.execute(
            "SELECT s.id, s.grantee, s.scope, s.granted_at FROM consents s"  # noqa: S608
            f" WHERE s.id = %s AND s.user_id = %s AND s.workspace_id = %s AND {SHARE_SQL}"
            f" AND NOT EXISTS (SELECT 1 FROM consents w WHERE {WITHDRAWN_SQL})",
            (share_id, who.user_id, who.workspace_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise NotFoundError
        cur = await conn.execute(
            "INSERT INTO consents (workspace_id, user_id, grantee, data_kind, purpose, scope,"
            " channel) VALUES (%s, %s, %s, 'submit_card', 'vendor_submission_withdrawn', %s,"
            " 'web') RETURNING granted_at",
            (who.workspace_id, who.user_id, row[1], str(share_id)),
        )
        withdrawn = await cur.fetchone()
    return _out((*row, withdrawn[0] if withdrawn else None))


async def still_looking(pool: AsyncConnectionPool, who: Principal) -> ShareListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await conn.execute(
            "INSERT INTO consents (workspace_id, user_id, grantee, data_kind, purpose, channel)"
            " VALUES (%s, %s, 'careeros', 'job_search', 'still_looking', 'web')",
            (who.workspace_id, who.user_id),
        )
    return await shares(pool, who)
