"""The automated-decision log (CO-FND-05, book architecture/data.md `decision_log`): why CareerOS
decided something on its own. The words are built here by code from the rules' own reasons, never
by a model. Rows are only added, inside the transaction of the decision itself."""

from typing import Any, Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.activity.schemas import DecisionOut
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx

# Said with each reason, so a miss never reads like a plus.
_HOW = {"match": "matches", "miss": "does not match", "check": "check this"}

DecisionKind = Literal["ranking", "fit", "ghost_flag", "recommendation"]


async def log(
    conn: AsyncConnection,
    kind: DecisionKind,
    run_id: UUID,
    rules_version: str,
    text: str,
    inputs: dict[str, Any],
) -> None:
    await conn.execute(
        "INSERT INTO decision_log (workspace_id, user_id, kind, subject_type, subject_id,"
        " rules_version, reason_text, inputs)"
        " VALUES (app_workspace_id(), app_user_id(), %s, 'autopilot_run', %s, %s, %s, %s)",
        (kind, run_id, rules_version, text[:2000], Jsonb(inputs)),
    )


async def why(pool: AsyncConnectionPool, who: Principal, decision_id: UUID) -> DecisionOut | None:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT id, kind, subject_type, subject_id, rules_version, reason_text, inputs, at"
            " FROM decision_log"
            " WHERE workspace_id = %s AND user_id = %s AND id = %s",
            (who.workspace_id, who.user_id, decision_id),
        )
        row = await cur.fetchone()
    return None if row is None else _out(row)


async def export_decisions(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT id, kind, subject_type, subject_id, rules_version, reason_text, inputs, at"
            " FROM decision_log"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY at, id",
            (who.workspace_id, who.user_id),
        )
        return [_out(row).model_dump(mode="json") for row in await cur.fetchall()]


def _out(row: dict[str, Any]) -> DecisionOut:
    fit = row["inputs"].get("fit") or {}
    return DecisionOut(
        **row,
        text=row["reason_text"],
        reasons=[
            f"{r['fact'].replace('_', ' ').capitalize()} ({_HOW[r['status']]}): {r['text']}"
            for r in fit.get("reasons", [])
        ],
    )
