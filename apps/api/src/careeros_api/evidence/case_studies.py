"""Case studies built from the person's confirmed evidence (book: data.md L260 "built from
verified evidence only"; CO-PORT-01). Empty parts are filled from those stories; the person edits
the rest. The text is sealed with the person's key."""

import json
from typing import Any, ClassVar
from uuid import UUID, uuid7

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.schemas import (
    CaseStudyIn,
    CaseStudyListOut,
    CaseStudyOut,
    CaseStudyPatch,
    CaseStudyText,
    EvidenceOut,
)
from careeros_api.evidence.service import items_by_id
from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError
from careeros_api.platform.versions import check_version

_TEXT = set(CaseStudyText.model_fields)


class EvidenceNotConfirmedError(AppError):
    status: ClassVar[int] = 422
    code: ClassVar[str] = "evidence_not_confirmed"
    message: ClassVar[str] = "A case study is built only from your own confirmed stories."


def _ad(who: Principal, row_id: UUID) -> bytes:
    return crypto.bound_to("case_studies", "body_enc", who.workspace_id, who.user_id, row_id)


def _seal(dek: bytes, who: Principal, row_id: UUID, text: dict[str, Any]) -> bytes:
    return crypto.seal(dek, json.dumps(text, ensure_ascii=False).encode(), _ad(who, row_id))


def _out(dek: bytes, who: Principal, row: dict[str, Any]) -> CaseStudyOut:
    text = json.loads(crypto.unseal(dek, row.pop("body_enc"), _ad(who, row["id"])))
    return CaseStudyOut(**text, **row)


async def _rows(
    conn: AsyncConnection, who: Principal, row_id: UUID | None = None, lock: bool = False
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT id, body_enc, evidence_ids, version, created_at, updated_at"
                " FROM case_studies WHERE workspace_id = %s AND user_id = %s"
                " AND (%s::uuid IS NULL OR id = %s) ORDER BY created_at, id{lock}"
            ).format(lock=sql.SQL(" FOR UPDATE" if lock else "")),
            (who.workspace_id, who.user_id, row_id, row_id),
        )
        return await cur.fetchall()


async def _confirmed(
    conn: AsyncConnection, dek: bytes, who: Principal, ids: list[UUID]
) -> list[EvidenceOut]:
    """The person's own confirmed stories with these ids, in the order given; else 422."""
    mine = await items_by_id(conn, dek, who)
    found = [mine[i] for i in dict.fromkeys(ids) if i in mine]
    if not ids or len(found) != len(dict.fromkeys(ids)) or not all(e.verified for e in found):
        raise EvidenceNotConfirmedError
    return found


def filled_from(stories: list[EvidenceOut]) -> dict[str, Any]:
    """problem <- the first situation; built <- what was done or built; result <- the results with
    their real numbers; skills <- every skill once."""
    results = []
    for story in stories:
        numbers = "; ".join(f"{m.value}: {m.what}" for m in story.metrics)
        if story.result or numbers:
            results.append(
                " ".join(p for p in (story.result, f"({numbers})" if numbers else "") if p)
            )
    skills: list[str] = []
    for skill in (s for story in stories for s in story.skills):
        if skill.casefold() not in {k.casefold() for k in skills}:
            skills.append(skill)
    return {
        "problem": next((s.situation for s in stories if s.situation), None),
        "built": "\n".join(s.action or s.built or "" for s in stories).strip() or None,
        "result": "\n".join(results) or None,
        "skills": skills,
    }


def _with_sources(study: CaseStudyOut, stories: dict[UUID, EvidenceOut]) -> CaseStudyOut:
    """Built from confirmed stories only: say how many were deleted or unconfirmed since."""
    study.sources_missing = sum(
        1 for i in study.evidence_ids if i not in stories or not stories[i].verified
    )
    return study


async def _answer(conn: AsyncConnection, dek: bytes, who: Principal, row_id: UUID) -> CaseStudyOut:
    study = _out(dek, who, (await _rows(conn, who, row_id))[0])
    return _with_sources(study, await items_by_id(conn, dek, who))


async def list_case_studies(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> CaseStudyListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _rows(conn, who)
        dek = await crypto.data_key(conn, kek, who.user_id) if rows else b""
        stories = await items_by_id(conn, dek, who) if rows else {}
    return CaseStudyListOut(items=[_with_sources(_out(dek, who, row), stories) for row in rows])


async def create(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, body: CaseStudyIn
) -> CaseStudyOut:
    row_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)
        stories = await _confirmed(conn, dek, who, body.evidence_ids)
        sent = body.model_dump(mode="json", include=_TEXT)
        text = {k: v for k, v in filled_from(stories).items()} | {
            k: v for k, v in sent.items() if v not in (None, [])
        }
        await conn.execute(
            "INSERT INTO case_studies (id, workspace_id, user_id, body_enc, evidence_ids)"
            " VALUES (%s, %s, %s, %s, %s)",
            (
                row_id,
                who.workspace_id,
                who.user_id,
                _seal(dek, who, row_id, text),
                [s.id for s in stories],
            ),
        )
        return await _answer(conn, dek, who, row_id)


async def update(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    row_id: UUID,
    body: CaseStudyPatch,
    version: int | None,
) -> CaseStudyOut:
    sent = body.model_dump(mode="json", exclude_unset=True)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _rows(conn, who, row_id, lock=True)
        if not rows:
            raise NotFoundError
        check_version(version, rows[0]["version"])
        dek = await crypto.data_key(conn, kek, who.user_id)
        current = _out(dek, who, dict(rows[0]))
        ids = current.evidence_ids
        if sent.get("evidence_ids") is not None:
            ids = [s.id for s in await _confirmed(conn, dek, who, body.evidence_ids or [])]
        text = current.model_dump(mode="json", include=_TEXT) | {
            k: v for k, v in sent.items() if k in _TEXT and k != "title"
        }
        if sent.get("title"):
            text["title"] = sent["title"]
        await conn.execute(
            "UPDATE case_studies SET body_enc = %s, evidence_ids = %s, version = version + 1,"
            " updated_at = now() WHERE workspace_id = %s AND id = %s",
            (_seal(dek, who, row_id, text), ids, who.workspace_id, row_id),
        )
        return await _answer(conn, dek, who, row_id)


async def delete(pool: AsyncConnectionPool, who: Principal, row_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM case_studies WHERE workspace_id = %s AND user_id = %s AND id = %s"
            " RETURNING id",
            (who.workspace_id, who.user_id, row_id),
        )
        if await cur.fetchone() is None:
            raise NotFoundError


async def export_case_studies(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> list[dict[str, Any]]:
    found = await list_case_studies(pool, kek, who)
    return [item.model_dump(mode="json") for item in found.items]
