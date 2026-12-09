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
from careeros_api.contacts.linkedin_export import (
    NotConnectionsError,
    Row,
    match_key,
    read_connections,
)
from careeros_api.contacts.schemas import (
    PRIVATE,
    REQUIRED,
    ImportCounts,
    ImportPreviewOut,
    ImportResultOut,
    ImportRowOut,
    ImportStatus,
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
from careeros_api.platform.errors import AppError, ConflictError, NotFoundError
from careeros_api.platform.net import site_link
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
    values["linkedin_url"] = _linkedin(values["linkedin_url"])
    contact_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _check_applications(conn, who.workspace_id, values["application_ids"])
        dek = await crypto.data_key(conn, kek, who.user_id)
        where = (who.workspace_id, who.user_id, contact_id)
        values |= {
            "id": contact_id,
            "workspace_id": who.workspace_id,
            "user_id": who.user_id,
            "source": "manual",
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
        wanted["linkedin_url"] = _linkedin(wanted["linkedin_url"])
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


async def names_of(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, contact_ids: list[UUID]
) -> dict[UUID, str]:
    """contact id → name, opened, for lists of things on contacts; other ids are left out."""
    rows = [await repo.get(conn, workspace_id, i) for i in dict.fromkeys(contact_ids)]
    found = [row for row in rows if row]
    return {p.id: p.name for p in await _opened(conn, kek, workspace_id, found)}


async def linked_application_ids(
    conn: AsyncConnection, workspace_id: UUID, contact_id: UUID
) -> list[UUID]:
    return [app_id for _, app_id in await repo.links(conn, workspace_id, [contact_id])]


async def preview_linkedin(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, raw: bytes
) -> ImportPreviewOut:
    """What Confirm would do with this Connections.csv. Nothing is stored."""
    rows, has_contact_columns = _read(raw)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        statuses = await _sort(conn, kek, who.workspace_id, rows)
    items = [
        ImportRowOut(
            line=r.line,
            status=status,
            name=r.name,
            company=r.company,
            title=r.title,
            email=r.email,
            linkedin_url=r.linkedin_url,
            reason=r.reason
            or ("Already a contact, or earlier in this file." if status == "existing" else None),
        )
        for r, status in zip(rows, statuses, strict=True)
    ]
    return ImportPreviewOut(
        rows=items, counts=_counts(statuses), has_contact_columns=has_contact_columns
    )


async def import_linkedin(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, raw: bytes
) -> ImportResultOut:
    """Makes the new rows contacts (source linkedin_export, role other), in one transaction."""
    rows, _ = _read(raw)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.lock_workspace_import(conn, who.workspace_id)
        statuses = await _sort(conn, kek, who.workspace_id, rows)
        dek = await crypto.data_key(conn, kek, who.user_id)
        for row, status in zip(rows, statuses, strict=True):
            if status != "new" or row.person is None:
                continue
            contact_id = uuid7()
            values = row.person.model_dump() | {
                "id": contact_id,
                "workspace_id": who.workspace_id,
                "user_id": who.user_id,
                "source": "linkedin_export",
            }
            values["private_enc"] = _seal(dek, (who.workspace_id, who.user_id, contact_id), values)
            await repo.insert(conn, values)
    counts = _counts(statuses)
    return ImportResultOut(created=counts.new, existing=counts.existing, bad=counts.bad)


def _read(raw: bytes) -> tuple[list[Row], bool]:
    try:
        return read_connections(raw)
    except NotConnectionsError as exc:
        raise PersonNotValidError("file", str(exc)) from None


async def _sort(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, rows: list[Row]
) -> list[ImportStatus]:
    """new, existing (same LinkedIn page or email as a contact, or an earlier row) or bad."""
    # shortcut: opens every contact of the workspace; fine for a few thousand, index keys if more.
    known = await _opened(
        conn, kek, workspace_id, await repo.list_page(conn, workspace_id, None, 1_000_000)
    )
    seen = {match_key(p.linkedin_url) for p in known if p.linkedin_url}
    seen |= {p.email.casefold() for p in known if p.email}
    seen |= {_name_key(p.name, p.company) for p in known}
    out: list[ImportStatus] = []
    for row in rows:
        keys = {match_key(row.linkedin_url)} if row.linkedin_url else set()
        keys |= {row.email.casefold()} if row.email else set()
        # Without a link or an email, the same name at the same company is the same person.
        keys = keys or {_name_key(row.name, row.company)}
        if row.person is None:
            out.append("bad")
        elif keys & seen:
            out.append("existing")
        else:
            out.append("new")
            seen |= keys
    return out


def _name_key(name: str, company: str | None) -> str:
    return f"{name.casefold()}|{(company or '').casefold()}"


def _counts(statuses: list[ImportStatus]) -> ImportCounts:
    return ImportCounts(**{s: statuses.count(s) for s in ("new", "existing", "bad")})


def _linkedin(link: str | None) -> str | None:
    """Public http(s) on linkedin.com, stored as the browser will read it."""
    return None if link is None else site_link(link, "linkedin_url", "linkedin.com")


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
