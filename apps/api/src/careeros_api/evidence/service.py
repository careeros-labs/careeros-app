"""The evidence bank. Each story is sealed with the person's own key; typed items are the
person's words and count as confirmed, imported ones are drafts until the person confirms them.
A skill is proven only by a confirmed item (CO-EVD-03)."""

import json
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.schemas import (
    EvidenceIn,
    EvidenceListOut,
    EvidenceOut,
    EvidencePatch,
    ProofLevel,
    SkillProof,
    Story,
)
from careeros_api.identity import Principal
from careeros_api.matching.skills import exact_word, mentions
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.platform.versions import check_version
from careeros_api.profile import default_preferences

_STORY_FIELDS = set(Story.model_fields)


def _ad(who: Principal, row_id: UUID) -> bytes:
    return crypto.bound_to("evidence", "body_enc", who.workspace_id, who.user_id, row_id)


def _seal(dek: bytes, who: Principal, row_id: UUID, story: dict[str, Any]) -> bytes:
    return crypto.seal(dek, json.dumps(story, ensure_ascii=False).encode(), _ad(who, row_id))


def seal_story(dek: bytes, who: Principal, row_id: UUID, story: dict[str, Any]) -> bytes:
    """Public for the importer: the same sealing as a typed story."""
    return _seal(dek, who, row_id, story)


async def items_by_id(conn: AsyncConnection, dek: bytes, who: Principal) -> dict[UUID, EvidenceOut]:
    """Every item of the person, opened, inside the caller's transaction."""
    return {row["id"]: evidence_out(dek, who, row) for row in await evidence_rows(conn, who)}


async def actions_in(conn: AsyncConnection, dek: bytes, who: Principal) -> list[str]:
    """The "what you did" text of every item the person has, opened, inside the caller's
    transaction (the importer holds its lock around this read and its inserts)."""
    return [
        item.action or ""
        for item in (evidence_out(dek, who, row) for row in await evidence_rows(conn, who))
    ]


def evidence_out(dek: bytes, who: Principal, row: dict[str, Any]) -> EvidenceOut:
    story = json.loads(crypto.unseal(dek, row.pop("body_enc"), _ad(who, row["id"])))
    if row["origin"] == "interview":  # the person typed them; the column keeps where they came from
        row |= {"origin": "typed", "from_interview": True}
    return EvidenceOut(**story, **row)


async def evidence_rows(
    conn: AsyncConnection, who: Principal, row_id: UUID | None = None, lock: bool = False
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT id, origin, verified, source_line, version, created_at, updated_at,"
                " body_enc FROM evidence WHERE workspace_id = %s AND user_id = %s"
                " AND (%s::uuid IS NULL OR id = %s) ORDER BY created_at, id{lock}"
            ).format(lock=sql.SQL(" FOR UPDATE" if lock else "")),
            (who.workspace_id, who.user_id, row_id, row_id),
        )
        return await cur.fetchall()


def names_skill(skill: str, text: str) -> bool:
    # As fit does: short names (Go, R) only with their own capitals.
    return exact_word(skill, text) if len(skill) <= 2 else mentions(skill, text)


def _story_text(item: EvidenceOut) -> str:
    parts = [item.situation, item.action, item.built, item.result, item.where]
    parts += [t.tool for t in item.tools] + [t.how_used for t in item.tools]
    return "\n".join(p for p in parts if p)


def proof_levels(items: list[EvidenceOut], profile_skills: list[str]) -> list[SkillProof]:
    """Every skill the person lists or a story names, in that order, once (any case)."""
    skills: list[str] = []
    for skill in [*profile_skills, *(s for item in items for s in item.skills)]:
        if skill.strip() and skill.casefold() not in {s.casefold() for s in skills}:
            skills.append(skill.strip())
    return [SkillProof(skill=s, level=proof_for([s], items, profile_skills)[0]) for s in skills]


def skill_names(profile_skills: list[str], items: list[EvidenceOut]) -> list[str]:
    """The person's own names for skills: their profile's, then those their stories name."""
    return list(dict.fromkeys([*profile_skills, *(s for item in items for s in item.skills)]))


def proof_for(
    words: list[str], items: list[EvidenceOut], profile_skills: list[str]
) -> tuple[ProofLevel, int]:
    """The best proof any of these names has, and how many confirmed stories show one."""
    named = [
        item
        for item in items
        if any(
            w.casefold() in {s.casefold() for s in item.skills} or names_skill(w, _story_text(item))
            for w in words
        )
    ]
    stories = sum(item.verified for item in named)
    if stories:
        return "proven", stories
    listed = {s.casefold() for s in profile_skills}
    if named or any(w.casefold() in listed for w in words):
        return "mentioned", 0
    return "none", 0


async def list_evidence(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> EvidenceListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await evidence_rows(conn, who)
        dek = await crypto.data_key(conn, kek, who.user_id) if rows else b""
        prefs = await default_preferences(conn, kek, who.workspace_id) or {}
    items = [evidence_out(dek, who, row) for row in rows]
    skills = [s for s in prefs.get("skills") or [] if isinstance(s, str)]
    return EvidenceListOut(
        items=items,
        proof=proof_levels(items, skills),
        drafts=sum(not item.verified for item in items),
    )


async def create(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, body: EvidenceIn
) -> EvidenceOut:
    """Typed by the person: their own words, so it counts as confirmed."""
    row_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)
        await conn.execute(
            "INSERT INTO evidence (id, workspace_id, user_id, origin, verified, body_enc)"
            " VALUES (%s, %s, %s, 'typed', true, %s)",
            (
                row_id,
                who.workspace_id,
                who.user_id,
                _seal(dek, who, row_id, body.model_dump(mode="json")),
            ),
        )
        return evidence_out(dek, who, (await evidence_rows(conn, who, row_id))[0])


async def update(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    row_id: UUID,
    body: EvidencePatch,
    version: int | None,
) -> EvidenceOut:
    sent = body.model_dump(mode="json", exclude_unset=True)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await evidence_rows(conn, who, row_id, lock=True)
        if not rows:
            raise NotFoundError
        check_version(version, rows[0]["version"])
        dek = await crypto.data_key(conn, kek, who.user_id)
        current = evidence_out(dek, who, dict(rows[0]))
        story = current.model_dump(mode="json", include=_STORY_FIELDS) | {
            k: v for k, v in sent.items() if k in _STORY_FIELDS
        }
        if not (story.get("action") or story.get("built")):
            EvidenceIn.model_validate(story)  # raises the same 422 as a new item
        # A null "verified" keeps what is there; only true or false changes it.
        verified = v if (v := sent.get("verified")) is not None else current.verified
        await conn.execute(
            "UPDATE evidence SET body_enc = %s, verified = %s, version = version + 1,"
            " updated_at = now() WHERE workspace_id = %s AND id = %s",
            (_seal(dek, who, row_id, story), bool(verified), who.workspace_id, row_id),
        )
        return evidence_out(dek, who, (await evidence_rows(conn, who, row_id))[0])


async def delete(pool: AsyncConnectionPool, who: Principal, row_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM evidence WHERE workspace_id = %s AND user_id = %s AND id = %s"
            " RETURNING id",
            (who.workspace_id, who.user_id, row_id),
        )
        if await cur.fetchone() is None:
            raise NotFoundError


async def export_evidence(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> list[dict[str, Any]]:
    """Every item, opened, for "Download everything"."""
    found = await list_evidence(pool, kek, who)
    return [item.model_dump(mode="json") for item in found.items]
