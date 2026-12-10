"""CO-SRCH-05: the person's saved exclude list. A company (an agency is a company too) or a word
the person never wants to see in search. Search reads each entry as "-company:x" or "-word" in the
search language would, so one rule covers both."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, ConfigDict, Field

from careeros_api.evidence.schemas import Name
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

Kind = Literal["company", "keyword"]


class ExcludeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    value: Name


class ExcludeOut(BaseModel):
    id: UUID
    kind: Kind
    value: str
    created_at: datetime


class ExcludeListOut(BaseModel):
    items: list[ExcludeOut] = Field(description="Companies first, then words, oldest first")


def _out(row: Any) -> ExcludeOut:
    return ExcludeOut(id=row[0], kind=row[1], value=row[2], created_at=row[3])


async def lists(conn: AsyncConnection, who: Principal) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(companies, words) to leave out of this person's searches."""
    cur = await conn.execute(
        "SELECT kind, value FROM search_excludes WHERE workspace_id = %s AND user_id = %s",
        (who.workspace_id, who.user_id),
    )
    rows = await cur.fetchall()
    return (
        tuple(v for k, v in rows if k == "company"),
        tuple(v for k, v in rows if k == "keyword"),
    )


async def list_excludes(pool: AsyncConnectionPool, who: Principal) -> ExcludeListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT id, kind, value, created_at FROM search_excludes"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY kind, created_at, id",
            (who.workspace_id, who.user_id),
        )
        return ExcludeListOut(items=[_out(row) for row in await cur.fetchall()])


async def add(
    pool: AsyncConnectionPool, who: Principal, body: ExcludeIn
) -> tuple[ExcludeOut, bool]:
    """-> (the entry, made now). The same company or word twice, in any capitals, is one entry."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "INSERT INTO search_excludes (workspace_id, user_id, kind, value)"
            " VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (workspace_id, user_id, kind, lower(value)) DO NOTHING"
            " RETURNING id, kind, value, created_at",
            (who.workspace_id, who.user_id, body.kind, body.value),
        )
        made = await cur.fetchone()
        if made is not None:
            return _out(made), True
        cur = await conn.execute(
            "SELECT id, kind, value, created_at FROM search_excludes WHERE workspace_id = %s"
            " AND user_id = %s AND kind = %s AND lower(value) = lower(%s)",
            (who.workspace_id, who.user_id, body.kind, body.value),
        )
        found = await cur.fetchone()
        if found is None:  # never: the conflict above means it is there
            raise NotFoundError
        return _out(found), False


async def delete(pool: AsyncConnectionPool, who: Principal, exclude_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        gone = await conn.execute(
            "DELETE FROM search_excludes WHERE workspace_id = %s AND user_id = %s AND id = %s",
            (who.workspace_id, who.user_id, exclude_id),
        )
        if gone.rowcount == 0:
            raise NotFoundError


async def export_excludes(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    return [e.model_dump(mode="json") for e in (await list_excludes(pool, who)).items]
