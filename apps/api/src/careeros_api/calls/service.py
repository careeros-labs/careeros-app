"""Call desk: log a call with a contact, list calls, mark promises done, and the briefing.

Notes, what the user told the other side and promise texts are sealed with the data key of the
contact's owner (platform/crypto.py) and opened only here.
"""

import json
from datetime import date
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import applications_by_id, jobs_of
from careeros_api.calls import repo
from careeros_api.calls.schemas import (
    PRIVATE,
    BriefingOut,
    CallIn,
    CallListOut,
    CallOut,
    PromiseOut,
    ToldOut,
    ToldSummary,
)
from careeros_api.contacts import LinkedApplication, contact_owner, linked_application_ids
from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AppError,
    ConflictError,
    IdempotencyKeyReusedError,
    NotFoundError,
)

# shortcut: the newest 100 calls per contact; page them when someone talks to one person more.
CALLS_SHOWN = 100


class CallNotValidError(AppError):
    """Same body as a request validation error, for rules the schema cannot check."""

    status = 422
    code = "validation_failed"
    message = "Some fields are not valid."

    def __init__(self, field: str, msg: str) -> None:
        super().__init__(fields=[{"loc": ["body", field], "msg": msg}])


async def log(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    contact_id: UUID,
    body: CallIn,
    key: UUID | None,
) -> tuple[CallOut, bool]:
    """Returns the call and whether it is new: a repeated Idempotency-Key gives the first call."""
    values = body.model_dump()
    call_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await _owner(conn, who, contact_id)
        found = await jobs_of(conn, who.workspace_id, values["application_ids"])
        if set(values["application_ids"]) - found.keys():
            raise CallNotValidError("application_ids", "not an application of yours")
        dek = await crypto.data_key(conn, kek, owner)
        private = json.dumps({k: values[k] for k in PRIVATE}).encode()
        added = await repo.insert_call(
            conn,
            values
            | {
                "id": call_id,
                "workspace_id": who.workspace_id,
                "user_id": owner,
                "contact_id": contact_id,
                "private_enc": crypto.seal(dek, private, _ad("calls", who, owner, call_id)),
                "idempotency_key": key,
            },
        )
        if not added:
            return await _replayed(conn, kek, who, contact_id, body, key), False
        await repo.insert_links(conn, who.workspace_id, owner, call_id, values["application_ids"])
        await repo.insert_promises(conn, _sealed_promises(dek, who, owner, call_id, values))
        row = await repo.get_call(conn, who.workspace_id, call_id)
        if row is None:
            raise RuntimeError("call vanished inside its transaction")
        return (await _opened(conn, kek, who, [row]))[0], True


def _sealed_promises(
    dek: bytes, who: Principal, owner: UUID, call_id: UUID, values: dict[str, Any]
) -> list[dict[str, Any]]:
    out = []
    for promise in values["promises"]:
        promise_id = uuid7()
        text = json.dumps({"text": promise["text"]}).encode()
        out.append(
            promise
            | {
                "id": promise_id,
                "workspace_id": who.workspace_id,
                "user_id": owner,
                "call_id": call_id,
                "private_enc": crypto.seal(dek, text, _ad("promises", who, owner, promise_id)),
            }
        )
    return out


async def _replayed(
    conn: AsyncConnection,
    kek: Kek,
    who: Principal,
    contact_id: UUID,
    body: CallIn,
    key: UUID | None,
) -> CallOut:
    """The call first logged with this key; 422 when this request is not the same one."""
    row = await repo.call_by_key(conn, who.workspace_id, key) if key else None
    if row is None:
        raise RuntimeError("call with this key vanished")
    first = (await _opened(conn, kek, who, [row]))[0]
    asked = (
        contact_id,
        body.called_at,
        body.notes,
        body.told_rate,
        body.told_availability,
        body.rtr_given,
        sorted(body.application_ids),
        [(p.who_owes, p.text, p.due_on) for p in body.promises],
    )
    stored = (
        first.contact_id,
        first.called_at,
        first.notes,
        first.told_rate,
        first.told_availability,
        first.rtr_given,
        sorted(a.application_id for a in first.applications),
        [(p.who_owes, p.text, p.due_on) for p in first.promises],
    )
    if asked != stored:
        raise IdempotencyKeyReusedError
    return first


async def calls(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, contact_id: UUID
) -> CallListOut:
    """Newest first."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _owner(conn, who, contact_id)
        rows = await repo.calls_of(conn, who.workspace_id, contact_id, CALLS_SHOWN)
        return CallListOut(items=await _opened(conn, kek, who, rows))


async def every_call(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> list[CallOut]:
    """All the workspace's calls, newest first, for the data export."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.calls_of(conn, who.workspace_id, None, 1_000_000)
        return await _opened(conn, kek, who, rows)


