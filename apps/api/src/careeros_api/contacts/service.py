"""Contacts: add, read, list, change, remove, and link to applications.

Name, company, title, email, phone, LinkedIn link, notes and tags are sealed together with the
data key of the contact's owner (platform/crypto.py) and opened only here.
"""

import json
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import jobs_of
from careeros_api.contacts import repo
from careeros_api.contacts.schemas import (
    PRIVATE,
    REQUIRED,
    LinkedApplication,
    PersonIn,
    PersonListOut,
    PersonOut,
    PersonUpdateIn,
)
from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    UrlNotAllowedError,
)
from careeros_api.platform.net import check_link
from careeros_api.platform.pagination import read_cursor, write_cursor


class PersonNotValidError(AppError):
    """Same body as a request validation error, for rules the schema cannot check."""

    status = 422
    code = "validation_failed"
    message = "Some fields are not valid."

    def __init__(self, field: str, msg: str) -> None:
        super().__init__(fields=[{"loc": ["body", field], "msg": msg}])


async def add(pool: AsyncConnectionPool, kek: Kek, who: Principal, body: PersonIn) -> PersonOut:
    values = body.model_dump()
    _check_linkedin(values["linkedin_url"])
    contact_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _check_applications(conn, who.workspace_id, values["application_ids"])
        dek = await crypto.data_key(conn, kek, who.user_id)
        where = (who.workspace_id, who.user_id, contact_id)
        values |= {
            "id": contact_id,
            "workspace_id": who.workspace_id,
            "user_id": who.user_id,
            "private_enc": _seal(dek, where, values),
        }
        await repo.insert(conn, values)
        await repo.replace_links(conn, *where, values["application_ids"])
        return (await _opened(conn, kek, who.workspace_id, [await _row(conn, who, contact_id)]))[0]


async def get(pool: AsyncConnectionPool, kek: Kek, who: Principal, contact_id: UUID) -> PersonOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return (await _opened(conn, kek, who.workspace_id, [await _row(conn, who, contact_id)]))[0]


async def list_people(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, cursor: str | None, limit: int
) -> PersonListOut:
    """Newest first."""
    after = read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_page(conn, who.workspace_id, after, limit + 1)
        page = rows[:limit]
        items = await _opened(conn, kek, who.workspace_id, page)
    last = page[-1] if page and len(rows) > limit else None
    return PersonListOut(
        items=items,
        next_cursor=write_cursor(last["created_at"], last["id"]) if last else None,
    )


async def change(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    contact_id: UUID,
    version: int,
    body: PersonUpdateIn,
) -> PersonOut:
    wanted = body.model_dump(include=body.model_fields_set)
    for name in REQUIRED:
        if name in wanted and wanted[name] is None:
            raise PersonNotValidError(name, "cannot be empty")
    if "linkedin_url" in wanted:
        _check_linkedin(wanted["linkedin_url"])
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, contact_id, for_update=True)
        if row is None:
            raise NotFoundError
        if row["version"] != version:
            raise ConflictError
        current = (await _opened(conn, kek, who.workspace_id, [row]))[0]
        values = current.model_dump() | wanted
        where = (who.workspace_id, row["user_id"], contact_id)
        if "application_ids" in wanted:
            await _check_applications(conn, who.workspace_id, wanted["application_ids"])
            await repo.replace_links(conn, *where, wanted["application_ids"])
        dek = await crypto.data_key(conn, kek, row["user_id"])
        values["private_enc"] = _seal(dek, where, values)
        await repo.update(conn, who.workspace_id, values)
        return (await _opened(conn, kek, who.workspace_id, [await _row(conn, who, contact_id)]))[0]


async def remove(pool: AsyncConnectionPool, who: Principal, contact_id: UUID, version: int) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        result = await repo.delete(conn, who.workspace_id, contact_id, version)
    if result == "missing":
        raise NotFoundError
    if result == "stale":
        raise ConflictError


async def contact_owner(conn: AsyncConnection, workspace_id: UUID, contact_id: UUID) -> UUID | None:
    """For modules that hang rows on a contact: its owner, or None when it is not here."""
    row = await repo.get(conn, workspace_id, contact_id)
    return row["user_id"] if row else None


async def linked_application_ids(
    conn: AsyncConnection, workspace_id: UUID, contact_id: UUID
) -> list[UUID]:
    return [app_id for _, app_id in await repo.links(conn, workspace_id, [contact_id])]


def _check_linkedin(link: str | None) -> None:
    """Public http(s) on linkedin.com; same shape as profile/service.py:_check_link."""
    if link is None:
        return
    try:
        host = check_link(link).host  # no DNS: the link is only stored and shown
    except UrlNotAllowedError as exc:
        raise UrlNotAllowedError(field="linkedin_url", **exc.details) from None
    if host != "linkedin.com" and not host.endswith(".linkedin.com"):
        raise UrlNotAllowedError(field="linkedin_url", reason="only linkedin.com links")


async def _check_applications(
    conn: AsyncConnection, workspace_id: UUID, application_ids: list[UUID]
) -> None:
    found = await jobs_of(conn, workspace_id, application_ids)
    if set(application_ids) - found.keys():
        raise PersonNotValidError("application_ids", "not an application of yours")


async def _row(conn: AsyncConnection, who: Principal, contact_id: UUID) -> dict[str, Any]:
    row = await repo.get(conn, who.workspace_id, contact_id)
    if row is None:
        raise NotFoundError
    return row


def _seal(dek: bytes, where: tuple[UUID, UUID, UUID], values: dict[str, Any]) -> bytes:
    private = json.dumps({name: values[name] for name in PRIVATE}).encode()
    return crypto.seal(dek, private, _ad(*where))


async def _opened(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, rows: list[dict[str, Any]]
) -> list[PersonOut]:
    ids = [row["id"] for row in rows]
    pairs = await repo.links(conn, workspace_id, ids)
    jobs = await jobs_of(conn, workspace_id, list({app_id for _, app_id in pairs}))
    out = []
    for row in rows:
        # shortcut: one data-key read per row; fine for a page of contacts, cache it if lists grow.
        dek = await crypto.data_key(conn, kek, row["user_id"])
        ad = _ad(workspace_id, row["user_id"], row["id"])
        private = json.loads(crypto.unseal(dek, row["private_enc"], ad))
        linked = [
            LinkedApplication(application_id=app_id, job=jobs[app_id])
            for contact_id, app_id in pairs
            if contact_id == row["id"] and app_id in jobs
        ]
        fields = {k: v for k, v in row.items() if k in PersonOut.model_fields}
        out.append(PersonOut(**fields, **private, applications=linked))
    return out


def _ad(workspace_id: UUID, owner: UUID, contact_id: UUID) -> bytes:
    return crypto.bound_to("contacts", "private_enc", workspace_id, owner, contact_id)
