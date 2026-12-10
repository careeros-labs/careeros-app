"""Watches: a company matches the job's company name, a skill matches as a whole word in the title
or the posting (the search box's company: and skill: rules).

Ported from careeros jobs/watchlists.py: kinds, one value per kind and a cap; vendors, recruiters
and notices come later.
"""

from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs import query
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ConflictError, NotFoundError, WatchCapReachedError
from careeros_api.watches import repo
from careeros_api.watches.schemas import WatchIn, WatchListOut, WatchOut

MAX_WATCHES = 50  # each one is checked against every job in a search


async def list_watches(pool: AsyncConnectionPool, who: Principal) -> WatchListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_watches(conn, who.workspace_id)
    return WatchListOut(items=[WatchOut(**row) for row in rows])


async def add(pool: AsyncConnectionPool, who: Principal, body: WatchIn) -> tuple[WatchOut, bool]:
    """The watch and whether it is new; the same name again gives the existing one."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.find(conn, who.workspace_id, body.kind, body.value)
        if found is not None:
            return WatchOut(**found), False
        if len(await repo.list_watches(conn, who.workspace_id)) >= MAX_WATCHES:
            raise WatchCapReachedError
        row = body.model_dump() | {"workspace_id": who.workspace_id, "user_id": who.user_id}
        added = await repo.insert(conn, row)
        if added is None:  # the same name was added in another tab a moment ago
            raise ConflictError
    return WatchOut(**added), True


async def remove(pool: AsyncConnectionPool, who: Principal, watch_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.delete(conn, who.workspace_id, watch_id):
            raise NotFoundError


async def search_terms(conn: AsyncConnection, workspace_id: UUID) -> tuple[query.Term, ...]:
    """The person's watches as company: and skill: search terms."""
    rows = await repo.list_watches(conn, workspace_id)
    return tuple(query.Term(row["kind"], row["value"]) for row in rows)
