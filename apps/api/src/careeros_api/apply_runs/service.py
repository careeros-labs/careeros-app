from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.applications.service import mark_applied
from careeros_api.apply_runs import repo
from careeros_api.apply_runs.schemas import ApplyRunListOut, ApplyRunOut, ApplyRunSubmittedIn
from careeros_api.apply_runs.states import NEEDS_PERSON_REASON, RunState, can_move
from careeros_api.identity import Principal
from careeros_api.platform.db.session import scoped_tx
from careeros_api.platform.errors import NotFoundError, RunAlreadyOpenError, RunFinishedError


def _out(row: dict[str, Any]) -> ApplyRunOut:
    reason = NEEDS_PERSON_REASON if row["state"] == "needs_person" else None
    return ApplyRunOut(**row, reason=reason)


async def start(pool: AsyncConnectionPool, who: Principal, application_id: UUID) -> ApplyRunOut:
    """A new run for the application. No driver exists yet, so it goes straight to needs_person:
    nothing is filled or sent for the person."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        job_id = await repo.application_job(conn, who.user_id, application_id)
        if job_id is None:
            raise NotFoundError
        if await repo.has_open(conn, application_id):
            raise RunAlreadyOpenError
        run_id = await repo.create(conn, who.workspace_id, who.user_id, application_id, job_id)
        await repo.move(conn, run_id, "needs_person")
        row = await repo.get(conn, who.user_id, run_id)
    if row is None:
        raise NotFoundError
    return _out(row)


async def get(pool: AsyncConnectionPool, who: Principal, run_id: UUID) -> ApplyRunOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.user_id, run_id)
    if row is None:
        raise NotFoundError
    return _out(row)


async def of_application(
    pool: AsyncConnectionPool, who: Principal, application_id: UUID
) -> ApplyRunListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if await repo.application_job(conn, who.user_id, application_id) is None:
            raise NotFoundError
        rows = await repo.of_application(conn, application_id)
    return ApplyRunListOut(items=[_out(r) for r in rows])


async def finish(
    pool: AsyncConnectionPool,
    who: Principal,
    run_id: UUID,
    state: RunState,
    proof: ApplyRunSubmittedIn | None = None,
) -> ApplyRunOut:
    """Moves an open run to submitted (the person's own click, with optional proof) or cancelled.
    Submitted also moves the application to applied, the same way "Did you submit it?" does."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.user_id, run_id, lock=True)
        if row is None:
            raise NotFoundError
        if not can_move(row["state"], state):
            raise RunFinishedError
        proof = proof or ApplyRunSubmittedIn()
        await repo.move(conn, run_id, state, proof.proof_text, proof.proof_url)
        if state == "submitted":
            await mark_applied(conn, who.workspace_id, who.user_id, row["job_id"])
        row = await repo.get(conn, who.user_id, run_id)
    if row is None:
        raise NotFoundError
    return _out(row)
