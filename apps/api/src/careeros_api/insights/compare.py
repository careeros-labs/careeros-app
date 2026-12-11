"""Fair comparisons: source A against source B, or resume A against resume B, on the reply rate.
Nothing is compared until both sides have MIN_SIDE applications, and a winner needs P >= 0.9."""

import math
from datetime import UTC, datetime, timedelta
from typing import Literal

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.insights import repo
from careeros_api.insights.metrics import resume_key, resume_labels, share
from careeros_api.insights.schemas import CompareOut, CompareSide
from careeros_api.insights.service import MATURE
from careeros_api.platform.db import scoped_tx

Verdict = Literal["a_better", "b_better", "no_clear_winner", "not_enough_data"]
MIN_SIDE = 20
WINNER = 0.9


async def compare(
    pool: AsyncConnectionPool,
    who: Principal,
    by: Literal["source", "resume"],
    a: str,
    b: str,
    days: int,
) -> CompareOut:
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.applications(conn, who.workspace_id, since)
    # Only applications old enough to have been answered: young silence is not "no reply".
    window = [r for r in rows if r["sent"] is not None and r["sent"] >= since]
    sent = [r for r in window if r["sent"] <= now - MATURE]
    labels = resume_labels(window)

    def key(row: dict[str, object]) -> str:
        return str(row["source"]) if by == "source" else resume_key(row)

    sides = [[r for r in sent if key(r) == k] for k in (a, b)]
    out = [
        CompareSide(key=k, label=labels.get(k, k), applied=len(g), reply=share(g, "replied", now))
        for k, g in zip((a, b), sides, strict=True)
    ]
    p = None
    if min(len(g) for g in sides) >= MIN_SIDE:
        p = p_a_better(
            sum(bool(r["replied"]) for r in sides[0]),
            len(sides[0]),
            sum(bool(r["replied"]) for r in sides[1]),
            len(sides[1]),
        )
    verdict: Verdict = "no_clear_winner"
    if p is None:
        verdict = "not_enough_data"
    elif p >= WINNER:
        verdict = "a_better"
    elif p <= 1 - WINNER:
        verdict = "b_better"
    return CompareOut(by=by, days=days, a=out[0], b=out[1], p_a_better=p, verdict=verdict)


def _log_beta(x: float, y: float) -> float:
    return math.lgamma(x) + math.lgamma(y) - math.lgamma(x + y)


def p_a_better(hits_a: int, n_a: int, hits_b: int, n_b: int) -> float:
    """P(rate A > rate B) with a flat Beta(1, 1) start on each side. Exact sum for whole numbers
    (Evan Miller, "Formulas for Bayesian A/B Testing"): P(B > A) = sum over i < alpha_B of
    B(alpha_A + i, beta_A + beta_B) / ((beta_B + i) B(1 + i, beta_B) B(alpha_A, beta_A))."""
    alpha_a, beta_a = 1 + hits_a, 1 + n_a - hits_a
    alpha_b, beta_b = 1 + hits_b, 1 + n_b - hits_b
    p_b = sum(
        math.exp(
            _log_beta(alpha_a + i, beta_a + beta_b)
            - math.log(beta_b + i)
            - _log_beta(1 + i, beta_b)
            - _log_beta(alpha_a, beta_a)
        )
        for i in range(alpha_b)
    )
    return min(1.0, max(0.0, 1 - p_b))
