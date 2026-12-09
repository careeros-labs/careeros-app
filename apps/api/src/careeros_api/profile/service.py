"""Profiles, their preferences (stored as versioned facts) and resume uploads.

Resume files and text, and the work status, are stored sealed with the owner's data key
(platform/crypto.py) and opened only here, when the API needs them.
"""

import hashlib
import json
from typing import Any
from uuid import UUID, uuid7

import anyio
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ConsentRequiredError, NotFoundError
from careeros_api.profile import repo
from careeros_api.profile.resume_text import file_type, text_lines
from careeros_api.profile.schemas import (
    Preferences,
    ProfileOut,
    ResumeLine,
    ResumeLinesOut,
    ResumeOut,
)

PREFIX = "pref."
# Immigration status is sensitive data, so its value is sealed. The
# consent stays readable: a dated yes/no that says nothing about the status, and is the proof of
# the person's OK.
SEALED_KEYS = frozenset({"pref.work_status"})


async def list_profiles(pool: AsyncConnectionPool, who: Principal) -> list[ProfileOut]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return [ProfileOut(**row) for row in await repo.list_profiles(conn, who.workspace_id)]


async def create_profile(pool: AsyncConnectionPool, who: Principal, name: str) -> ProfileOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return ProfileOut(**await repo.create_profile(conn, who.workspace_id, who.user_id, name))


async def rename_profile(
    pool: AsyncConnectionPool, who: Principal, profile_id: UUID, name: str
) -> ProfileOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.rename_profile(conn, who.workspace_id, profile_id, name)
    if row is None:
        raise NotFoundError
    return ProfileOut(**row)


async def get_preferences(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID
) -> Preferences:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner)
    return Preferences.model_validate(
        {key.removeprefix(PREFIX): value for key, (_, _, value) in facts.items()}
    )


async def put_preferences(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID, wanted: Preferences
) -> Preferences:
    """Writes a new fact version only for values that changed; history stays complete, except
    that withdrawing the work status deletes every earlier status and consent version."""
    if wanted.work_status is not None and not wanted.work_status_consent:
        raise ConsentRequiredError
    new_values = wanted.model_dump(mode="json")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        if wanted.work_status is None:
            await repo.forget_work_status(conn, who.workspace_id, profile_id)
        current = await _open_facts(conn, kek, who.workspace_id, profile_id, owner)
        dek = None
        for name, value in new_values.items():
            key = PREFIX + name
            existing = current.get(key)
            if existing is not None and existing[2] == value:
                continue
            fact_id, stored, sealed = uuid7(), value, None
            if key in SEALED_KEYS and value is not None:
                dek = dek or await crypto.data_key(conn, kek, owner)
                ad = _fact_ad(who.workspace_id, owner, fact_id)
                stored, sealed = None, crypto.seal(dek, json.dumps(value).encode(), ad)
            previous = (existing[0], existing[1]) if existing else None
            await repo.add_fact_version(
                conn,
                (who.workspace_id, profile_id, who.user_id),
                (fact_id, key, stored, sealed),
                previous,
            )
    return Preferences.model_validate(new_values)


async def upload_resume(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, filename: str, body: bytes
) -> tuple[ResumeOut, bool]:
    """Returns the resume and whether it is new; the same file twice is stored once."""
    kind = file_type(body)
    lines = await anyio.to_thread.run_sync(text_lines, body, kind)
    resume_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)
        mark = crypto.file_mac(dek, body)
        found = await repo.find_resume(conn, who.workspace_id, mark, hashlib.sha256(body).digest())
        if found is not None:
            return _resume(found).model_copy(update={"already_uploaded": True}), False
        where = (who.workspace_id, who.user_id, resume_id)
        saved = await repo.add_resume(
            conn,
            {
                "id": resume_id,
                "workspace_id": who.workspace_id,
                "user_id": who.user_id,
                "filename": (filename or "resume")[:200],
                "content_type": kind,
                "size_bytes": len(body),
                "sha256": mark,
                "body_enc": crypto.seal(dek, body, _resume_ad("body", *where)),
                "text_enc": crypto.seal(dek, "\n".join(lines).encode(), _resume_ad("text", *where)),
                "line_count": len(lines),
            },
        )
    return _resume(saved), True


