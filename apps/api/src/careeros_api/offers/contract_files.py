"""Files the person keeps on a contract: the contract itself, a work order, an RTR. The name and the
bytes are sealed with the person's own data key; the file is checked like a resume upload but
never read for text, and only ever given back to its owner."""

import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid7

import anyio
from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from careeros_api.identity import Principal
from careeros_api.offers import repo as offers
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.profile.resume_text import PDF, checked_file, without_controls

# The book's kinds (invoice PDF and timesheet image named plainly), plus RTR, a plain contract and
# other. Fixed now: a kind added later would be a breaking change to the contract.
ContractFileKind = Literal[
    "msa", "work_order", "extension", "coi", "invoice", "timesheet", "rtr", "contract", "other"
]
_COLUMNS = sql.SQL("id, contract_id, kind, label, name_enc, size_bytes, content_type, created_at")
_UNSAFE = re.compile(r"[^A-Za-z0-9._ -]")


class ContractFileOut(BaseModel):
    id: UUID
    contract_id: UUID
    kind: ContractFileKind
    label: str | None
    name: str = Field(description="The name it was uploaded with, for showing only")
    size_bytes: int
    content_type: str
    created_at: datetime


class ContractFileListOut(BaseModel):
    items: list[ContractFileOut]  # newest first


def safe_name(name: str, content_type: str) -> str:
    """A download name that cannot break out of a header or a folder: the last path part, plain
    letters, digits, dot, dash, underscore and space only, and the extension of the stored type."""
    base = _UNSAFE.sub("_", re.split(r"[/\\]", name)[-1]).strip(" .")[:100] or "contract-file"
    ending = ".pdf" if content_type == PDF else ".docx"
    return base if base.lower().endswith(ending) else base + ending


def _ad(column: str, who: Principal, file_id: UUID) -> bytes:
    return crypto.bound_to("contract_files", column, who.workspace_id, who.user_id, file_id)


def _out(dek: bytes, who: Principal, row: dict[str, Any]) -> ContractFileOut:
    name = crypto.unseal(dek, row.pop("name_enc"), _ad("name_enc", who, row["id"])).decode()
    return ContractFileOut.model_validate(row | {"name": name})


async def _own_contract(conn: AsyncConnection, who: Principal, contract_id: UUID) -> None:
    if not await offers.owns(conn, who.workspace_id, "contracts", contract_id):
        raise NotFoundError


async def upload(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    contract_id: UUID,
    kind: ContractFileKind,
    label: str | None,
    filename: str,
    body: bytes,
) -> ContractFileOut:
    content_type = await anyio.to_thread.run_sync(checked_file, body)
    file_id = uuid7()
    name = without_controls(filename).strip()[:200] or "contract file"
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _own_contract(conn, who, contract_id)
        dek = await crypto.data_key(conn, kek, who.user_id)
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                sql.SQL(
                    "INSERT INTO contract_files (id, workspace_id, user_id, contract_id, kind,"
                    " label, name_enc, data_enc, size_bytes, content_type)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING {}"
                ).format(_COLUMNS),
                (
                    file_id,
                    who.workspace_id,
                    who.user_id,
                    contract_id,
                    kind,
                    (label or "").strip() or None,
                    crypto.seal(dek, name.encode(), _ad("name_enc", who, file_id)),
                    crypto.seal(dek, body, _ad("data_enc", who, file_id)),
                    len(body),
                    content_type,
                ),
            )
            row = await cur.fetchone()
    if row is None:
        raise RuntimeError("contract file insert returned no row")
    return _out(dek, who, row)


async def list_files(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, contract_id: UUID
) -> ContractFileListOut:
    """shortcut: one page, no cursor; add one if people keep more than a few dozen per contract."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _own_contract(conn, who, contract_id)
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                sql.SQL(
                    "SELECT {} FROM contract_files WHERE workspace_id = %s AND contract_id = %s"
                    " ORDER BY created_at DESC, id DESC"
                ).format(_COLUMNS),
                (who.workspace_id, contract_id),
            )
            rows = await cur.fetchall()
        dek = await crypto.data_key(conn, kek, who.user_id) if rows else b""
    return ContractFileListOut(items=[_out(dek, who, row) for row in rows])


async def download(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, contract_id: UUID, file_id: UUID
) -> tuple[str, str, bytes]:
    """(safe download name, content type, the file's bytes)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT name_enc, data_enc, content_type FROM contract_files"
            " WHERE workspace_id = %s AND contract_id = %s AND id = %s",
            (who.workspace_id, contract_id, file_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise NotFoundError
        dek = await crypto.data_key(conn, kek, who.user_id)
    name = crypto.unseal(dek, row[0], _ad("name_enc", who, file_id)).decode()
    body = crypto.unseal(dek, row[1], _ad("data_enc", who, file_id))
    return safe_name(name, row[2]), row[2], body


async def delete(
    pool: AsyncConnectionPool, who: Principal, contract_id: UUID, file_id: UUID
) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM contract_files WHERE workspace_id = %s AND contract_id = %s AND id = %s",
            (who.workspace_id, contract_id, file_id),
        )
    if cur.rowcount == 0:
        raise NotFoundError
