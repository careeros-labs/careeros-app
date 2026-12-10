"""SQL for account exports and deletions. Runs as careeros_app, where row-level security limits
every query to the scope's own person; the last two run as careeros_queue for the scheduler."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row


async def signed_in_at(conn: AsyncConnection, session_hash: bytes) -> datetime | None:
    """When this session last proved who it is (its sign-in)."""
    cur = await conn.execute("SELECT reauth_at FROM sessions WHERE id = %s", (session_hash,))
    row = await cur.fetchone()
    return row[0] if row else None


async def drop_old_exports(conn: AsyncConnection, user_id: UUID, give_up: timedelta) -> None:
    await conn.execute(
        "DELETE FROM account_exports WHERE user_id = %s"
        " AND (expires_at < now() OR (ready_at IS NULL AND requested_at < now() - %s))",
        (user_id, give_up),
    )


async def add_export(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> dict[str, Any]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO account_exports (workspace_id, user_id) VALUES (%s, %s)"
            " RETURNING id, requested_at, ready_at, expires_at",
            (workspace_id, user_id),
        )
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("export insert returned no row")
    return row


async def get_export(conn: AsyncConnection, export_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, requested_at, ready_at, expires_at, body_enc FROM account_exports"
            " WHERE id = %s",
            (export_id,),
        )
        return await cur.fetchone()


async def finish_export(
    conn: AsyncConnection, export_id: UUID, body_enc: bytes, lifetime: timedelta
) -> bool:
    cur = await conn.execute(
        "UPDATE account_exports SET body_enc = %s, ready_at = now(), expires_at = now() + %s"
        " WHERE id = %s AND ready_at IS NULL",
        (body_enc, lifetime, export_id),
    )
    return cur.rowcount == 1


async def consents(conn: AsyncConnection, user_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, grantee, data_kind, purpose, scope, notice_version, language, channel,"
            " granted_at, revoked_at FROM consents WHERE user_id = %s ORDER BY granted_at",
            (user_id,),
        )
        return await cur.fetchall()


async def consent_log(
    conn: AsyncConnection, user_id: UUID, workspace_id: UUID
) -> list[tuple[Any, ...]]:
    """Newest first; open_share is true for a card share in this workspace not yet withdrawn."""
    cur = await conn.execute(
        "SELECT s.id, s.purpose, s.grantee, s.notice_version, s.granted_at,"
        " s.data_kind = 'submit_card' AND s.purpose = 'vendor_submission'"
        " AND s.workspace_id = %s AND NOT EXISTS (SELECT 1 FROM consents w"
        " WHERE w.user_id = s.user_id AND w.data_kind = 'submit_card'"
        " AND w.purpose = 'vendor_submission_withdrawn' AND w.scope = s.id::text)"
        " FROM consents s WHERE s.user_id = %s ORDER BY s.granted_at DESC, s.id DESC",
        (workspace_id, user_id),
    )
    return await cur.fetchall()


async def captured_jobs(conn: AsyncConnection, workspace_id: UUID) -> list[dict[str, Any]]:
    """Jobs the person captured from other pages (private to the workspace), with the text."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, title, url, apply_url, first_seen_at AS captured_at, raw_text AS text"
            " FROM jobs WHERE owner_workspace_id = %s ORDER BY first_seen_at",
            (workspace_id,),
        )
        return await cur.fetchall()


async def passed_jobs(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID
) -> list[dict[str, Any]]:
    """Jobs the person said are not for them, with their reason and note."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT job_id, reason, note, passed_at FROM passed_jobs"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY passed_at",
            (workspace_id, user_id),
        )
        return await cur.fetchall()


async def add_deletion(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> None:
    """A second request while one is open changes nothing (a double click)."""
    await conn.execute(
        "INSERT INTO account_deletions (workspace_id, user_id) VALUES (%s, %s)"
        " ON CONFLICT (user_id) WHERE cancelled_at IS NULL AND done_at IS NULL DO NOTHING",
        (workspace_id, user_id),
    )


async def open_deletion(conn: AsyncConnection, user_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT requested_at, due_at FROM account_deletions"
            " WHERE user_id = %s AND cancelled_at IS NULL AND done_at IS NULL",
            (user_id,),
        )
        return await cur.fetchone()


async def cancel_deletion(conn: AsyncConnection, user_id: UUID) -> bool:
    cur = await conn.execute(
        "UPDATE account_deletions SET cancelled_at = now()"
        " WHERE user_id = %s AND cancelled_at IS NULL AND done_at IS NULL",
        (user_id,),
    )
    return cur.rowcount == 1


async def lock_due_deletion(conn: AsyncConnection, deletion_id: UUID) -> bool:
    """Locks the request, so a cancel at the same moment waits for the erase (or wins first)."""
    cur = await conn.execute(
        "SELECT 1 FROM account_deletions WHERE id = %s AND cancelled_at IS NULL"
        " AND done_at IS NULL AND due_at <= now() FOR UPDATE",
        (deletion_id,),
    )
    return await cur.fetchone() is not None


async def due_deletion_workspace(conn: AsyncConnection, deletion_id: UUID) -> UUID | None:
    """The workspace of a request that is due and still open, read without a lock."""
    cur = await conn.execute(
        "SELECT workspace_id FROM account_deletions WHERE id = %s AND cancelled_at IS NULL"
        " AND done_at IS NULL AND due_at <= now()",
        (deletion_id,),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def revoke_grants(conn: AsyncConnection) -> None:
    await conn.execute("SELECT account_revoke_grants()")


async def erase(conn: AsyncConnection, deletion_id: UUID) -> bool:
    cur = await conn.execute("SELECT account_erase(%s)", (deletion_id,))
    row = await cur.fetchone()
    return bool(row and row[0])


async def work_due(
    conn: AsyncConnection, export_window: timedelta
) -> list[tuple[str, UUID, UUID, UUID]]:
    """(kind 'export' or 'delete', row id, workspace, person) across everyone; IDs only.
    careeros_queue only."""
    cur = await conn.execute("SELECT * FROM account_work_due(%s)", (export_window,))
    return [(row[0], row[1], row[2], row[3]) for row in await cur.fetchall()]


async def wipe_expired_exports(conn: AsyncConnection) -> int:
    """Clears the files of every export whose 24 hours are over. careeros_queue only."""
    cur = await conn.execute("SELECT account_exports_expire()")
    row = await cur.fetchone()
    return int(row[0]) if row else 0