async def briefing(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, contact_id: UUID
) -> BriefingOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _owner(conn, who, contact_id)
        rows = await repo.calls_of(conn, who.workspace_id, contact_id, CALLS_SHOWN)
        opened = await _opened(conn, kek, who, rows)
        linked = await linked_application_ids(conn, who.workspace_id, contact_id)
        talked = [a.application_id for call in opened for a in call.applications]
        ids = list(dict.fromkeys(linked + talked))
        found = await applications_by_id(conn, who.workspace_id, ids)
        waiting = [
            await _promise(conn, kek, who, row)
            for row in await repo.open_promises(conn, who.workspace_id, contact_id)
        ]
    waiting.sort(key=lambda p: (p.due_on or date.max, p.created_at))
    return BriefingOut(
        applications=[found[i] for i in ids if i in found],
        last_call=opened[0] if opened else None,
        open_promises=waiting,
        told=ToldSummary(
            rate=told(opened, "told_rate"), availability=told(opened, "told_availability")
        ),
    )


def told(calls_newest_first: list[CallOut], field: str) -> ToldOut | None:
    """The newest value said, and the last different one said before it.
    Ported from careeros inbox/calls.py (told), for one contact."""
    said = [(c, getattr(c, field)) for c in calls_newest_first if getattr(c, field)]
    if not said:
        return None
    last, value = said[0]
    before = next((v for _, v in said[1:] if v.casefold() != value.casefold()), None)
    return ToldOut(value=value, called_at=last.called_at, before=before)


async def mark_promise(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, promise_id: UUID, version: int, done: bool
) -> PromiseOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        result = await repo.set_done(conn, who.workspace_id, promise_id, version, done)
        if result == "missing":
            raise NotFoundError
        if result == "stale":
            raise ConflictError
        row = await repo.get_promise(conn, who.workspace_id, promise_id)
        if row is None:
            raise RuntimeError("promise vanished during its update")
        return await _promise(conn, kek, who, row)


async def remove(pool: AsyncConnectionPool, who: Principal, call_id: UUID, version: int) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        result = await repo.delete_call(conn, who.workspace_id, call_id, version)
    if result == "missing":
        raise NotFoundError
    if result == "stale":
        raise ConflictError


async def _owner(conn: AsyncConnection, who: Principal, contact_id: UUID) -> UUID:
    owner = await contact_owner(conn, who.workspace_id, contact_id)
    if owner is None:
        raise NotFoundError
    return owner


async def _opened(
    conn: AsyncConnection, kek: Kek, who: Principal, rows: list[dict[str, Any]]
) -> list[CallOut]:
    ids = [row["id"] for row in rows]
    pairs = await repo.links(conn, who.workspace_id, ids)
    jobs = await jobs_of(conn, who.workspace_id, list({app_id for _, app_id in pairs}))
    promises = [
        await _promise(conn, kek, who, p)
        for p in await repo.promises_of(conn, who.workspace_id, ids)
    ]
    out = []
    for row in rows:
        # shortcut: one data-key read per row; fine for one person's calls, cache it if lists grow.
        dek = await crypto.data_key(conn, kek, row["user_id"])
        ad = _ad("calls", who, row["user_id"], row["id"])
        private = json.loads(crypto.unseal(dek, row["private_enc"], ad))
        out.append(
            CallOut(
                **{k: v for k, v in row.items() if k in CallOut.model_fields},
                **private,
                applications=[
                    LinkedApplication(application_id=app_id, job=jobs[app_id])
                    for call_id, app_id in pairs
                    if call_id == row["id"] and app_id in jobs
                ],
                promises=[p for p in promises if p.call_id == row["id"]],
            )
        )
    return out


async def _promise(
    conn: AsyncConnection, kek: Kek, who: Principal, row: dict[str, Any]
) -> PromiseOut:
    dek = await crypto.data_key(conn, kek, row["user_id"])
    ad = _ad("promises", who, row["user_id"], row["id"])
    private = json.loads(crypto.unseal(dek, row["private_enc"], ad))
    return PromiseOut(**{k: v for k, v in row.items() if k in PromiseOut.model_fields}, **private)


def _ad(table: str, who: Principal, owner: UUID, row_id: UUID) -> bytes:
    return crypto.bound_to(table, "private_enc", who.workspace_id, owner, row_id)
