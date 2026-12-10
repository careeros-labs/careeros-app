"""Proof of each application. A posting copy is public job text, kept in the clear like its source
row; a pasted confirmation or a file the person adds is sealed with their own key. Files are
checked by their first bytes, never by name. Nothing is fetched: the posting comes from the jobs
table as it is at that moment."""

import base64
import hashlib
import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError, UnsupportedMediaTypeError
from careeros_api.receipts.schemas import (
    AnswerPreparedOut,
    ReceiptListOut,
    ReceiptMailOut,
    ReceiptOut,
)

MAX_FILE = 10_000_000
_COLUMNS = sql.SQL("id, kind, content_type, size_bytes, automatic, happened_at, created_at")


def file_type(body: bytes) -> str | None:
    """The type by the file's own first bytes; None for anything else."""
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    if body.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def _ad(who_workspace: UUID, user_id: UUID, row_id: UUID) -> bytes:
    return crypto.bound_to("application_receipts", "body", who_workspace, user_id, row_id)


def _answers_ad(workspace_id: UUID, user_id: UUID, row_id: UUID) -> bytes:
    return crypto.bound_to(
        "application_answers_prepared", "answers_enc", workspace_id, user_id, row_id
    )


async def save_answers_prepared(
    conn: AsyncConnection,
    kek: Kek,
    who: Principal,
    application_id: UUID,
    answers: list[dict[str, Any]],
    source: str,
) -> None:
    """Keeps the answers exactly as they were used, sealed with the person's key. Never edited."""
    if not answers:
        return
    row_id = uuid7()
    dek = await crypto.data_key(conn, kek, who.user_id)
    body = json.dumps(answers, ensure_ascii=False).encode()
    await conn.execute(
        "INSERT INTO application_answers_prepared (id, workspace_id, user_id, application_id,"
        " answers_enc, count, source) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (
            row_id,
            who.workspace_id,
            who.user_id,
            application_id,
            crypto.seal(dek, body, _answers_ad(who.workspace_id, who.user_id, row_id)),
            len(answers),
            source,
        ),
    )


async def _open_answers(
    conn: AsyncConnection, kek: Kek, who: Principal, application_id: UUID | None
) -> list[dict[str, Any]]:
    """The person's saved answers (one application, or all), opened, oldest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, application_id, answers_enc, source, prepared_at"
            " FROM application_answers_prepared"
            " WHERE workspace_id = %s AND user_id = %s"
            " AND (%s::uuid IS NULL OR application_id = %s) ORDER BY prepared_at, id",
            (who.workspace_id, who.user_id, application_id, application_id),
        )
        rows = await cur.fetchall()
    if not rows:
        return []
    dek = await crypto.data_key(conn, kek, who.user_id)
    return [
        {
            "id": row["id"],
            "application_id": row["application_id"],
            "source": row["source"],
            "prepared_at": row["prepared_at"],
            "answers": json.loads(
                crypto.unseal(
                    dek,
                    bytes(row["answers_enc"]),
                    _answers_ad(who.workspace_id, who.user_id, row["id"]),
                )
            ),
        }
        for row in rows
    ]


async def _check_application(conn: AsyncConnection, workspace_id: UUID, app_id: UUID) -> None:
    cur = await conn.execute(
        "SELECT 1 FROM applications WHERE workspace_id = %s AND id = %s", (workspace_id, app_id)
    )
    if await cur.fetchone() is None:
        raise NotFoundError


async def _one(conn: AsyncConnection, workspace_id: UUID, row_id: UUID) -> dict[str, Any]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT {} FROM application_receipts WHERE workspace_id = %s AND id = %s"
            ).format(_COLUMNS),
            (workspace_id, row_id),
        )
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError
    return row


async def snapshot_posting(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    application_id: UUID,
    *,
    automatic: bool,
) -> tuple[UUID, bool] | None:
    """(id, created) of the posting copy; None when the job row is gone or an automatic copy
    already exists. The same posting text again returns the earlier copy."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT j.title, j.url, j.apply_url, j.raw_text FROM applications a"
            " JOIN jobs j ON j.id = a.job_id WHERE a.workspace_id = %s AND a.id = %s",
            (workspace_id, application_id),
        )
        job = await cur.fetchone()
    if job is None:
        return None
    posting = {
        "title": job["title"],
        "url": job["url"],
        "apply_url": job["apply_url"],
        "text": job["raw_text"] or "",
    }
    body = json.dumps(posting, ensure_ascii=False, sort_keys=True).encode()
    mac = hashlib.sha256(body).digest()
    cur2 = await conn.execute(
        "INSERT INTO application_receipts (workspace_id, user_id, application_id, kind,"
        " content_type, size_bytes, mac, body, sealed, automatic)"
        " VALUES (%s, %s, %s, 'posting', 'application/json', %s, %s, %s, false, %s)"
        " ON CONFLICT DO NOTHING RETURNING id",
        (workspace_id, user_id, application_id, len(body), mac, body, automatic),
    )
    made = await cur2.fetchone()
    if made is not None:
        return made[0], True
    if automatic:
        return None
    cur3 = await conn.execute(
        "SELECT id FROM application_receipts WHERE workspace_id = %s AND application_id = %s"
        " AND mac = %s",
        (workspace_id, application_id, mac),
    )
    found = await cur3.fetchone()
    return (found[0], False) if found else None


