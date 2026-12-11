"""Read boards: one queue task per board, so one failing board never stops the others.

A board that fails is recorded on the board and the task still finishes; only database errors are
raised, so the queue retries them.
"""

import hmac
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from uuid import UUID

import anyio
import httpx2
import psycopg
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs import repo as jobs_repo
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AppError,
    BoardPausedError,
    NotFoundError,
    RateLimitedError,
    UnknownBoardError,
)
from careeros_api.platform.net import make_client, safe_fetch
from careeros_api.platform.net.fetch import (
    MAX_BYTES,
    Fetched,
    OffSiteRedirectError,
    Resolver,
    resolve,
)
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.sources import portfolio, repo
from careeros_api.sources.readers import (
    BOARD_LINK_PATTERN,
    CHOSEN_READERS,
    BadExtractionError,
    Reader,
    board_url,
    careers_site,
    parse_board_url,
    reader_for_board,
)
from careeros_api.sources.readers.common import BoardRead, Fetch, ReadBudgetSpentError
from careeros_api.sources.readers.common import BoardReadError as BoardReadError  # old home
from careeros_api.sources.readers.sitemaps import parse_robots
from careeros_api.sources.schemas import (
    SourceHealth,
    SourceIn,
    SourcesSummary,
    SourceSuggestion,
    SourceUpdateIn,
    SystemHealth,
)

TASK_KIND = "ingest.board"
READ_EVERY = {"hot": timedelta(minutes=15), "normal": timedelta(hours=8), "cold": timedelta(days=7)}
CATCH_UP = timedelta(minutes=15)  # next read while a board still has new jobs left to read
RECHECK_EMPTY_PAGES = timedelta(days=30)  # a careers-site page with no job is read again after
FORGET_EMPTY_PAGES = timedelta(days=90)
PAUSE_AFTER_FAILURES = 6
MAX_WAIT = timedelta(hours=24)
# One read of one board (Workday: 1 request a second, at most 120 a read).
MAX_REQUESTS = 60  # Workday: 10 list pages and 50 job texts
READ_SECONDS = 90.0  # checked before each request; each request also stops after 15 s
# An ETag is sent only this long after the full read that gave it, so every board is read in
# full at least daily: a reader fix or a missed change reaches it within a day.
ETAG_FOR = timedelta(days=1)
MAX_ETAG = 200
PAUSE_SECONDS = 2.0  # at least, between two requests to one host, also across reads

HTTP_WORDS = {
    401: "the site refused access",
    403: "the site refused access",
    404: "the site answered 'not found'",
    410: "the site says this board is gone",
    429: "the site asked CareerOS to slow down",
}
UNREADABLE = "the site sent something CareerOS could not read"
CODE_WORDS = {
    "upstream_timeout": "the site did not answer in time",
    "url_not_allowed": "the board's link is not a public web address",
    "payload_too_large": UNREADABLE,
    "unsupported_media_type": UNREADABLE,
    "BadExtractionError": UNREADABLE,
    "redirect_off_site": "the site sent CareerOS to another site",
    "crawl_delay": "the site asks for a longer wait between requests than one read can take",
    "bot_check": (
        "the site asks for a browser check before it shows jobs, and CareerOS never gets"
        " around such checks; save its jobs from your browser with the extension"
    ),
}

logger = logging.getLogger(__name__)


def board_parts(url: str) -> tuple[str, str, str]:
    """(reader, stored link, host to read) for a board link; ValueError for a site we cannot
    read."""
    return _stored(*parse_board_url(url))


def _stored(reader: Reader, slug: str) -> tuple[str, str, str]:
    """One stored form per board, so ".../acme" and ".../acme/" are the same board."""
    host = httpx2.URL(reader.api_url(slug)).host  # Workday's host differs per company
    return reader.name, board_url(reader.name, slug), host


