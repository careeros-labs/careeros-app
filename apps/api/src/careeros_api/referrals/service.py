"""Referral ledger: record an ask on a contact, list asks, move them on.

The company and the note are sealed with the data key of the contact's owner (platform/crypto.py)
and opened only here.
"""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import jobs_of
from careeros_api.contacts import LinkedApplication, contact_owner, names_of
from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, ConflictError, NotFoundError
from careeros_api.referrals import repo
from careeros_api.referrals.schemas import (
    PRIVATE,
    ContactRef,
    ReferralIn,
    ReferralListOut,
    ReferralOut,
    ReferralUpdateIn,
    RepeatCheckOut,
)

# shortcut: the newest 200 asks; page them when someone asks more people than that.
SHOWN = 200
REPEAT_DAYS = 30


class ReferralNotValidError(AppError):
    """Same body as a request validation error, for rules the schema cannot check."""

    status = 422
    code = "validation_failed"
    message = "Some fields are not valid."

    def __init__(self, field: str, msg: str) -> None:
        super().__init__(fields=[{"loc": ["body", field], "msg": msg}])


async def ask(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, contact_id: UUID, body: ReferralIn
) -> ReferralOut:
    values = body.model_dump()
    referral_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await contact_owner(conn, who.workspace_id, contact_id)
        if owner is None:
            raise NotFoundError
        app_id = values["application_id"]
        if app_id and not await jobs_of(conn, who.workspace_id, [app_id]):
            raise ReferralNotValidError("application_id", "not an application of yours")
        dek = await crypto.data_key(conn, kek, owner)
        values |= {
            "id": referral_id,
            "workspace_id": who.workspace_id,
            "user_id": owner,
            "contact_id": contact_id,
            "private_enc": _seal(dek, (who.workspace_id, owner, referral_id), values),
        }
        await repo.insert(conn, values)
        return await _one(conn, kek, who, referral_id)


async def repeat_check(
    pool: AsyncConnectionPool, who: Principal, contact_id: UUID, on: date | None
) -> RepeatCheckOut:
    """Was this person asked in the 30 days up to `on` (default today)? A warning only."""
    day = on or datetime.now(UTC).date()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if await contact_owner(conn, who.workspace_id, contact_id) is None:
            raise NotFoundError
        since = day - timedelta(days=REPEAT_DAYS - 1)
        recent = await repo.newest_ask_between(conn, who.workspace_id, contact_id, since, day)
    return RepeatCheckOut(
        recent_ask_on=recent, ask_again_on=recent and recent + timedelta(days=REPEAT_DAYS)
    )


async def referrals(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    contact_id: UUID | None,
    open_only: bool,
) -> ReferralListOut:
    """Newest ask first; open = waiting for an answer, or a thank-you still to send."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if contact_id and await contact_owner(conn, who.workspace_id, contact_id) is None:
            raise NotFoundError
        rows = await repo.listed(conn, who.workspace_id, contact_id, open_only, SHOWN)
        return ReferralListOut(items=await _opened(conn, kek, who, rows))


async def every_referral(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> list[ReferralOut]:
    """All the workspace's asks, for the data export."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.listed(conn, who.workspace_id, None, False, 1_000_000)
        return await _opened(conn, kek, who, rows)


async def change(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    referral_id: UUID,
    version: int,
    body: ReferralUpdateIn,
) -> ReferralOut:
    wanted = body.model_dump(include=body.model_fields_set)
    for name in ("status", "thanked"):
        if name in wanted and wanted[name] is None:
            raise ReferralNotValidError(name, "cannot be empty")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, referral_id, for_update=True)
        if row is None:
            raise NotFoundError
        if row["version"] != version:
            raise ConflictError
        values = (await _opened(conn, kek, who, [row]))[0].model_dump() | wanted
        if "thanked" in wanted:
            stamp = row["thanked_at"] or datetime.now(UTC)
            values["thanked_at"] = stamp if wanted["thanked"] else None
        dek = await crypto.data_key(conn, kek, row["user_id"])
        values["private_enc"] = _seal(dek, (who.workspace_id, row["user_id"], referral_id), values)
        await repo.update(conn, who.workspace_id, values)
        return await _one(conn, kek, who, referral_id)


async def _one(conn: AsyncConnection, kek: Kek, who: Principal, referral_id: UUID) -> ReferralOut:
    row = await repo.get(conn, who.workspace_id, referral_id)
    if row is None:
        raise RuntimeError("referral vanished inside its transaction")
    return (await _opened(conn, kek, who, [row]))[0]


def _seal(dek: bytes, where: tuple[UUID, UUID, UUID], values: dict[str, Any]) -> bytes:
    private = json.dumps({name: values[name] for name in PRIVATE}).encode()
    return crypto.seal(dek, private, _ad(*where))


async def _opened(
    conn: AsyncConnection, kek: Kek, who: Principal, rows: list[dict[str, Any]]
) -> list[ReferralOut]:
    names = await names_of(conn, kek, who.workspace_id, [r["contact_id"] for r in rows])
    app_ids = [r["application_id"] for r in rows if r["application_id"]]
    jobs = await jobs_of(conn, who.workspace_id, app_ids)
    out = []
    for row in rows:
        # shortcut: one data-key read per row; fine for a page of asks, cache it if lists grow.
        dek = await crypto.data_key(conn, kek, row["user_id"])
        ad = _ad(who.workspace_id, row["user_id"], row["id"])
        private = json.loads(crypto.unseal(dek, row["private_enc"], ad))
        app_id = row["application_id"]
        out.append(
            ReferralOut(
                **{k: v for k, v in row.items() if k in ReferralOut.model_fields},
                **private,
                contact=ContactRef(id=row["contact_id"], name=names.get(row["contact_id"], "")),
                application=(
                    LinkedApplication(application_id=app_id, job=jobs[app_id])
                    if app_id in jobs
                    else None
                ),
            )
        )
    return out


def _ad(workspace_id: UUID, owner: UUID, referral_id: UUID) -> bytes:
    return crypto.bound_to("referral_asks", "private_enc", workspace_id, owner, referral_id)
