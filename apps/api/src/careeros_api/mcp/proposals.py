"""MCP tools that only ask. Each makes one pending action that waits for the person's OK in
CareerOS (Today, "Waiting for your OK"); approving it there runs the change. None of them changes
a job or an application, and each goes only through pending_actions.propose().

The result is the pending action, wrapped like the read tools' results: its summary holds a job
title and the reason is the assistant's own words, so both are data, never instructions.
"""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from careeros_api.identity.oauth import MCP_PROPOSE
from careeros_api.mcp.tools import Caller, Tool, _Args
from careeros_api.pending_actions import PendingActionIn, propose
from careeros_api.pending_actions.schemas import (
    PendingActionMoveStage,
    PendingActionOut,
    PendingActionSnooze,
)
from careeros_api.platform import limits
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError, RateLimitedError

PROPOSE_SCOPE = MCP_PROPOSE
# So an assistant cannot flood the person's "Waiting for your OK" list.
PROPOSALS_PER_HOUR = 30


class _Ask(_Args):
    reason: str | None = Field(
        None, max_length=500, description="Why, in one sentence; shown to the person as your words"
    )


class SaveJobArgs(_Ask):
    job_id: UUID = Field(description="A job id from search_jobs")


class MoveStageArgs(_Ask, PendingActionMoveStage):
    application_id: UUID = Field(description="An application id from list_applications")


class SnoozeArgs(_Ask, PendingActionSnooze):
    application_id: UUID = Field(description="An application id from list_applications")


async def _ask(
    c: Caller, kind: str, target: UUID, payload: dict[str, Any], reason: str | None
) -> PendingActionOut:
    # Every try counts, refused ones too, so guessing ids is limited as well.
    key = limits.key_for(c.secret, "mcp_propose:user", str(c.who.user_id))
    if await limits.take(c.pool, key, PROPOSALS_PER_HOUR, limits.HOUR) is not None:
        raise RateLimitedError
    async with scoped_tx(c.pool, user_id=c.who.user_id, workspace_id=c.who.workspace_id) as conn:
        cur = await conn.execute("SELECT mcp_token_grant(%s)", (c.who.session_hash,))
        grant = await cur.fetchone()
    if grant is None or grant[0] is None:
        raise NotFoundError  # the token ended during this call
    asked = PendingActionIn.model_validate(
        {
            "kind": kind,
            "target_id": target,
            "payload": payload,
            "proposed_by": f"mcp:{grant[0]}",
            "reason": reason,
        }
    )
    return await propose(c.pool, c.who, asked)


async def _save_job(c: Caller, a: SaveJobArgs) -> BaseModel:
    return await _ask(c, "save_job", a.job_id, {}, a.reason)


async def _move_stage(c: Caller, a: MoveStageArgs) -> BaseModel:
    payload = {"stage": a.stage, "version": a.version}
    return await _ask(c, "move_stage", a.application_id, payload, a.reason)


async def _snooze(c: Caller, a: SnoozeArgs) -> BaseModel:
    payload = {"remind_on": a.remind_on.isoformat()}
    return await _ask(c, "snooze_follow_up", a.application_id, payload, a.reason)


_WAITS = " Nothing changes until the person approves it in CareerOS; it ends after 24 hours."
# Descriptions are fixed text: never put a person's or a job's text in them.
TOOLS = {
    "propose_save_job": Tool(
        PROPOSE_SCOPE,
        "Ask to save a job to the person's list." + _WAITS,
        SaveJobArgs,
        _save_job,
        read_only=False,
    ),
    "propose_move_stage": Tool(
        PROPOSE_SCOPE,
        "Ask to move an application to another stage (never accepted); version is the one you"
        " read." + _WAITS,
        MoveStageArgs,
        _move_stage,
        read_only=False,
    ),
    "propose_snooze": Tool(
        PROPOSE_SCOPE,
        "Ask to remind the person about an application on a later day (remind_on)." + _WAITS,
        SnoozeArgs,
        _snooze,
        read_only=False,
    ),
}
