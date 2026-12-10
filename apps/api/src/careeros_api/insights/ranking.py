"""Ranking quality from your own use (CO-EVAL-03; book research/notes/parts/metrics.md Q3):
precision@25 = of the different jobs shown to you in a top 25 in the last 30 days, the share you
saved or applied to. People see the top of a list more, so each save counts 1 / the chance its
place was seen, clipped at 10 (inverse propensity weighting). A job never shown has no label.

shortcut: the chance a place is seen is taken as 1 / position (the usual first guess, Joachims et
al. 2017); measure it with the randomized slot (CO-EVAL-04) once that is built.
"""

from datetime import UTC, datetime, timedelta

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.insights import repo
from careeros_api.insights.schemas import RankingQualityOut
from careeros_api.platform.db import scoped_tx

TOP = 25
DAYS = 30
NEEDED = 100  # the book's 100-200 labels per person before a per-person number
CLIP = 10


async def ranking(pool: AsyncConnectionPool, who: Principal) -> RankingQualityOut:
    since = datetime.now(UTC) - timedelta(days=DAYS)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.shown_jobs(conn, who.workspace_id, who.user_id, since, TOP)
    return measure(rows)


def measure(rows: list[tuple[int, bool]]) -> RankingQualityOut:
    """rows: (best place shown, saved or applied) per job. A save at place 5 counts 5."""
    shown = len(rows)
    liked = [position for position, saved in rows if saved]
    share = None
    text = f"Not enough data yet: {shown} of {NEEDED} shown jobs."
    if shown >= NEEDED:
        share = min(1.0, sum(min(position, CLIP) for position in liked) / shown)
        text = (
            f"About {round(share * 100)}% of the top 25 jobs we showed you were worth saving or"
            " applying."
        )
    return RankingQualityOut(
        days=DAYS,
        shown=shown,
        saved_or_applied=len(liked),
        needed=NEEDED,
        enough_data=share is not None,
        precision_at_25=share,
        text=text,
    )