async def add_board(
    ingest_pool: AsyncConnectionPool,
    url: str,
    company: str,
    tier: str,
    reader_name: str | None = None,
) -> UUID:
    """reader_name: a reader never guessed from a link (a careers site or a job feed)."""
    if reader_name is None:
        reader, slug = parse_board_url(url)
    elif reader_name in CHOSEN_READERS:
        reader, slug = reader_for_board(reader_name, url)
    else:
        raise ValueError(f"reader must be one of {sorted(CHOSEN_READERS)}")
    if tier not in READ_EVERY:
        raise ValueError(f"tier must be one of {sorted(READ_EVERY)}")
    name, canonical, host = _stored(reader, slug)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await jobs_repo.ensure_company(conn, company)
        return await repo.add_board(conn, company_id, name, canonical, host, tier)


async def add_boards(
    ingest_pool: AsyncConnectionPool, rows: list[dict[str, str]], tier: str
) -> tuple[int, list[str]]:
    """Adds a list (a board pack) of {company, url} with an optional reader, tier and status.
    Returns how many were new and the links that were skipped: no company name, an unknown tier,
    status or reader, or a site we cannot read yet. Boards we already have are left alone, so a
    re-run never wakes up boards that were paused after repeated failures."""
    added, skipped = 0, []
    for row in rows:
        url, company = str(row.get("url", "")), str(row.get("company", "")).strip()
        row_tier = row.get("tier") or tier
        status = row.get("status") or "active"
        try:
            if not company:
                raise ValueError("no company name")
            if row_tier not in READ_EVERY:
                raise ValueError("unknown tier")
            if status not in ("active", "paused"):
                raise ValueError("unknown status")  # a paused board stays paused in a new install
            if row.get("replaces") not in (None, "workday"):
                raise ValueError("only a Workday board can be replaced")
            reader, slug = _pack_reader(row.get("reader"), url)
        except ValueError:
            skipped.append(url)
            continue
        async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
            company_id = await jobs_repo.ensure_company(conn, company)
            name, canonical, host = _stored(reader, slug)
            added += await repo.add_new_board(
                conn, company_id, name, canonical, host, row_tier, status
            )
            if row.get("replaces") == "workday" and status == "active":
                # #346: the starter list reads some companies from their careers site now; an
                # install seeded before keeps their old Workday board, which would read them twice.
                # Only a row that says so pauses anything: a company may have other Workday boards.
                await repo.pause_replaced(conn, company_id, "workday", REPLACED_NOTE)
    return added, skipped


REPLACED_NOTE = "Paused: replaced by the careers site (10 Dec)"


def _pack_reader(name: object, url: str) -> tuple[Reader, str]:
    """A chosen reader by its name; an ATS board from its link, which must agree with a named
    reader. An unknown name is refused, never guessed."""
    if name in CHOSEN_READERS:
        return reader_for_board(str(name), url)
    reader, slug = parse_board_url(url)
    if name is not None and name != reader.name:
        raise ValueError("the link is not a board of that reader")
    return reader, slug


async def export_boards(ingest_pool: AsyncConnectionPool) -> list[dict[str, str]]:
    """Every board as a pack that add_boards reads back."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        return await repo.board_pack(conn)


async def read_all_now(ingest_pool: AsyncConnectionPool) -> int:
    """Every active board becomes due. Facts are part of each job's content hash, so the next
    read re-writes stored jobs with the current rules. Boards resting after errors stay resting."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        return await repo.make_all_due(conn)


async def find_portfolio_boards(
    ingest_pool: AsyncConnectionPool,
    companies: list[str],
    client: httpx2.AsyncClient | None = None,
    resolver: Resolver = resolve,
    pause: float = PAUSE_SECONDS,
) -> list[portfolio.Found]:
    """The public ATS boards of a portfolio's companies (plan row C10). Reads nothing into the
    database; boards we already read are not asked for."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        cur = await conn.execute("SELECT url FROM boards")
        known = frozenset(row[0] for row in await cur.fetchall())
    http = client or make_client()
    spacing = HostSpacing(pause)
    found: list[portfolio.Found] = []
    for company in dict.fromkeys(name.strip() for name in companies if name.strip()):
        found += await portfolio.find(fetcher(http, resolver, MAX_BYTES, spacing), company, known)
    return found


async def enqueue_due_boards(
    ingest_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, limit: int = 500
) -> int:
    """Queues every due board once; the queue's (kind, key) rule stops doubles."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        board_ids = await repo.due_boards(conn, limit)
    queued = 0
    async with queue_pool.connection() as conn:
        for board_id in board_ids:
            task = NewTask(TASK_KIND, f"board:{board_id}", {"board_id": str(board_id)})
            queued += await queue.enqueue(conn, task) is not None
    return queued


