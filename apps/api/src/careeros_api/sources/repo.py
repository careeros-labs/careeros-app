"""SQL for boards. Runs as careeros_ingest, except board_health (read-only, also careeros_app)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row


@dataclass(frozen=True)
class Board:
    id: UUID
    company_id: UUID
    reader: str
    url: str
    tier: str
    status: str
    fail_count: int
    backoff_until: datetime | None
    last_ok_at: datetime | None
    etag: str | None = None
    etag_at: datetime | None = None


@dataclass(frozen=True)
class BoardCounts:
    boards: int
    read: int
    waiting: int
    failing: int
    last_read_at: datetime | None


async def board_counts(conn: AsyncConnection) -> BoardCounts:
    """How far reading the boards we still read has got. One pass over boards, no jobs."""
    async with conn.cursor(row_factory=class_row(BoardCounts)) as cur:
        await cur.execute(
            "SELECT count(*) AS boards,"
            " count(*) FILTER (WHERE last_checked_at IS NOT NULL OR last_ok_at IS NOT NULL)"
            "  AS read,"
            " count(*) FILTER (WHERE last_checked_at IS NULL AND last_ok_at IS NULL) AS waiting,"
            " count(*) FILTER (WHERE fail_count > 0) AS failing,"
            " max(last_ok_at) AS last_read_at"
            " FROM boards WHERE status <> 'paused'"
        )
        row = await cur.fetchone()
    return row or BoardCounts(0, 0, 0, 0, None)


async def add_new_board(
    conn: AsyncConnection,
    company_id: UUID,
    reader: str,
    url: str,
    host: str,
    tier: str,
    status: str = "active",
) -> bool:
    """Only a board we do not have yet; a known (perhaps paused) board is left as it is."""
    cur = await conn.execute(
        "INSERT INTO boards (company_id, reader, url, host, tier, status)"
        " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (reader, url) DO NOTHING",
        (company_id, reader, url, host, tier, status),
    )
    return cur.rowcount == 1


async def pause_replaced(conn: AsyncConnection, company_id: UUID, reader: str, note: str) -> int:
    """Pauses the company's active boards of this reader (never deletes them); a paused board is
    left as it is, so a re-run changes nothing. Unlike other pauses, its jobs are NOT expired: this
    role cannot see who saved or applied to one, and a moved job must never read "Closed".
    shortcut: the old copies stay listed (as copies of the careers site's postings when
    requisition grouping joins them); expire the unfollowed ones once a narrow cross-person
    check exists."""
    cur = await conn.execute(
        "UPDATE boards SET status = 'paused', last_error = %s"
        " WHERE company_id = %s AND reader = %s AND status = 'active'",
        (note[:100], company_id, reader),
    )
    return cur.rowcount


async def board_pack(conn: AsyncConnection) -> list[dict[str, str]]:
    """Every board as {company, url, reader, tier, status}, in a stable order."""
    cur = await conn.execute(
        "SELECT c.name, b.url, b.reader, b.tier, b.status FROM boards b"
        " JOIN companies c ON c.id = b.company_id ORDER BY lower(c.name), b.url, b.reader"
    )
    return [
        {"company": name, "url": url, "reader": reader, "tier": tier, "status": status}
        for name, url, reader, tier, status in await cur.fetchall()
    ]


async def add_board(
    conn: AsyncConnection, company_id: UUID, reader: str, url: str, host: str, tier: str
) -> UUID:
    cur = await conn.execute(
        "INSERT INTO boards (company_id, reader, url, host, tier) VALUES (%s, %s, %s, %s, %s)"
        " ON CONFLICT (reader, url) DO UPDATE SET tier = EXCLUDED.tier, status = 'active',"
        " fail_count = 0, backoff_until = NULL, next_read_at = now()"
        " RETURNING id",
        (company_id, reader, url, host, tier),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("board upsert returned no row")
    id_: UUID = row[0]
    return id_


async def get_board(conn: AsyncConnection, board_id: UUID) -> Board | None:
    async with conn.cursor(row_factory=class_row(Board)) as cur:
        await cur.execute(
            "SELECT id, company_id, reader, url, tier, status, fail_count, backoff_until,"
            " last_ok_at, etag, etag_at FROM boards WHERE id = %s",
            (board_id,),
        )
        return await cur.fetchone()


async def make_all_due(conn: AsyncConnection) -> int:
    cur = await conn.execute(
        "UPDATE boards SET next_read_at = now() WHERE status = 'active' AND next_read_at > now()"
    )
    return cur.rowcount


async def due_boards(conn: AsyncConnection, limit: int) -> list[UUID]:
    cur = await conn.execute(
        "SELECT id FROM boards WHERE status = 'active' AND next_read_at <= now()"
        " AND (backoff_until IS NULL OR backoff_until <= now())"
        " ORDER BY next_read_at LIMIT %s",
        (limit,),
    )
    return [row[0] for row in await cur.fetchall()]


async def record_ok(
    conn: AsyncConnection, board_id: UUID, seen_at: datetime, every: timedelta
) -> None:
    await conn.execute(
        "UPDATE boards SET fail_count = 0, backoff_until = NULL, last_error = NULL,"
        " last_ok_at = %s, last_checked_at = %s, next_read_at = %s WHERE id = %s",
        (seen_at, seen_at, seen_at + every, board_id),
    )


async def pages_without_job(
    conn: AsyncConnection, board_id: UUID, checked_since: datetime
) -> frozenset[str]:
    """The board's pages that held no job when read at or after checked_since."""
    cur = await conn.execute(
        "SELECT url FROM board_pages_without_job WHERE board_id = %s AND checked_at >= %s",
        (board_id, checked_since),
    )
    return frozenset(row[0] for row in await cur.fetchall())