async def snapshot_on_apply(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID
) -> None:
    """Called in the move to applied, in its transaction: at most one automatic copy."""
    await snapshot_posting(conn, workspace_id, user_id, application_id, automatic=True)


async def save_posting(
    pool: AsyncConnectionPool, who: Principal, application_id: UUID
) -> tuple[ReceiptOut, bool]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _check_application(conn, who.workspace_id, application_id)
        made = await snapshot_posting(
            conn, who.workspace_id, who.user_id, application_id, automatic=False
        )
        if made is None:
            raise NotFoundError
        return ReceiptOut(**await _one(conn, who.workspace_id, made[0])), made[1]


async def _add_sealed(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    application_id: UUID,
    kind: str,
    content_type: str,
    body: bytes,
    happened_at: datetime | None,
) -> tuple[ReceiptOut, bool]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _check_application(conn, who.workspace_id, application_id)
        dek = await crypto.data_key(conn, kek, who.user_id)
        mac = crypto.file_mac(dek, body)
        cur = await conn.execute(
            "SELECT id FROM application_receipts WHERE workspace_id = %s AND application_id = %s"
            " AND mac = %s",
            (who.workspace_id, application_id, mac),
        )
        found = await cur.fetchone()
        if found:
            return ReceiptOut(**await _one(conn, who.workspace_id, found[0])), False
        row_id = uuid7()
        sealed = crypto.seal(dek, body, _ad(who.workspace_id, who.user_id, row_id))
        await conn.execute(
            "INSERT INTO application_receipts (id, workspace_id, user_id, application_id, kind,"
            " content_type, size_bytes, mac, body, sealed, happened_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, true, coalesce(%s, now()))",
            (
                row_id,
                who.workspace_id,
                who.user_id,
                application_id,
                kind,
                content_type,
                len(body),
                mac,
                sealed,
                happened_at,
            ),
        )
        return ReceiptOut(**await _one(conn, who.workspace_id, row_id)), True


async def add_text(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    application_id: UUID,
    text: str,
    happened_at: datetime | None,
) -> tuple[ReceiptOut, bool]:
    return await _add_sealed(
        pool,
        kek,
        who,
        application_id,
        "confirmation_text",
        "text/plain",
        text.encode(),
        happened_at,
    )


async def add_file(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, application_id: UUID, body: bytes
) -> tuple[ReceiptOut, bool]:
    kind = file_type(body)
    if kind is None:
        raise UnsupportedMediaTypeError
    return await _add_sealed(pool, kek, who, application_id, "file", kind, body, None)