class HostSpacing:
    """At least `gap` seconds between two requests to one host, across every read of this worker:
    many boards share one host (Greenhouse, Lever, Bullhorn's public-restN). A site whose
    robots.txt asks for a longer Crawl-delay gets that instead: one gap per host. Workers on other
    machines keep their own spacing, and a redirect to another host is not spaced."""

    def __init__(
        self,
        gap: float,
        clock: Callable[[], float] = anyio.current_time,
        sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
    ) -> None:
        self.gap = gap
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}  # host -> the moment of its latest request
        self._gaps: dict[str, float] = {}  # host -> its own longer gap (Crawl-delay)

    def slow_down(self, host: str, seconds: float) -> None:
        """From now on, including the very next request, the host's gap is at least `seconds`."""
        if seconds > self.gap:
            self._gaps[host] = max(seconds, self._gaps.get(host, 0.0))

    def reserve(self, host: str) -> float:
        """Takes the host's next slot (before any sleep, so callers line up); seconds to wait."""
        now = self._clock()
        last = self._last.get(host)
        slot = now if last is None else max(now, last + self._gaps.get(host, self.gap))
        self._last[host] = slot
        return slot - now

    async def wait(self, host: str) -> None:
        if (seconds := self.reserve(host)) > 0:
            await self._sleep(seconds)


def learn_crawl_delay(spacing: HostSpacing, url: str, body: bytes) -> None:
    """A robots.txt any read fetched sets its site's gap, so the delay holds across reads too."""
    parts = httpx2.URL(url)
    if parts.path == "/robots.txt":
        spacing.slow_down(parts.host, parse_robots(body, f"https://{parts.host}").delay())


def make_read_board(
    ingest_pool: AsyncConnectionPool,
    client: httpx2.AsyncClient | None = None,
    resolver: Resolver = resolve,
    pause: float = PAUSE_SECONDS,
) -> Callable[[Task], Awaitable[None]]:
    http = client or make_client()
    spacing = HostSpacing(pause)

    async def read_board(task: Task) -> None:
        board_id = UUID(str(task.payload["board_id"]))
        async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
            board = await repo.get_board(conn, board_id)
        now = datetime.now(UTC)
        if board is None or board.status != "active" or (board.backoff_until or now) > now:
            return
        reader, slug = reader_for_board(board.reader, board.url)
        known: frozenset[str] = frozenset()
        skip: frozenset[str] = frozenset()
        if reader.paged is not None:
            async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
                known = await jobs_repo.board_job_ids(
                    conn, board.id, reader.reread_textless, reader.known_open_only
                )
                if reader.name in careers_site.SITE_READERS:
                    skip = await repo.pages_without_job(conn, board.id, now - RECHECK_EMPTY_PAGES)
        try:
            # No transaction is open while we wait on the network.
            got, etag = await _read_once(
                http, resolver, spacing, board, (reader, slug), (known, skip), now
            )
        except (BoardReadError, BadExtractionError, AppError, httpx2.TransportError) as exc:
            await _record_failure(ingest_pool, board, exc)
            return
        except Exception as exc:  # untrusted board data: any surprise is a bad read, never a loop
            await _record_failure(ingest_pool, board, BadExtractionError(type(exc).__name__))
            return
        if got is None:
            await _record_unchanged(ingest_pool, board, reader, now)
            return
        async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
            counts = await jobs_repo.upsert_postings(
                conn, (board.id, board.company_id, reader.name), got.postings, now
            )
            await jobs_repo.mark_seen(conn, reader.name, got.seen_ids, now)
            # A cut list cannot show that a job is gone. shortcut: a cut read still moves
            # last_ok_at, so a job it missed expires after one more full miss, not two; keep a
            # separate last_full_read_at if that ever matters.
            expired = 0
            if got.complete:
                before = board.last_ok_at and board.last_ok_at - reader.missing_grace
                expired = await jobs_repo.expire_missing(conn, board.id, before)
            every = _every(board, reader)
            await repo.record_ok(
                conn, board.id, now, min(every, CATCH_UP) if got.waiting else every
            )
            await repo.keep_etag(conn, board.id, etag, now)
            if reader.name in careers_site.SITE_READERS:
                await repo.remember_pages_without_job(
                    conn, board.id, got.no_job, now, now - FORGET_EMPTY_PAGES
                )
        logger.info(
            "board.read",
            extra={
                "board_id": str(board.id),
                "new": counts.new,
                "changed": counts.changed,
                "seen": counts.seen + len(got.seen_ids),
                "complete": got.complete,
                "waiting": got.waiting,
                "no_job": len(got.no_job),
                "expired": expired,
            },
        )

    return read_board