async def remember_pages_without_job(
    conn: AsyncConnection,
    board_id: UUID,
    urls: tuple[str, ...],
    now: datetime,
    forget_before: datetime,
) -> None:
    """Notes pages that held no job now, and drops notes too old to matter (pages that left the
    sitemap, or that hold a job by now)."""
    await conn.execute(
        "DELETE FROM board_pages_without_job WHERE board_id = %s AND checked_at < %s",
        (board_id, forget_before),
    )
    if urls:
        async with conn.cursor() as cur:
            await cur.executemany(
                "INSERT INTO board_pages_without_job (board_id, url, checked_at)"
                " VALUES (%s, %s, %s)"
                " ON CONFLICT (board_id, url) DO UPDATE SET checked_at = EXCLUDED.checked_at",
                [(board_id, url, now) for url in urls],
            )


async def keep_etag(
    conn: AsyncConnection, board_id: UUID, etag: str | None, read_at: datetime
) -> None:
    """The ETag of a full answer (None forgets the old one) and when that answer came."""
    await conn.execute(
        "UPDATE boards SET etag = %s, etag_at = %s WHERE id = %s",
        (etag, read_at if etag else None, board_id),
    )


async def record_failure(
    conn: AsyncConnection, board_id: UUID, code: str, wait: timedelta, pause_after: int
) -> None:
    await conn.execute(
        "UPDATE boards SET fail_count = fail_count + 1, last_error = %s, last_checked_at = now(),"
        " backoff_until = now() + %s, next_read_at = now() + %s,"
        " status = CASE WHEN fail_count + 1 >= %s THEN 'paused' ELSE status END"
        " WHERE id = %s",
        (code[:100], wait, wait, pause_after, board_id),
    )
    # A paused board is no longer checked, so its jobs must not look live in search.
    await conn.execute(
        "UPDATE jobs SET status = 'expired' WHERE board_id = %s AND status = 'active'"
        " AND EXISTS (SELECT 1 FROM boards WHERE id = %s AND status = 'paused')",
        (board_id, board_id),
    )


@dataclass(frozen=True)
class BoardHealth:
    id: UUID
    company: str
    reader: str
    url: str
    tier: Literal["hot", "normal", "cold"]
    status: str
    fail_count: int
    last_ok_at: datetime | None
    last_checked_at: datetime | None
    next_read_at: datetime
    last_error: str | None
    jobs: int
    jobs_today: int


