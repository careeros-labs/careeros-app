"""The mail part of "Download everything": the mailbox (address and permissions, never its sign-in
token), the job mails kept, where jobs came from by mail, and the suggestions made from them.
Sealed text (snippets, kept bodies, proposed interview rounds) is opened with the person's key."""

import json
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.mail import repo
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx


async def _rows(conn: AsyncConnection, query: str, who: Principal) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, (who.workspace_id, who.user_id))
        return await cur.fetchall()


def open_field(
    dek: bytes, row: dict[str, Any], scope: repo.Scope, table: str, column: str
) -> str | None:
    """Opens one sealed column and drops the sealed bytes from the row. A value that will not open
    (from before a key change, say) becomes None and is listed under "unreadable", so one bad
    field never stops the rest of the export."""
    sealed = row.pop(column)
    if not sealed:
        return None
    try:
        return repo.unseal(dek, sealed, scope, table, column, row["id"])
    except crypto.UnreadableError:
        row.setdefault("unreadable", []).append(column.removesuffix("_enc"))
        return None


async def export_mail(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> dict[str, Any]:
    scope = repo.Scope(who.workspace_id, who.user_id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)

        mailbox = await _rows(
            conn,
            "SELECT provider, address, scopes, connected_at, last_sync_at FROM mail_accounts"
            " WHERE workspace_id = %s AND user_id = %s",
            who,
        )
        messages = await _rows(
            conn,
            "SELECT id, provider_id, thread_id, from_address, subject, received_at, kind, category,"
            " snippet_enc, body_enc, created_at FROM mail_messages"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY received_at, id",
            who,
        )
        for m in messages:
            m["snippet"] = open_field(dek, m, scope, "mail_messages", "snippet_enc")
            m["body"] = open_field(dek, m, scope, "mail_messages", "body_enc")
        sources = await _rows(
            conn,
            "SELECT job_id, provider_id, kind, sender_name, sender_email, arrived_at"
            " FROM mail_job_sources WHERE workspace_id = %s AND user_id = %s ORDER BY arrived_at",
            who,
        )
        suggestions = await _rows(
            conn,
            "SELECT id, mail_id, application_id, kind, proposed_stage, round_enc, status,"
            " created_at, decided_at FROM mail_suggestions"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY created_at, id",
            who,
        )
        for s in suggestions:
            # The round is sealed as JSON text; the export carries it as data.
            text = open_field(dek, s, scope, "mail_suggestions", "round_enc")
            s["proposed_round"] = json.loads(text) if text else None
        outbox = await _rows(
            conn,
            "SELECT id, mail_id, reply_type, body_enc, status, reason, created_at, send_after,"
            " decided_at, sent_at FROM mail_outbox"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY created_at, id",
            who,
        )
        for r in outbox:
            r["body"] = open_field(dek, r, scope, "mail_outbox", "body_enc")
    return {
        "mailbox": mailbox[0] if mailbox else None,
        "messages": messages,
        "job_sources": sources,
        "suggestions": suggestions,
        "outbox": outbox,
    }