async def _read_once(
    http: httpx2.AsyncClient,
    resolver: Resolver,
    spacing: HostSpacing,
    board: repo.Board,
    reading: tuple[Reader, str],
    stored: tuple[frozenset[str], frozenset[str]],
    now: datetime,
) -> tuple[BoardRead | None, str | None]:
    """(the read, the ETag worth keeping); no read when a one-answer board did not change.
    stored: (the board's stored job ids, careers-site pages to skip as they lately held no job)."""
    reader, slug = reading
    known, skip = stored
    fetch = fetcher(http, resolver, reader.max_bytes, spacing, reader.same_host, reader.accept)
    if reader.name in careers_site.SITE_READERS:
        # Only a careers site says when a page changed (sitemap lastmod), so only it is told when
        # the board was last read well.
        page_text = reader.name == careers_site.TEXT_NAME
        # A job-ad vendor may keep the sitemap: one the site's robots.txt names may lead there.
        listed = fetcher(http, resolver, reader.max_bytes, spacing, False, reader.accept)
        got = await careers_site.read(
            fetch, slug, known, now, board.last_ok_at, skip, page_text, listed
        )
        return got, None
    if reader.paged is not None:
        return await reader.paged(fetch, slug, known, now), None
    etag = board.etag if board.etag_at and now - board.etag_at < ETAG_FOR else None
    body, etag = await _one_answer(http, resolver, spacing, reader, reader.api_url(slug), etag)
    return (None if body is None else BoardRead(reader.parse(body, slug))), etag


def _every(board: repo.Board, reader: Reader) -> timedelta:
    """A reader's own interval (Dice: every 2 h, contract first) applies, but never slower than the
    board's tier: a hot board keeps its short interval."""
    tier = READ_EVERY[board.tier]
    return min(reader.read_every, tier) if reader.read_every else tier


async def _record_unchanged(
    pool: AsyncConnectionPool, board: repo.Board, reader: Reader, now: datetime
) -> None:
    """The board answered 304 to our ETag: its jobs are as they were, and all were seen now."""
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        seen = await jobs_repo.mark_board_seen(conn, board.id, now)
        await repo.record_ok(conn, board.id, now, _every(board, reader))
    logger.info("board.read", extra={"board_id": str(board.id), "unchanged": seen})


def failure_wait(exc: Exception, fail_count: int) -> tuple[str, timedelta]:
    """How long a board rests after a failed read, and the short code we store."""
    if isinstance(exc, BoardReadError) and exc.code in ("http_429", "http_503"):
        wait = max(exc.retry_after or timedelta(0), timedelta(minutes=30))
        return exc.code, min(wait, MAX_WAIT)
    if isinstance(exc, BoardReadError) and exc.code in ("http_401", "http_403", "bot_check"):
        return exc.code, MAX_WAIT
    code = exc.code if isinstance(exc, BoardReadError | AppError) else type(exc).__name__
    return code, min(MAX_WAIT, timedelta(minutes=5) * 2**fail_count)