_HEALTH = (
    "SELECT b.id, c.name AS company, b.reader, b.url, b.tier, b.status, b.fail_count,"
    " b.last_ok_at, b.last_checked_at, b.next_read_at, b.last_error,"
    " count(j.id) AS jobs,"
    " count(j.id) FILTER (WHERE j.first_seen_at > now() - interval '1 day') AS jobs_today"
    " FROM boards b JOIN companies c ON c.id = b.company_id"
    " LEFT JOIN jobs j ON j.board_id = b.id AND j.status = 'active'"
    " AND j.owner_workspace_id IS NULL"
)


async def board_health(conn: AsyncConnection) -> list[BoardHealth]:
    """Every board with its counts of active public jobs; ok, then failing, then paused.
    shortcut: one unpaged list; add a cursor past a few thousand boards."""
    async with conn.cursor(row_factory=class_row(BoardHealth)) as cur:
        await cur.execute(
            _HEALTH + " GROUP BY b.id, c.name"
            " ORDER BY CASE WHEN b.status = 'paused' THEN 2 WHEN b.fail_count > 0 THEN 1 ELSE 0"
            " END, lower(c.name), b.url"
        )
        return await cur.fetchall()


async def one_board_health(conn: AsyncConnection, board_id: UUID) -> BoardHealth | None:
    async with conn.cursor(row_factory=class_row(BoardHealth)) as cur:
        await cur.execute(_HEALTH + " WHERE b.id = %s GROUP BY b.id, c.name", (board_id,))
        return await cur.fetchone()


# The admin_* functions run as careeros_admin and refuse anyone whose users.role is not admin.
async def admin_only(conn: AsyncConnection) -> None:
    await conn.execute("SELECT admin_only()")


async def admin_add_board(
    conn: AsyncConnection, company: str, reader: str, url: str, host: str, tier: str
) -> tuple[UUID, bool]:
    cur = await conn.execute(
        "SELECT board_id, created FROM admin_board_add(%s, %s, %s, %s, %s)",
        (company, reader, url, host, tier),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("admin_board_add returned no row")
    return row[0], row[1]


async def admin_set_board(
    conn: AsyncConnection,
    board_id: UUID,
    status: str | None,
    tier: str | None,
    every: timedelta | None,
) -> bool:
    cur = await conn.execute(
        "SELECT admin_board_set(%s, %s, %s, %s)", (board_id, status, tier, every)
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def admin_check_board(conn: AsyncConnection, board_id: UUID) -> tuple[str, datetime | None]:
    cur = await conn.execute("SELECT outcome, wait_until FROM admin_board_check(%s)", (board_id,))
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("admin_board_check returned no row")
    return row[0], row[1]


@dataclass(frozen=True)
class SystemHealthRow:
    worker_seen_at: datetime | None
    scheduler_seen_at: datetime | None
    waiting: int
    failed: int
    oldest_waiting_at: datetime | None


async def admin_system_health(conn: AsyncConnection) -> SystemHealthRow:
    async with conn.cursor(row_factory=class_row(SystemHealthRow)) as cur:
        await cur.execute("SELECT * FROM admin_system_health()")
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("admin_system_health returned no row")
    return row


@dataclass(frozen=True)
class BoardLinks:
    prefix: str
    jobs: int
    public_jobs: int
    example_title: str | None
    example_url: str | None


async def admin_board_links(
    conn: AsyncConnection, pattern: str, min_people: int
) -> list[BoardLinks]:
    """Job links on ATS sites, grouped by their first path part. Only boards public jobs point at;
    private saves only add to the count, from `min_people` people up."""
    async with conn.cursor(row_factory=class_row(BoardLinks)) as cur:
        await cur.execute("SELECT * FROM admin_board_links(%s, %s)", (pattern, min_people))
        return await cur.fetchall()


async def known_board_urls(conn: AsyncConnection) -> set[str]:
    """Every board we read and every suggestion the team dismissed."""
    cur = await conn.execute("SELECT url FROM boards UNION SELECT * FROM admin_dismissed_boards()")
    return {row[0] for row in await cur.fetchall()}


async def admin_dismiss_board(conn: AsyncConnection, url: str) -> None:
    await conn.execute("SELECT admin_dismiss_board(%s)", (url,))