async def list_resumes(pool: AsyncConnectionPool, who: Principal) -> list[ResumeOut]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return [_resume(row) for row in await repo.list_resumes(conn, who.workspace_id)]


async def resume_lines(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, resume_id: UUID
) -> ResumeLinesOut:
    """Numbered lines: the parser and the review screen both point at lines by number."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.resume_text(conn, who.workspace_id, resume_id)
        if found is None:
            raise NotFoundError
        owner, text, sealed = found
        if sealed is not None:
            dek = await crypto.data_key(conn, kek, owner)
            ad = _resume_ad("text", who.workspace_id, owner, resume_id)
            text = crypto.unseal(dek, sealed, ad).decode()
    lines = text.split("\n") if text else []
    return ResumeLinesOut(lines=[ResumeLine(n=n, text=line) for n, line in enumerate(lines, 1)])


def _resume(row: dict[str, Any]) -> ResumeOut:
    return ResumeOut(**row, scanned=row["line_count"] == 0)


async def default_preferences(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID
) -> dict[str, Any] | None:
    """The default profile's preferences as JSON, or None when the user has no profile yet."""
    found = await repo.default_profile(conn, workspace_id)
    if found is None:
        return None
    profile_id, owner = found
    facts = await _open_facts(conn, kek, workspace_id, profile_id, owner)
    return {key.removeprefix(PREFIX): value for key, (_, _, value) in facts.items()}


async def encrypt_existing(pool: AsyncConnectionPool, kek: Kek) -> tuple[int, int]:
    """Seals rows stored in plain before encryption existed; returns (resumes, facts) sealed.
    Safe to run again: sealed rows are skipped. Each person is one transaction."""
    async with pool.connection() as conn:
        owners = await repo.plaintext_owners(conn)
    resumes = facts = 0
    for workspace_id, user_id in owners:
        async with scoped_tx(pool, user_id=user_id, workspace_id=workspace_id) as conn:
            dek = await crypto.data_key(conn, kek, user_id)
            for resume_id, body, text in await repo.plain_resumes(conn, workspace_id, user_id):
                where = (workspace_id, user_id, resume_id)
                sealed = (
                    crypto.seal(dek, body, _resume_ad("body", *where)),
                    crypto.seal(dek, text.encode(), _resume_ad("text", *where)),
                )
                await repo.seal_resume(conn, resume_id, sealed, crypto.file_mac(dek, body))
                resumes += 1
            for key in SEALED_KEYS:
                for fact_id, value in await repo.plain_facts(conn, workspace_id, user_id, key):
                    ad = _fact_ad(workspace_id, user_id, fact_id)
                    await repo.seal_fact(
                        conn, fact_id, crypto.seal(dek, json.dumps(value).encode(), ad)
                    )
                    facts += 1
    return resumes, facts


async def _open_facts(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, profile_id: UUID, owner: UUID
) -> dict[str, tuple[UUID, int, Any]]:
    """key → (fact id, version, value) with sealed values opened; the key is read only if needed."""
    dek = None
    opened = {}
    found = await repo.current_facts(conn, workspace_id, profile_id, PREFIX)
    for key, (fact_id, version, value, sealed) in found.items():
        if sealed is not None:
            dek = dek or await crypto.data_key(conn, kek, owner)
            plain = crypto.unseal(dek, sealed, _fact_ad(workspace_id, owner, fact_id))
            value = json.loads(plain)
        opened[key] = (fact_id, version, value)
    return opened


def _fact_ad(workspace_id: UUID, owner: UUID, fact_id: UUID) -> bytes:
    return crypto.bound_to("profile_facts", "value", workspace_id, owner, fact_id)


def _resume_ad(column: str, workspace_id: UUID, owner: UUID, resume_id: UUID) -> bytes:
    return crypto.bound_to("resumes", column, workspace_id, owner, resume_id)
