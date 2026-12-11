"""The daily digest (careeros-architecture research/notes/strategy/autopilot.md:206): once a day,
after the person's own digest time, one digest of what waits for a decision, made from the same
lists as Today. Its title says the cost ("4 decisions · about 3 min"). In the app only: nothing is
mailed or pushed, so nothing leaves without the person's click. Off until the person turns it on.
"""

import math
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import UnknownTimeZoneError
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import Handler
from careeros_api.today import service
from careeros_api.today.schemas import (
    DigestSettingsIn,
    DigestSettingsOut,
    TodayCounts,
    TodayDigestOut,
)

TASK_KIND = "today.digest"  # not alerts.digest: that one is the saved-search email
DEFAULT_TIME = "08:30"
# The book's example, "4 decisions · about 3 min", is about 45 seconds each: an estimate.
SECONDS_EACH = 45
# What waits for the person's decision; interviews are news, maybe_ghosted only a suggestion.
DECIDE = ("follow_ups_due", "new_matches", "saved_not_applied", "debriefs_due", "reviews_due")


def decisions(counts: TodayCounts, legal_due: bool) -> int:
    return sum(int(getattr(counts, name)) for name in DECIDE) + int(legal_due)


def title(n: int) -> str:
    if n == 0:
        return "Nothing to decide today"
    minutes = max(1, math.ceil(n * SECONDS_EACH / 60))
    return f"{n} {'decision' if n == 1 else 'decisions'} · about {minutes} min"


async def get_settings(pool: AsyncConnectionPool, who: Principal) -> DigestSettingsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT enabled, digest_time, time_zone FROM digest_settings"
            " WHERE workspace_id = %s AND user_id = %s",
            (who.workspace_id, who.user_id),
        )
        row = await cur.fetchone()
    if row is None:
        return DigestSettingsOut(on=False, time=DEFAULT_TIME, time_zone=None)
    return DigestSettingsOut(on=row[0], time=row[1].strftime("%H:%M"), time_zone=row[2])


async def put_settings(
    pool: AsyncConnectionPool, who: Principal, body: DigestSettingsIn
) -> DigestSettingsOut:
    at = time.fromisoformat(body.time)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        # The digest is made with the database's own zone list: refuse a zone it lacks, or the
        # digest would be skipped without a word.
        cur = await conn.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = %s)", (body.time_zone,)
        )
        known = await cur.fetchone()
        if not (known and known[0]):
            raise UnknownTimeZoneError
        await conn.execute(
            "INSERT INTO digest_settings (workspace_id, user_id, enabled, digest_time, time_zone)"
            " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (workspace_id, user_id) DO UPDATE SET"
            " enabled = EXCLUDED.enabled, digest_time = EXCLUDED.digest_time,"
            " time_zone = EXCLUDED.time_zone, updated_at = now()",
            (who.workspace_id, who.user_id, body.on, at, body.time_zone),
        )
    return DigestSettingsOut(on=body.on, time=body.time, time_zone=body.time_zone)


async def every_digest(
    pool: AsyncConnectionPool, who: Principal, limit: int | None = None
) -> list[TodayDigestOut]:
    """The person's digests, newest first (the account export takes them all)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT local_date, title, decisions, counts, made_at FROM today_digests"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY local_date DESC LIMIT %s",
            (who.workspace_id, who.user_id, limit),
        )
        rows = await cur.fetchall()
    return [
        TodayDigestOut(
            local_date=local_date,
            title=text,
            decisions=n,
            counts=TodayCounts.model_validate(counts["counts"]),
            legal_due=counts["legal_due"],
            made_at=made_at,
        )
        for local_date, text, n, counts, made_at in rows
    ]


async def latest(pool: AsyncConnectionPool, who: Principal) -> TodayDigestOut | None:
    found = await every_digest(pool, who, limit=1)
    return found[0] if found else None


async def enqueue_due(queue_pool: AsyncConnectionPool) -> int:
    """One task per person whose digest time has passed today; the key holds their local day, so
    the queue's (kind, key) rule and the table's unique day stop a second one."""
    async with queue_pool.connection() as conn:
        cur = await conn.execute(
            "SELECT workspace_id, user_id, local_date FROM today_digests_due()"
        )
        queued = 0
        for workspace_id, user_id, local_date in await cur.fetchall():
            key = f"today.digest:{user_id}:{local_date.isoformat()}"
            task = NewTask(TASK_KIND, key, {}, workspace_id, user_id)
            queued += await queue.enqueue(conn, task) is not None
    return queued


def handlers(app_pool: AsyncConnectionPool, kek: Kek) -> dict[str, Handler]:
    async def make(task: Task) -> None:
        if task.workspace_id is None or task.user_id is None:
            return
        # A worker acts for the person; no session, so no session hash.
        who = Principal(user_id=task.user_id, workspace_id=task.workspace_id, session_hash=b"")
        settings = await get_settings(app_pool, who)
        if not settings.on or settings.time_zone is None:
            return
        day = datetime.now(UTC).astimezone(ZoneInfo(settings.time_zone)).date()
        today = await service.today(app_pool, kek, who, log_shown=False)
        legal_due = today.legal_reconfirm is not None
        n = decisions(today.counts, legal_due)
        counts = {"counts": today.counts.model_dump(), "legal_due": legal_due}
        async with scoped_tx(app_pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
            await conn.execute(
                "INSERT INTO today_digests (workspace_id, user_id, local_date, title, decisions,"
                " counts) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (user_id, local_date)"
                " DO NOTHING",
                (who.workspace_id, who.user_id, day, title(n), n, Jsonb(counts)),
            )

    return {TASK_KIND: make}