async def list_receipts(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, application_id: UUID
) -> ReceiptListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _check_application(conn, who.workspace_id, application_id)
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                sql.SQL(
                    "SELECT {} FROM application_receipts"
                    " WHERE workspace_id = %s AND application_id = %s"
                    " ORDER BY happened_at DESC, id DESC"
                ).format(_COLUMNS),
                (who.workspace_id, application_id),
            )
            rows = await cur.fetchall()
            # Read from the mail row while it is kept, never copied: a deleted mail leaves nothing.
            await cur.execute(
                "SELECT id, subject, received_at FROM mail_messages"
                " WHERE workspace_id = %s AND user_id = %s AND application_id = %s"
                " AND category = 'confirmation' ORDER BY received_at DESC, id DESC",
                (who.workspace_id, who.user_id, application_id),
            )
            mails = await cur.fetchall()
        sent = await _open_answers(conn, kek, who, application_id)
    return ReceiptListOut(
        items=[ReceiptOut(**row) for row in rows],
        confirmation_mails=[ReceiptMailOut(**row) for row in mails],
        answers_prepared=[
            AnswerPreparedOut(
                question=a["question"],
                answer=a["answer"],
                legal=a["legal"],
                prepared_at=group["prepared_at"],
                source=group["source"],
            )
            for group in sent
            for a in group["answers"]
        ],
    )


async def download(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, application_id: UUID, receipt_id: UUID
) -> tuple[str, bytes]:
    """(content type, body) with a sealed body opened."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT content_type, body, sealed, user_id FROM application_receipts"
            " WHERE workspace_id = %s AND application_id = %s AND id = %s",
            (who.workspace_id, application_id, receipt_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise NotFoundError
        content_type, body, sealed, owner = row
        if sealed:
            dek = await crypto.data_key(conn, kek, owner)
            body = crypto.unseal(dek, body, _ad(who.workspace_id, owner, receipt_id))
    return content_type, bytes(body)


async def delete(
    pool: AsyncConnectionPool, who: Principal, application_id: UUID, receipt_id: UUID
) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM application_receipts WHERE workspace_id = %s AND application_id = %s"
            " AND id = %s RETURNING id",
            (who.workspace_id, application_id, receipt_id),
        )
        if await cur.fetchone() is None:
            raise NotFoundError


async def export_receipts(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> list[dict[str, Any]]:
    """Every receipt of the person for "Download everything", with its body opened: a posting
    copy as JSON, a confirmation as text, a file as base64."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT id, application_id, kind, content_type, size_bytes, automatic, happened_at,"
                " created_at, body, sealed, user_id FROM application_receipts"
                " WHERE workspace_id = %s AND user_id = %s ORDER BY happened_at, id",
                (who.workspace_id, who.user_id),
            )
            rows = await cur.fetchall()
        dek = await crypto.data_key(conn, kek, who.user_id) if rows else b""
    out = []
    for row in rows:
        body = bytes(row.pop("body"))
        owner = row.pop("user_id")
        if row.pop("sealed"):
            body = crypto.unseal(dek, body, _ad(who.workspace_id, owner, row["id"]))
        if row["kind"] == "posting":
            row["body"] = json.loads(body)
        elif row["kind"] == "confirmation_text":
            row["body"] = body.decode()
        else:
            row["body_base64"] = base64.b64encode(body).decode()
        out.append(row)
    for group in await _open_answers_for_export(pool, kek, who):
        out.append(
            {
                "id": group["id"],
                "application_id": group["application_id"],
                "kind": "answers_prepared",
                "source": group["source"],
                "happened_at": group["prepared_at"],
                "body": group["answers"],
            }
        )
    return out


async def _open_answers_for_export(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> list[dict[str, Any]]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await _open_answers(conn, kek, who, None)