def retry_after(value: str | None, now: datetime) -> timedelta | None:
    """Retry-After as seconds or an HTTP date, capped at 24 hours."""
    if not value:
        return None
    if value.strip().isascii() and value.strip().isdigit():
        # Cap the number first: a huge value would overflow timedelta.
        return timedelta(seconds=min(int(value), int(MAX_WAIT.total_seconds())))
    try:
        when = parsedate_to_datetime(value)
    except TypeError, ValueError:
        return None
    return min(max(when - now, timedelta(0)), MAX_WAIT)


def fetcher(
    http: httpx2.AsyncClient,
    resolver: Resolver,
    max_bytes: int,
    spacing: HostSpacing,
    same_host: bool = False,
    accept: str | None = None,
) -> Fetch:
    """One read's requests: each through safe_fetch, at most MAX_REQUESTS within READ_SECONDS."""
    sent = 0
    deadline = anyio.current_time() + READ_SECONDS

    async def fetch(method: str, url: str, body: dict[str, Any] | None) -> bytes:
        nonlocal sent
        if sent >= MAX_REQUESTS or anyio.current_time() >= deadline:
            raise ReadBudgetSpentError
        await spacing.wait(httpx2.URL(url).host)
        sent += 1
        try:
            fetched = await safe_fetch(
                http,
                url,
                max_bytes=max_bytes,
                resolver=resolver,
                method=method,
                json_body=body,
                same_host=same_host,
                accept=accept,
            )
        except OffSiteRedirectError as exc:
            raise BoardReadError("redirect_off_site") from exc
        found = _body(fetched)
        learn_crawl_delay(spacing, url, found)
        return found

    return fetch


async def _one_answer(
    http: httpx2.AsyncClient,
    resolver: Resolver,
    spacing: HostSpacing,
    reader: Reader,
    url: str,
    etag: str | None,
) -> tuple[bytes | None, str | None]:
    """A one-answer board: (its body, the ETag worth keeping), or (None, etag) when it answered
    304 to our ETag, so nothing changed and nothing was downloaded."""
    await spacing.wait(httpx2.URL(url).host)
    try:
        fetched = await safe_fetch(
            http,
            url,
            max_bytes=reader.max_bytes,
            resolver=resolver,
            same_host=reader.same_host,
            if_none_match=etag,
        )
    except OffSiteRedirectError as exc:
        raise BoardReadError("redirect_off_site") from exc
    if fetched.status == 304 and etag:
        return None, etag
    return _body(fetched), _usable_etag(fetched.etag)


def _usable_etag(etag: str | None) -> str | None:
    """Only a short, plain ETag is kept: it is sent back to the site as a header."""
    etag = (etag or "").strip()
    if not etag or len(etag) > MAX_ETAG or not all(" " <= ch <= "~" for ch in etag):
        return None
    return etag


def _body(fetched: Fetched) -> bytes:
    if fetched.status == 200:
        return fetched.body
    if fetched.challenged:
        raise BoardReadError("bot_check")
    raise BoardReadError(
        f"http_{fetched.status}", retry_after(fetched.retry_after, datetime.now(UTC))
    )


async def _record_failure(pool: AsyncConnectionPool, board: repo.Board, exc: Exception) -> None:
    code, wait = failure_wait(exc, board.fail_count)
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        await repo.record_failure(conn, board.id, code, wait, PAUSE_AFTER_FAILURES)
    logger.warning("board.read_failed", extra={"board_id": str(board.id), "error": code})


async def sources_summary(pool: AsyncConnectionPool, who: Principal) -> SourcesSummary:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        counts = await repo.board_counts(conn)
    return summary_out(counts)


def summary_out(counts: repo.BoardCounts) -> SourcesSummary:
    return SourcesSummary(
        boards=counts.boards,
        read=counts.read,
        waiting=counts.waiting,
        failing=counts.failing,
        last_read_at=counts.last_read_at,
        collecting=counts.waiting > 0,
    )


