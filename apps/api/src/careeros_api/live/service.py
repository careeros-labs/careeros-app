"""Live events for one person's open pages: first what a reconnecting page missed, then each new
event as the relay's NOTIFY wakes this process. Every read runs in the person's own scope, so
row-level security keeps everybody else's events out, a teammate's too.

Example: Ravi's tailoring ends -> the worker writes task.done {task_id, state} -> the relay numbers
it (seq 42) and notifies -> Ravi's open tab gets `id: 42` with that message and asks getTask again.
"""

import asyncio
import logging
from collections import Counter
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, contextmanager
from datetime import UTC, datetime
from time import monotonic
from typing import Any
from uuid import UUID

import anyio
import psycopg
from psycopg import AsyncConnection, sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal, session_is_live
from careeros_api.live import repo
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import RateLimitedError

STREAMS_PER_PERSON = 5
MAX_REPLAY = 500
# A quiet stream gets a ping this often (old proxies cut silent answers; Cloudflare after 100 s),
# and reads again and checks the sign-in, even with no wake-up (a lost NOTIFY, a sign-out).
PING_EVERY = 15.0
LISTEN_AGAIN_AFTER = 5.0

Message = dict[str, Any]
log = logging.getLogger(__name__)


class Hub:
    """One per API process: one LISTEN connection wakes every stream open here, and the count of
    open streams per person.

    shortcut: each open stream runs its own small read on every wake-up, and the cap counts this
    process only; with many people or several API processes, read once for all and count in the
    database.
    """

    def __init__(self) -> None:
        self.listening = asyncio.Event()
        self._wake = asyncio.Event()
        self._open: Counter[UUID] = Counter()

    def woken(self) -> asyncio.Event:
        """Take it before reading, so a wake-up during the read is not missed."""
        return self._wake

    def wake(self) -> None:
        self._wake.set()
        self._wake = asyncio.Event()

    @contextmanager
    def slot(self, user_id: UUID) -> Iterator[None]:
        if self._open[user_id] >= STREAMS_PER_PERSON:
            raise RateLimitedError(headers={"Retry-After": str(int(PING_EVERY))})
        self._open[user_id] += 1
        try:
            yield
        finally:
            self._open[user_id] -= 1
            if not self._open[user_id]:
                del self._open[user_id]

    async def listen(self, conninfo: str) -> None:
        """Runs for the life of the process. A direct connection: LISTEN needs a session that
        stays, which a transaction-pooling proxy would not give."""
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(conninfo, autocommit=True) as conn:
                    await conn.execute(sql.SQL("LISTEN {}").format(repo.CHANNEL))
                    self.listening.set()
                    self.wake()  # events may have come while nobody listened
                    async for _ in conn.notifies():
                        self.wake()
            except (psycopg.Error, OSError) as exc:  # e.g. the database restarts; listen again
                log.warning("live.listen_lost", extra={"error": type(exc).__name__})
            await anyio.sleep(LISTEN_AGAIN_AFTER)


async def stream(
    pool: AsyncConnectionPool, hub: Hub, who: Principal, last: int | None
) -> AsyncIterator[tuple[int, Message | None] | None]:
    """(stream position, message), or None when it is time for a ping. The first item only sets
    the position, unless the page is too far behind: then it is stream.reset and the page reloads
    what it shows. Ends when the session ends."""
    position, reset = await _start(pool, who, last)
    yield position, (_message("stream.reset", {"reason": "too_far_behind"}) if reset else None)
    sent = checked = monotonic()
    while True:
        woken = hub.woken()
        async with _tx(pool, who) as conn:
            rows = await repo.after(conn, who.user_id, position, MAX_REPLAY)
        for row in rows:
            position = row["seq"]
            yield position, _message(row["type"], row["data"], row["created_at"])
            sent = monotonic()
        if len(rows) == MAX_REPLAY:
            continue
        with anyio.move_on_after(PING_EVERY):
            await woken.wait()
        if monotonic() - sent >= PING_EVERY:
            yield None
            sent = monotonic()
        if monotonic() - checked >= PING_EVERY:
            if not await session_is_live(pool, who):
                return
            checked = monotonic()


async def _start(pool: AsyncConnectionPool, who: Principal, last: int | None) -> tuple[int, bool]:
    """Where the stream starts, and whether the page must reload instead of catching up."""
    async with _tx(pool, who) as conn:
        newest = await repo.newest(conn, who.user_id)
        if last is None or last == newest:
            return newest, False
        # Every id a page holds is one of its person's events (or 0 for none yet); one that is
        # gone was forgotten after 7 days, or was never theirs.
        lost = last > newest or (last > 0 and not await repo.is_kept(conn, who.user_id, last))
        missed = await repo.count_after(conn, who.user_id, last, MAX_REPLAY + 1)
    if lost or missed > MAX_REPLAY:
        return newest, True
    return last, False


def _message(kind: str, data: dict[str, Any], at: datetime | None = None) -> Message:
    return {"type": kind, "at": at or datetime.now(UTC), "data": data}


def _tx(pool: AsyncConnectionPool, who: Principal) -> AbstractAsyncContextManager[AsyncConnection]:
    return scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id)
