"""CO-APP-14 shared question map: the person's own confirmations, and mappings 10 or more people
confirmed (counted by question_map_shared() in the database, so no one reads another's rows)."""

from collections import defaultdict
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.fill_map.schemas import FillMapConfirmIn, FillMapItem, FillMapOut
from careeros_api.identity import Principal
from careeros_api.insights.pooled import MIN_PEOPLE
from careeros_api.platform.db import scoped_tx


async def confirm(pool: AsyncConnectionPool, who: Principal, body: FillMapConfirmIn) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await conn.execute(
            "INSERT INTO question_confirmations (workspace_id, user_id, ats, field_path,"
            " question_hash, answer_key) VALUES (%s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (workspace_id, user_id, ats, field_path, question_hash)"
            " DO UPDATE SET answer_key = EXCLUDED.answer_key, confirmed_at = now()",
            (
                who.workspace_id,
                who.user_id,
                body.ats,
                body.field_path,
                body.question_hash,
                body.answer_key,
            ),
        )


async def question_map(pool: AsyncConnectionPool, who: Principal, ats: str) -> FillMapOut:
    """The person's own confirmations first; a shared one only where they have none and one answer
    key has the most people (a tie gives nothing)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        own = await (
            await conn.execute(
                "SELECT field_path, question_hash, answer_key FROM question_confirmations"
                " WHERE workspace_id = %s AND user_id = %s AND ats = %s ORDER BY field_path",
                (who.workspace_id, who.user_id, ats),
            )
        ).fetchall()
        shared = await (
            await conn.execute("SELECT * FROM question_map_shared(%s, %s)", (ats, MIN_PEOPLE))
        ).fetchall()
    items = [
        FillMapItem(field_path=p, question_hash=h, answer_key=k, source="you") for p, h, k in own
    ]
    mine = {(p, h) for p, h, _ in own}
    by_question: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
    for path, digest, key, people in shared:
        by_question[(path, digest)].append((people, key))
    for (path, digest), counts in sorted(by_question.items()):
        counts.sort(reverse=True)
        clear = len(counts) == 1 or counts[0][0] > counts[1][0]  # a tie gives nothing
        if clear and (path, digest) not in mine:
            key = counts[0][1]
            items.append(
                FillMapItem(field_path=path, question_hash=digest, answer_key=key, source="people")
            )
    return FillMapOut(items=items)


async def own_rows(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    """For "Download everything": the person's own confirmations."""
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT ats, field_path, question_hash, answer_key, confirmed_at"
            " FROM question_confirmations WHERE workspace_id = %s AND user_id = %s"
            " ORDER BY confirmed_at",
            (who.workspace_id, who.user_id),
        )
        return await cur.fetchall()
