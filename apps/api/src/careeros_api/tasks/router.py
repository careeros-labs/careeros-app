"""Ask how one of your own background jobs is going (a mail sync, for instance)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from careeros_api.identity import Principal, signed_in
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ErrorOut, NotFoundError

router = APIRouter(
    prefix="/api/v1",
    tags=["tasks"],
    responses={401: {"model": ErrorOut}, 404: {"model": ErrorOut}},
)


class QueuedTaskOut(BaseModel):
    id: str = Field(description="The task_id a 202 answer gave")
    kind: str
    state: Literal["ready", "running", "dead"]
    attempts: int
    max_attempts: int
    created_at: str


@router.get("/tasks/queued/{task_id}", operation_id="getQueuedTask")
async def get_queued_task(
    task_id: int, who: Annotated[Principal, Depends(signed_in)], request: Request
) -> QueuedTaskOut:
    """A task that is waiting, running or has given up (dead). A finished task is removed from
    the queue, so it answers 404 like a task of someone else. tailorResume and cover letters keep
    their own record: ask them with getTask."""
    async with scoped_tx(
        request.app.state.pool, user_id=who.user_id, workspace_id=who.workspace_id
    ) as conn:
        cur = await conn.execute(
            "SELECT id, kind, state, attempts, max_attempts, created_at FROM tasks WHERE id = %s",
            (task_id,),
        )
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError
    return QueuedTaskOut(
        id=str(row[0]),
        kind=row[1],
        state=row[2],
        attempts=row[3],
        max_attempts=row[4],
        created_at=row[5].isoformat(),
    )
