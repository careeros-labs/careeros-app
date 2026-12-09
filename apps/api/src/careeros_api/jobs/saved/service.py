"""Saved searches: at most 20 with alerts and one Fast lane per workspace."""

from uuid import UUID

from psycopg import AsyncConnection, errors
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs.saved import repo
from careeros_api.jobs.saved.schemas import SavedSearchIn, SavedSearchOut, SavedSearchPatch
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AlertCapReachedError, FastLaneTakenError, NotFoundError

MAX_ALERTS = 20


def _settle(values: dict[str, object]) -> dict[str, object]:
    """Fast lane is a kind of alert: turning it on turns alerts on; pausing alerts ends it."""
    if values["fast_lane"]:
        values["notify"] = True
    if not values["notify"]:
        values["fast_lane"] = False
    return values


async def list_searches(pool: AsyncConnectionPool, who: Principal) -> list[SavedSearchOut]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return [SavedSearchOut(**row) for row in await repo.list_all(conn, who.workspace_id)]


async def create_search(
    pool: AsyncConnectionPool, who: Principal, wanted: SavedSearchIn
) -> SavedSearchOut:
    values = _settle(wanted.model_dump(mode="json"))
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _check_alert_cap(conn, who.workspace_id, values, besides=None)
        try:
            row = await repo.insert(
                conn, values | {"workspace_id": who.workspace_id, "user_id": who.user_id}
            )
        except errors.UniqueViolation:
            raise FastLaneTakenError from None
    return SavedSearchOut(**row)


async def update_search(
    pool: AsyncConnectionPool, who: Principal, search_id: UUID, change: SavedSearchPatch
) -> SavedSearchOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        current = await repo.get(conn, who.workspace_id, search_id)
        if current is None:
            raise NotFoundError
        values = SavedSearchOut(**current).model_dump(
            mode="json", include={"name", "filters", "frequency", "notify", "fast_lane"}
        )
        values |= change.model_dump(mode="json", exclude_none=True)
        if change.notify is False:
            values["fast_lane"] = False
        values = _settle(values)
        await _check_alert_cap(conn, who.workspace_id, values, besides=search_id)
        try:
            row = await repo.update(conn, who.workspace_id, search_id, values)
        except errors.UniqueViolation:
            raise FastLaneTakenError from None
    if row is None:
        raise NotFoundError
    return SavedSearchOut(**row)


async def delete_search(pool: AsyncConnectionPool, who: Principal, search_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.delete(conn, who.workspace_id, search_id):
            raise NotFoundError


async def _check_alert_cap(
    conn: AsyncConnection, workspace_id: UUID, values: dict[str, object], besides: UUID | None
) -> None:
    if not values["notify"]:
        return
    await repo.lock_workspace_alerts(conn, workspace_id)
    if await repo.count_alerts(conn, workspace_id, besides) >= MAX_ALERTS:
        raise AlertCapReachedError
