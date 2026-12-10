"""CO-ROLE-04(b) and CO-PORT-03: a one-page project brief for a skill the person has not used
yet, from fixed templates per skill family (rules/project_briefs.json, no AI). The person tracks it
as planned / in progress / done; done takes the result as answers and makes a DRAFT story they
confirm, so nothing reaches a resume without evidence. The brief text is filled in when read, so a
better template reaches every brief."""

import json
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence import interview
from careeros_api.evidence.schemas import EvidenceInterviewIn
from careeros_api.identity import Principal
from careeros_api.matching.skills import synonyms
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError
from careeros_api.platform.versions import check_version
from careeros_api.roles.schemas import BriefDoneIn, BriefListOut, BriefOut, BriefPatch

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "project_briefs.json"


class BriefDoneError(AppError):
    status = 409
    code = "already_done"
    message = "This project is already done; its story is on your evidence bank."


@cache
def rules() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RULES_FILE.read_text())
    return data


def template(skill: str) -> dict[str, Any]:
    """The family whose skills hold this skill or one of its other names, else the general one."""
    name = " ".join(skill.casefold().split())
    names: set[str] = {name}.union(*(set(g) for g in synonyms()["same"] if name in g))
    data = rules()
    return next((f for f in data["families"].values() if names & set(f["skills"])), data["general"])


def _out(row: dict[str, Any]) -> BriefOut:
    t = template(row["skill"])

    def fill(text: str) -> str:
        return text.replace("{skill}", row["skill"])

    return BriefOut(
        **row,
        goal=fill(t["goal"]),
        steps=[fill(step) for step in t["steps"]],
        show=fill(t["show"]),
        hours=t["hours"],
    )


async def _rows(
    conn: AsyncConnection, who: Principal, brief_id: UUID | None = None, lock: bool = False
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT id, skill, status, evidence_id, version, created_at, updated_at"
                " FROM project_briefs WHERE workspace_id = %s AND user_id = %s"
                " AND (%s::uuid IS NULL OR id = %s) ORDER BY created_at DESC, id DESC{lock}"
            ).format(lock=sql.SQL(" FOR UPDATE" if lock else "")),
            (who.workspace_id, who.user_id, brief_id, brief_id),
        )
        return await cur.fetchall()


async def list_briefs(pool: AsyncConnectionPool, who: Principal) -> BriefListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return BriefListOut(items=[_out(row) for row in await _rows(conn, who)])


async def create(pool: AsyncConnectionPool, who: Principal, skill: str) -> tuple[BriefOut, bool]:
    """-> (the brief, made now). One brief per skill, whatever its capitals."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        made = await conn.execute(
            "INSERT INTO project_briefs (workspace_id, user_id, skill) VALUES (%s, %s, %s)"
            " ON CONFLICT (workspace_id, user_id, lower(skill)) DO NOTHING RETURNING id",
            (who.workspace_id, who.user_id, skill),
        )
        new = await made.fetchone()
        found = await conn.execute(
            "SELECT id FROM project_briefs"
            " WHERE workspace_id = %s AND user_id = %s AND lower(skill) = lower(%s)",
            (who.workspace_id, who.user_id, skill),
        )
        row = await found.fetchone()
        if row is None:  # never: the insert or the conflict means it is there
            raise NotFoundError
        return _out((await _rows(conn, who, row[0]))[0]), new is not None


async def update(
    pool: AsyncConnectionPool, who: Principal, brief_id: UUID, body: BriefPatch, wanted: int | None
) -> BriefOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _rows(conn, who, brief_id, lock=True)
        if not rows:
            raise NotFoundError
        check_version(wanted, rows[0]["version"])
        if rows[0]["status"] == "done":
            raise BriefDoneError
        await conn.execute(
            "UPDATE project_briefs SET status = %s, version = version + 1, updated_at = now()"
            " WHERE workspace_id = %s AND id = %s",
            (body.status, who.workspace_id, brief_id),
        )
        return _out((await _rows(conn, who, brief_id))[0])


async def done(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, brief_id: UUID, body: BriefDoneIn
) -> BriefOut:
    """The result as a DRAFT story about the brief's skill, and the brief marked done, together."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _rows(conn, who, brief_id, lock=True)
        if not rows:
            raise NotFoundError
        if rows[0]["status"] == "done":
            raise BriefDoneError
        answers = EvidenceInterviewIn(skill=rows[0]["skill"], **body.model_dump())
        story = await interview.draft(conn, kek, who, answers)
        await conn.execute(
            "UPDATE project_briefs SET status = 'done', evidence_id = %s,"
            " version = version + 1, updated_at = now() WHERE workspace_id = %s AND id = %s",
            (story.id, who.workspace_id, brief_id),
        )
        return _out((await _rows(conn, who, brief_id))[0])


async def delete(pool: AsyncConnectionPool, who: Principal, brief_id: UUID) -> None:
    """Only the plan goes; a story its result became stays on the evidence bank."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        gone = await conn.execute(
            "DELETE FROM project_briefs WHERE workspace_id = %s AND user_id = %s AND id = %s",
            (who.workspace_id, who.user_id, brief_id),
        )
        if gone.rowcount == 0:
            raise NotFoundError


async def export_briefs(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    return [brief.model_dump(mode="json") for brief in (await list_briefs(pool, who)).items]