async def source_health(pool: AsyncConnectionPool, who: Principal) -> list[SourceHealth]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        boards = await repo.board_health(conn)
    return [_health_out(b) for b in boards]


def _health_out(b: repo.BoardHealth) -> SourceHealth:
    return SourceHealth(
        id=b.id,
        company=b.company,
        reader=b.reader,
        url=b.url,
        tier=b.tier,
        status="paused" if b.status == "paused" else "failing" if b.fail_count else "ok",
        last_read_at=b.last_ok_at,
        last_checked_at=b.last_checked_at,
        next_read_at=None if b.status == "paused" else b.next_read_at,
        jobs=b.jobs,
        jobs_today=b.jobs_today,
        last_error=plain_reason(b.last_error),
        fail_count=b.fail_count,
    )


@asynccontextmanager
async def _admin_tx(pool: AsyncConnectionPool, who: Principal) -> AsyncIterator[AsyncConnection]:
    """A transaction for an admin action. The database refuses anyone who is not (or is no
    longer) an admin; they are told the page does not exist (404), never that it does."""
    try:
        async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
            yield conn
    except psycopg.errors.InsufficientPrivilege as exc:
        raise NotFoundError from exc


async def require_admin(pool: AsyncConnectionPool, who: Principal) -> None:
    async with _admin_tx(pool, who) as conn:
        await repo.admin_only(conn)


async def _one_out(conn: AsyncConnection, board_id: UUID) -> SourceHealth:
    board = await repo.one_board_health(conn, board_id)
    if board is None:
        raise NotFoundError
    return _health_out(board)


async def add_source(
    pool: AsyncConnectionPool, who: Principal, new: SourceIn
) -> tuple[SourceHealth, bool]:
    """Adds a board by its link (the reader comes from the link); True when it is new."""
    try:
        reader, canonical, host = board_parts(new.url)
    except ValueError as exc:
        raise UnknownBoardError from exc
    async with _admin_tx(pool, who) as conn:
        board_id, created = await repo.admin_add_board(
            conn, new.company, reader, canonical, host, new.tier
        )
        return await _one_out(conn, board_id), created


async def update_source(
    pool: AsyncConnectionPool, who: Principal, board_id: UUID, change: SourceUpdateIn
) -> SourceHealth:
    every = READ_EVERY[change.tier] if change.tier else None
    async with _admin_tx(pool, who) as conn:
        if not await repo.admin_set_board(conn, board_id, change.status, change.tier, every):
            raise NotFoundError
        return await _one_out(conn, board_id)


async def check_source(pool: AsyncConnectionPool, who: Principal, board_id: UUID) -> SourceHealth:
    """Makes the board due now; the scheduler queues the read within seconds."""
    async with _admin_tx(pool, who) as conn:
        outcome, wait_until = await repo.admin_check_board(conn, board_id)
        if outcome == "missing":
            raise NotFoundError
        if outcome == "paused":
            raise BoardPausedError
        if outcome == "site_wait" and wait_until is not None:
            seconds = max(1, int((wait_until - datetime.now(UTC)).total_seconds()))
            raise RateLimitedError(headers={"Retry-After": str(seconds)})
        return await _one_out(conn, board_id)


async def system_health(pool: AsyncConnectionPool, who: Principal) -> SystemHealth:
    async with _admin_tx(pool, who) as conn:
        row = await repo.admin_system_health(conn)
    return SystemHealth(
        worker_seen_at=row.worker_seen_at,
        scheduler_seen_at=row.scheduler_seen_at,
        tasks_waiting=row.waiting,
        tasks_failed=row.failed,
        oldest_waiting_at=row.oldest_waiting_at,
    )


# Ported from careeros rules/word_lists.json (board_path_words): site pages, never a company board.
NOT_BOARDS = frozenset(
    {
        "api",
        "apply",
        "assets",
        "blog",
        "careers",
        "css",
        "embed",
        "help",
        "j",
        "jobs",
        "js",
        "oneclick-ui",
        "privacy",
        "resources",
        "search",
        "sitemap",
        "static",
        "v1",
        "www",
    }
)


