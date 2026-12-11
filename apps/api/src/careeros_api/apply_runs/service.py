from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.applications.service import mark_applied
from careeros_api.apply_runs import repo
from careeros_api.apply_runs.schemas import ApplyRunListOut, ApplyRunOut, ApplyRunSubmittedIn
from careeros_api.apply_runs.states import NEEDS_PERSON_REASON, RunState, can_move
from careeros_api.identity import Principal
from careeros_api.platform.db.session import scoped_tx
from careeros_api.platform.errors import (
    AlreadyAppliedError,
    IdempotencyKeyReusedError,
    NotFoundError,
    ReviewRequiredError,
    RunAlreadyOpenError,
    RunFinishedError,
)


def _out(row: dict[str, Any]) -> ApplyRunOut:
    reason = NEEDS_PERSON_REASON if row["state"] == "needs_person" else None
    return ApplyRunOut(**row, reason=reason)


async def start(  # noqa: C901 - one locked transaction, a guard per branch
    pool: AsyncConnectionPool,
    who: Principal,
    application_id: UUID,
    key: UUID | None = None,
    start_now: bool = False,
) -> tuple[ApplyRunOut, bool]:
    """A new run for the application. No driver exists yet, so it goes straight to needs_person:
    nothing is filled or sent for the person. Returns the run and whether it is a replay: the same
    Idempotency-Key within 24 hours gives the first run again."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        job_id = await repo.application_job(conn, who.user_id, application_id, lock=True)
        if job_id is None:
            raise NotFoundError
        if key is not None:
            hit = await repo.by_key(conn, who.user_id, "start_key", key)
            if hit is not None and hit[2]:
                if hit[1] != application_id:
                    raise IdempotencyKeyReusedError
                row = await repo.get(conn, who.user_id, hit[0])
                if row is None:
                    raise NotFoundError
                return _out(row), True
            if hit is not None:
                key = None  # an old key is forgotten; the unique index keeps the old row's key
        if await repo.has_open(conn, application_id):
            raise RunAlreadyOpenError
        earlier = await repo.already_applied(conn, who.user_id, job_id)
        if earlier is not None:
            raise AlreadyAppliedError(application_id=str(earlier))
        lane = await repo.lane_of(conn, who.user_id, application_id)
        if not start_now and await repo.review_on(conn, who.user_id, lane):
            raise ReviewRequiredError(lane=lane)
        run_id = await repo.create(conn, who.workspace_id, who.user_id, application_id, job_id, key)
        await repo.move(conn, run_id, "needs_person")
        row = await repo.get(conn, who.user_id, run_id)
    if row is None:
        raise NotFoundError
    return _out(row), False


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
    key: UUID | None = None,
) -> tuple[ApplyRunOut, bool]:
    """Moves an open run to submitted (the person's own click, with optional proof) or cancelled.
    Submitted also moves the application to applied, the same way "Did you submit it?" does."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.user_id, run_id, lock=True)
        if row is None:
            raise NotFoundError
        if key is not None and state == "submitted":
            hit = await repo.by_key(conn, who.user_id, "submit_key", key)
            if hit is not None and hit[2]:
                if hit[0] != run_id:
                    raise IdempotencyKeyReusedError
                return _out(row), True
            if hit is not None:
                key = None
        if not can_move(row["state"], state):
            raise RunFinishedError
        proof = proof or ApplyRunSubmittedIn()
        await repo.move(
            conn,
            run_id,
            state,
            proof.proof_text,
            proof.proof_url,
            key if state == "submitted" else None,
        )
        if state == "submitted":
            await mark_applied(conn, who.workspace_id, who.user_id, row["job_id"])
        row = await repo.get(conn, who.user_id, run_id)
    if row is None:
        raise NotFoundError
    return _out(row), False
