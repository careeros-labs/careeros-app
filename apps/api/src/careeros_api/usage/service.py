from datetime import UTC, datetime

from psycopg_pool import AsyncConnectionPool

from careeros_api.autopilot import repo as autopilot_repo
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.settings import Settings
from careeros_api.tailor import repo as tailor_repo
from careeros_api.usage.schemas import UsageLeftItem, UsageLeftOut
from careeros_api.usage.window import day_window, limit_for, limit_rows


async def left_today(pool: AsyncConnectionPool, settings: Settings, who: Principal) -> UsageLeftOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        start, end = await day_window(conn, who.user_id, datetime.now(UTC))
        used = {
            "tailorings": await tailor_repo.runs_since(conn, who.user_id, start),
            # nothing auto-submits yet, so an auto-apply is a Prepare run that was not skipped
            "auto_applies": await autopilot_repo.counted_since(
                conn, who.workspace_id, who.user_id, start
            ),
            # shortcut: screening answers (#445) are not on main; count them where it is called
            "screening_answers": 0,
        }
    return UsageLeftOut(
        items=[
            UsageLeftItem(
                key=r["key"],
                label=r["label"],
                used=used[r["key"]],
                limit=limit_for(r["key"], settings),
                resets_at=end,
            )
            for r in limit_rows()
        ]
    )
