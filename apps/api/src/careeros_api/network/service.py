"""Vendor records with a scorecard counted from the user's own RTR ledger."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.insights.service import MATURE, rate_of
from careeros_api.jobs.requisitions import norm_company
from careeros_api.network import repo
from careeros_api.network.schemas import (
    VendorDetail,
    VendorIn,
    VendorListOut,
    VendorOut,
    VendorPatch,
    VendorScorecard,
)
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.rtr import repo as rtr_repo
from careeros_api.rtr.service import Opener
from careeros_api.trust.schemas import VendorTrust
from careeros_api.trust.vendor import vendor_trust

# shortcut: one page of 500 vendors, no cursor; add one if a person ever has that many.
_MAX_VENDORS = 500


def _out(row: dict[str, Any]) -> VendorOut:
    # Final once the newest RTR is 30 days old, like insights: most answers have come by then.
    last = row["last_rtr_at"]
    mature = last is not None and last <= datetime.now(UTC) - MATURE
    rate = rate_of(row["replies"], row["submissions"], mature=mature)
    return VendorOut(**row, scorecard=VendorScorecard(**row, reply_rate=rate))


async def list_vendors(
    pool: AsyncConnectionPool, who: Principal, avoid: bool | None
) -> VendorListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.select(conn, who.workspace_id, avoid=avoid, limit=_MAX_VENDORS)
    return VendorListOut(items=[_out(r) for r in rows])


async def create_vendor(
    pool: AsyncConnectionPool, who: Principal, wanted: VendorIn
) -> tuple[VendorOut, bool]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        vendor_id, created = await repo.ensure(
            conn,
            who.workspace_id,
            who.user_id,
            wanted.model_dump() | {"vendor_key": norm_company(wanted.name)},
        )
        rows = await repo.select(conn, who.workspace_id, vendor_id=vendor_id)
    return _out(rows[0]), created


async def get_vendor(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, vendor_id: UUID
) -> VendorDetail:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.select(conn, who.workspace_id, vendor_id=vendor_id)
        key = await repo.vendor_key(conn, who.workspace_id, vendor_id) if rows else None
        if not rows or key is None:
            raise NotFoundError
        found = await rtr_repo.list_page(
            conn, who.workspace_id, None, key, None, None, _MAX_VENDORS
        )
        opener = Opener(conn, kek)
        rtrs = [await opener.out(who.workspace_id, r) for r in found]
    return VendorDetail(**_out(rows[0]).model_dump(), rtrs=rtrs)


async def update_vendor(
    pool: AsyncConnectionPool, who: Principal, vendor_id: UUID, change: VendorPatch
) -> VendorOut:
    values = change.model_dump(exclude_unset=True)
    if values.get("avoid") is None:
        values.pop("avoid", None)  # avoid is a yes/no; null means "leave it"
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = (
            await repo.update(conn, who.workspace_id, vendor_id, values)
            if values
            else await repo.vendor_key(conn, who.workspace_id, vendor_id) is not None
        )
        rows = await repo.select(conn, who.workspace_id, vendor_id=vendor_id) if found else []
    if not rows:
        raise NotFoundError
    return _out(rows[0])


async def get_vendor_trust(
    pool: AsyncConnectionPool, who: Principal, vendor_id: UUID
) -> VendorTrust:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        key = await repo.vendor_key(conn, who.workspace_id, vendor_id)
    if key is None:
        raise NotFoundError
    return await vendor_trust(pool, who, key)
