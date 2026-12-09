"""The RTR ledger and the double-submission check.

Two RTRs hold the same opening when the vendors differ and they name the same job, two postings
grouped as one opening, or the same end client with a similar title. Example: Apex holds "Python
Developer" at Example Bank; Blue Vendor's "Sr. Python Developer" there is warned, Blue's "Java
Developer" is not. A warning can be overridden with a reason; the reason is kept.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs.requisitions import norm_company, norm_title
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError, RtrConflictError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.rtr import repo
from careeros_api.rtr.schemas import RtrCheckIn, RtrCheckOut, RtrIn, RtrListOut, RtrOut, RtrPatch

DEFAULT_DAYS = 90
# Words that change the level, not the role: "Sr. Python Developer" is still a Python Developer.
_LEVEL_WORDS = {
    "sr",
    "senior",
    "jr",
    "junior",
    "lead",
    "principal",
    "staff",
    "i",
    "ii",
    "iii",
    "iv",
}


def _role_words(title: str) -> frozenset[str]:
    return frozenset(norm_title(title).split()) - _LEVEL_WORDS


def similar_titles(a: str, b: str) -> bool:
    """One title's role words all appear in the other: "Data Engineer" ~ "Senior Data Engineer
    AWS". Abbreviations do not match ("Dev" is not "Developer"), so only clear cases warn."""
    x, y = _role_words(a), _role_words(b)
    return bool(x and y) and (x <= y or y <= x)


def holds_same_opening(held: dict[str, Any], want: RtrCheckIn, requisition: UUID | None) -> bool:
    if held["vendor_key"] == norm_company(want.vendor):
        return False
    if want.job_id is not None and held["job_id"] == want.job_id:
        return True
    if requisition is not None and held["requisition_id"] == requisition:
        return True
    client = norm_company(want.end_client)
    return (
        bool(client)
        and held["end_client_key"] == client
        and similar_titles(held["title"], want.title)
    )


def _out(row: dict[str, Any]) -> RtrOut:
    return RtrOut(**row, client_unknown=row["end_client"] is None)


async def _holders(conn: Any, workspace_id: UUID, want: RtrCheckIn) -> list[dict[str, Any]]:
    requisition = None
    if want.job_id is not None:
        visible, requisition = await repo.job_requisition(conn, want.job_id)
        if not visible:
            raise NotFoundError
    return [
        r for r in await repo.active(conn, workspace_id) if holds_same_opening(r, want, requisition)
    ]


async def check(pool: AsyncConnectionPool, who: Principal, want: RtrCheckIn) -> RtrCheckOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        holders = await _holders(conn, who.workspace_id, want)
    return RtrCheckOut(conflicts=[_out(r) for r in holders], client_unknown=want.end_client is None)


async def create_rtr(pool: AsyncConnectionPool, who: Principal, want: RtrIn, key: UUID) -> RtrOut:
    # shortcut: a repeated key returns the first RTR even when the body differs; answer 422
    # idempotency_key_reused when a client is seen sending that.
    signed_at = want.signed_at or datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.lock_workspace(conn, who.workspace_id)
        if (earlier := await repo.by_key(conn, who.workspace_id, key)) is not None:
            return _out(earlier)
        holders = await _holders(conn, who.workspace_id, want)
        if holders and want.override_reason is None:
            first = holders[0]
            raise RtrConflictError(
                rtr_id=str(first["id"]),
                vendor=first["vendor"],
                end_client=first["end_client"],
                signed_at=first["signed_at"].isoformat(),
            )
        rtr_id = await repo.insert(
            conn,
            want.model_dump(exclude={"signed_at", "expires_on"})
            | {
                "workspace_id": who.workspace_id,
                "user_id": who.user_id,
                "idempotency_key": key,
                "vendor_key": norm_company(want.vendor),
                "end_client_key": norm_company(want.end_client),
                "signed_at": signed_at,
                "expires_on": want.expires_on or (signed_at.date() + timedelta(DEFAULT_DAYS)),
            },
        )
        row = await repo.get(conn, who.workspace_id, rtr_id)
    if row is None:
        raise RuntimeError("rtr vanished after insert")
    return _out(row)


async def list_rtrs(
    pool: AsyncConnectionPool,
    who: Principal,
    status: str | None,
    vendor: str | None,
    end_client: str | None,
    cursor: str | None,
    limit: int,
) -> RtrListOut:
    after = read_cursor(cursor) if cursor else None
    vendor_key = norm_company(vendor) if vendor is not None else None
    client_key = norm_company(end_client) if end_client is not None else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_page(
            conn, who.workspace_id, status, vendor_key, client_key, after, limit + 1
        )
    page = rows[:limit]
    last = page[-1] if len(rows) > limit else None
    return RtrListOut(
        items=[_out(r) for r in page],
        next_cursor=write_cursor(last["signed_at"], last["id"]) if last else None,
    )


async def get_rtr(pool: AsyncConnectionPool, who: Principal, rtr_id: UUID) -> RtrOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, rtr_id)
    if row is None:
        raise NotFoundError
    return _out(row)


async def update_rtr(
    pool: AsyncConnectionPool, who: Principal, rtr_id: UUID, change: RtrPatch
) -> RtrOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.update(
            conn, who.workspace_id, rtr_id, change.status == "withdrawn", change.notes
        )
        row = await repo.get(conn, who.workspace_id, rtr_id) if found else None
    if row is None:
        raise NotFoundError
    return _out(row)
