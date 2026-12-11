"""H10: AI spend has a ceiling per user per day and for the whole service per day (book ai.md §5.3
and §5.4). BudgetedModel wraps any Model (Claude or the free local one) and, before every call:

1. refuses a model that has no price in rules/ai_models.json (CO-FIX-04: no price, no call);
2. reserves the worst-case cost against the user's daily dollars and the service's daily dollars,
   and one call against the user's daily call count, all in one transaction: if any one refuses,
   none is kept (the call is never made; the run ends as "ai_budget_full");
3. for a free local model: cost is 0, but the call count still holds, and the seconds the model
   spent are counted against a daily seconds cap.

Example: Sonnet at $2 / $10 per million tokens, 3,000 characters in (about 1,000 tokens) and
max_tokens 1,000 reserves 1,000 x $2 + 1,000 x $10 = $0.012.
"""

import json
import logging
import math
import time
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.platform.limits import key_for
from careeros_api.platform.worker.queue import Task
from careeros_api.tailor.ai import AiFailedError, Call, Model

DAY = 86400
logger = logging.getLogger(__name__)
RULES = Path(__file__).resolve().parents[3] / "rules"
# Whose call this is. The worker sets it from the task (with_user); no user = service cap only.
current_user: ContextVar[UUID | None] = ContextVar("ai_budget_user", default=None)
_now = time.monotonic


@dataclass(frozen=True)
class Rules:
    prices: dict[str, tuple[float, float]]  # model -> ($ per million in, $ per million out)
    limits: dict[str, float]


def load_rules() -> Rules:
    models = json.loads((RULES / "ai_models.json").read_text())["anthropic"]
    prices = {name: (p["input"], p["output"]) for name, p in models.items()}
    limits = json.loads((RULES / "limits.json").read_text())
    return Rules(prices, {k: v for k, v in limits.items() if isinstance(v, int | float)})


def _estimate_micro_usd(rules: Rules, call: Call) -> int:
    """Worst case, in millionths of a dollar. $ per million tokens = millionths per token.
    shortcut: input tokens are guessed at 1 per 3 characters (a safe over-count); use the
    provider's token counter when the real bill drifts from this."""
    if call.model not in rules.prices:
        logger.warning("AI call refused: no price for model %s", call.model)
        raise AiFailedError("ai_price_missing")
    price_in, price_out = rules.prices[call.model]
    tokens_in = len(call.system + call.prompt) // 3 + 1
    return math.ceil(tokens_in * price_in + call.max_tokens * price_out)


class BudgetedModel:
    def __init__(
        self, inner: Model, pool: AsyncConnectionPool, secret: bytes, rules: Rules, provider: str
    ) -> None:
        self._inner, self._pool, self._secret = inner, pool, secret
        self._rules, self._local = rules, provider == "local"

    async def _take(
        self, conn: AsyncConnection, name: str, value: str, amount: int, cap: int | None
    ) -> bool:
        key = key_for(self._secret, name, value)
        row = await (
            await conn.execute(
                "SELECT allowed FROM budget_take(%s, %s, %s, %s)", (key, amount, cap, DAY)
            )
        ).fetchone()
        return row is not None and bool(row[0])

    async def ask(self, call: Call) -> str:
        limits = self._rules.limits
        cost = 0 if self._local else _estimate_micro_usd(self._rules, call)
        user = current_user.get()
        # Reserved together: any refusal raises inside the transaction, which rolls the rest back.
        async with scoped_tx(self._pool, user_id=None, workspace_id=None) as conn:
            asks: list[tuple[str, str, int, Any]] = [
                ("ai_global_usd", "all", cost, int(limits["ai_global_daily_usd"] * 1_000_000))
            ]
            if user is not None:
                who = str(user)
                asks += [
                    ("ai_user_usd", who, cost, int(limits["ai_user_daily_usd"] * 1_000_000)),
                    ("ai_user_calls", who, 1, int(limits["ai_user_calls_per_day"])),
                ]
                if self._local:
                    asks.append(
                        ("ai_user_seconds", who, 1, int(limits["ai_local_user_seconds_per_day"]))
                    )
            for name, value, amount, cap in asks:
                if not await self._take(conn, name, value, amount, cap):
                    raise AiFailedError("ai_budget_full")
        started = _now()
        try:
            return await self._inner.ask(call)
        finally:
            spent = math.ceil(_now() - started) - 1  # one second was reserved up front
            if self._local and user is not None and spent > 0:
                async with scoped_tx(self._pool, user_id=None, workspace_id=None) as conn:
                    await self._take(conn, "ai_user_seconds", str(user), spent, None)


def with_user(handler: Any) -> Any:
    """Runs a task handler with the task's user as the one whose allowance AI calls use."""

    async def run_task(task: Task) -> None:
        token = current_user.set(task.user_id)
        try:
            await handler(task)
        finally:
            current_user.reset(token)

    return run_task
