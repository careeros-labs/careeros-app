"""L2 events radar: events the person added, and hiring events found in their kept job mail
(the subject only, through the inbox's own list: no mail body is fetched) and in the jobs they
track. Upcoming only: a past day drops off; an event with no day drops off 30 days after it was
seen. Nothing is fetched or sent."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

from psycopg_pool import AsyncConnectionPool

from careeros_api.events import radar
from careeros_api.events.schemas import HiringEventIn, HiringEventListOut, HiringEventOut
from careeros_api.identity import Principal
from careeros_api.mail import inbox
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError, UrlNotAllowedError
from careeros_api.platform.net.fetch import check_link

MAIL_PAGE = 100  # shortcut: the newest 100 kept mails; page further if people ask for more
JOBS = 200
TEXT_CAP = 20_000
NO_DAY_FOR = timedelta(days=30)
ENDED = ["rejected", "withdrawn", "ghosted"]


def _read(text: str, seen: date) -> radar.Found | None:
    """One text the rules cannot read is skipped, so it never breaks the whole list."""
    try:
        return radar.found_in(text, seen)
    except ValueError:
        return None


def _wanted(found: radar.Found, seen: date, today: date) -> bool:
    return found.day >= today if found.day else seen >= today - NO_DAY_FOR


def _order(event: HiringEventOut) -> tuple[bool, date]:
    return event.on is None, event.on or date.max


async def list_events(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> HiringEventListOut:
    today = datetime.now(UTC).date()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT id, title, on_day, place, online, url FROM events"
            " WHERE workspace_id = %s AND user_id = %s AND on_day >= %s ORDER BY on_day, id",
            (who.workspace_id, who.user_id, today),
        )
        typed = await cur.fetchall()
        cur = await conn.execute(
            "SELECT j.id, j.title, left(j.raw_text, %s), j.first_seen_at FROM applications a"
            " JOIN jobs j ON j.id = a.job_id WHERE a.workspace_id = %s AND a.user_id = %s"
            " AND a.stage <> ALL(%s) ORDER BY a.stage_changed_at DESC LIMIT %s",
            (TEXT_CAP, who.workspace_id, who.user_id, ENDED, JOBS),
        )
        jobs = await cur.fetchall()
    mails = (await inbox.messages(pool, kek, who, None, None, MAIL_PAGE)).items
    out = [
        HiringEventOut(
            id=row[0],
            title=row[1],
            on=row[2],
            place=row[3],
            online=row[4],
            url=row[5],
            source="typed",
            source_text="You added it",
            mail_id=None,
            job_id=None,
        )
        for row in typed
    ]
    for mail in mails:
        seen = mail.received_at.date()
        found = _read(mail.subject, seen)
        if found and _wanted(found, seen, today):
            out.append(_found(found, mail.subject[:200], "mail", mail.from_address, mail.id))
    for job_id, title, text, first_seen in jobs:
        seen = first_seen.date()
        found = _read(f"{title}\n{text}", seen)
        if found and _wanted(found, seen, today):
            name = f"{found.kind.capitalize()}: {title}"[:200]
            out.append(_found(found, name, "job", title, job_id))
    out.sort(key=_order)
    return HiringEventListOut(items=out)


def _found(found: radar.Found, title: str, source: Any, origin: str, ref: UUID) -> HiringEventOut:
    return HiringEventOut(
        id=None,
        title=title,
        on=found.day,
        place=None,
        online=found.online,
        url=None,  # a link from mail or a post is never one CareerOS shows to open
        source=source,
        source_text=f"Mail from {origin}" if source == "mail" else f"Job post: {origin}",
        mail_id=ref if source == "mail" else None,
        job_id=ref if source == "job" else None,
    )


async def add(pool: AsyncConnectionPool, who: Principal, body: HiringEventIn) -> HiringEventOut:
    if body.url is not None:
        try:
            check_link(body.url)
        except UrlNotAllowedError as exc:
            raise UrlNotAllowedError(field="url", **exc.details) from None
    row_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await conn.execute(
            "INSERT INTO events (id, workspace_id, user_id, title, on_day, place, online, url)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                row_id,
                who.workspace_id,
                who.user_id,
                body.title,
                body.on,
                body.place,
                body.online,
                body.url,
            ),
        )
    return HiringEventOut(
        id=row_id,
        **body.model_dump(),
        source="typed",
        source_text="You added it",
        mail_id=None,
        job_id=None,
    )


async def delete(pool: AsyncConnectionPool, who: Principal, event_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        gone = await conn.execute(
            "DELETE FROM events WHERE workspace_id = %s AND user_id = %s AND id = %s",
            (who.workspace_id, who.user_id, event_id),
        )
        if gone.rowcount == 0:
            raise NotFoundError


async def export_events(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    """Every event the person added, past ones too."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT id, title, on_day, place, online, url, created_at FROM events"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY on_day, id",
            (who.workspace_id, who.user_id),
        )
        names = ("id", "title", "on", "place", "online", "url", "created_at")
        return [dict(zip(names, row, strict=True)) for row in await cur.fetchall()]
