"""Profiles, their preferences (stored as versioned facts) and resume uploads."""

import hashlib
from typing import Any
from uuid import UUID

import anyio
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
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
    pool: AsyncConnectionPool, who: Principal, profile_id: UUID
) -> Preferences:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.profile_exists(conn, who.workspace_id, profile_id):
            raise NotFoundError
        facts = await repo.current_facts(conn, who.workspace_id, profile_id, PREFIX)
    return Preferences.model_validate(
        {key.removeprefix(PREFIX): value for key, (_, _, value) in facts.items()}
    )


async def put_preferences(
    pool: AsyncConnectionPool, who: Principal, profile_id: UUID, wanted: Preferences
) -> Preferences:
    """Writes a new fact version only for values that changed; history stays complete. The
    consent is a fact of its own, so its date is kept."""
    if wanted.work_status is not None and not wanted.work_status_consent:
        raise ConsentRequiredError
    new_values = wanted.model_dump(mode="json")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.profile_exists(conn, who.workspace_id, profile_id):
            raise NotFoundError
        current = await repo.current_facts(conn, who.workspace_id, profile_id, PREFIX)
        owner = (who.workspace_id, profile_id, who.user_id)
        for name, value in new_values.items():
            key = PREFIX + name
            existing = current.get(key)
            if existing is not None and existing[2] == value:
                continue
            previous = (existing[0], existing[1]) if existing else None
            await repo.add_fact_version(conn, owner, key, value, previous)
    return Preferences.model_validate(new_values)


async def upload_resume(
    pool: AsyncConnectionPool, who: Principal, filename: str, body: bytes
) -> tuple[ResumeOut, bool]:
    """Returns the resume and whether it is new; the same file twice is stored once."""
    kind = file_type(body)
    lines = await anyio.to_thread.run_sync(text_lines, body, kind)
    digest = hashlib.sha256(body).digest()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.find_resume(conn, who.workspace_id, digest)
        if found is not None:
            return _resume(found).model_copy(update={"already_uploaded": True}), False
        saved = await repo.add_resume(
            conn,
            {
                "workspace_id": who.workspace_id,
                "user_id": who.user_id,
                "filename": (filename or "resume")[:200],
                "content_type": kind,
                "size_bytes": len(body),
                "sha256": digest,
                "body": body,
                "text": "\n".join(lines),
                "line_count": len(lines),
            },
        )
    return _resume(saved), True


async def list_resumes(pool: AsyncConnectionPool, who: Principal) -> list[ResumeOut]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return [_resume(row) for row in await repo.list_resumes(conn, who.workspace_id)]


async def resume_lines(
    pool: AsyncConnectionPool, who: Principal, resume_id: UUID
) -> ResumeLinesOut:
    """Numbered lines: the parser and the review screen both point at lines by number."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        text = await repo.resume_text(conn, who.workspace_id, resume_id)
    if text is None:
        raise NotFoundError
    lines = text.split("\n") if text else []
    return ResumeLinesOut(lines=[ResumeLine(n=n, text=line) for n, line in enumerate(lines, 1)])


def _resume(row: dict[str, Any]) -> ResumeOut:
    return ResumeOut(**row, scanned=row["line_count"] == 0)


async def default_preferences(conn: AsyncConnection, workspace_id: UUID) -> dict[str, Any] | None:
    """The default profile's preferences as JSON, or None when the user has no profile yet."""
    profile_id = await repo.default_profile_id(conn, workspace_id)
    if profile_id is None:
        return None
    facts = await repo.current_facts(conn, workspace_id, profile_id, PREFIX)
    return {key.removeprefix(PREFIX): value for key, (_, _, value) in facts.items()}