# A number built from other people's saves is shown only from this many people up (not counting
# the viewer), give or take a little noise, so it never points at one person.
SHARED_MIN_PEOPLE = 10
SHARED_NOISE = 2


def shared_noise(secret: bytes, board: str, jobs: int) -> int:
    """The same board and count always get the same noise: noise drawn fresh on every read would
    average out to the true count after enough reads."""
    # A key of its own, so the app secret itself is never used here.
    key = hmac.new(secret, b"board-noise", "sha256").digest()
    digest = hmac.new(key, f"{board}\n{jobs}".encode(), "sha256").digest()
    return digest[0] % (2 * SHARED_NOISE + 1) - SHARED_NOISE


def suggestion_from(links: repo.BoardLinks, noise: int = 0) -> SourceSuggestion | None:
    """The board a group of job links points at, or None when it names no board we can read.
    `noise` moves only the part of the count that comes from people's saves."""
    try:
        reader, slug = parse_board_url(links.prefix)
    except ValueError:
        return None
    if slug.lower() in NOT_BOARDS:
        return None
    name = slug.split("/")[0].replace("-", " ").replace("_", " ")
    return SourceSuggestion(
        url=board_url(reader.name, slug),
        reader=reader.name,
        company_guess=name[:1].upper() + name[1:],
        jobs=links.jobs + (noise if links.jobs > links.public_jobs else 0),
        public_jobs=links.public_jobs,
        example_title=links.example_title,
        example_url=links.example_url,
    )


async def suggest_sources(
    pool: AsyncConnectionPool, who: Principal, secret: bytes
) -> list[SourceSuggestion]:
    """Boards we do not read yet that job links point at, most jobs first. Found boards wait for
    an admin (Ported from careeros sources/crawl.py: "never auto-activated"); nothing is fetched."""
    async with _admin_tx(pool, who) as conn:
        groups = await repo.admin_board_links(conn, BOARD_LINK_PATTERN, SHARED_MIN_PEOPLE)
        known = await repo.known_board_urls(conn)
    found: dict[str, SourceSuggestion] = {}
    for group in groups:
        s = suggestion_from(group, shared_noise(secret, group.prefix, group.jobs))
        if s is None or s.url in known:
            continue
        if s.url in found:  # "/acme" and "/acme/" or two locales: one board
            old = found[s.url]
            s = s.model_copy(
                update={
                    "jobs": old.jobs + s.jobs,
                    "public_jobs": old.public_jobs + s.public_jobs,
                    "example_title": old.example_title or s.example_title,
                    "example_url": old.example_url or s.example_url,
                }
            )
        found[s.url] = s
    return sorted(found.values(), key=lambda s: (-s.jobs, s.url))


async def dismiss_suggestion(pool: AsyncConnectionPool, who: Principal, url: str) -> None:
    try:
        reader, slug = parse_board_url(url)
    except ValueError as exc:
        raise UnknownBoardError from exc
    async with _admin_tx(pool, who) as conn:
        await repo.admin_dismiss_board(conn, board_url(reader.name, slug))


def plain_reason(code: str | None) -> str | None:
    """A stored failure code in plain words. Always one of our own sentences, never the code."""
    if code is None:
        return None
    status = code.removeprefix("http_")
    if code.startswith("http_") and status.isascii() and status.isdigit() and len(status) == 3:
        n = int(status)
        words = HTTP_WORDS.get(n) or (
            "the site had a problem on its side" if n >= 500 else "the site answered with an error"
        )
        return f"{words} ({n})"
    if code in CODE_WORDS:
        return CODE_WORDS[code]
    # Network failures are stored by their httpx2 class name, e.g. ReadTimeout or ConnectError.
    error = getattr(httpx2, code, None)
    if isinstance(error, type) and issubclass(error, httpx2.TimeoutException):
        return CODE_WORDS["upstream_timeout"]
    if isinstance(error, type) and issubclass(error, httpx2.TransportError):
        return "CareerOS could not reach the site"
    return "the last read failed"
