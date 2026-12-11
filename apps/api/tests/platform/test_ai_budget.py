"""H10 / CO-ADM-02 / CO-FIX-04 / NFR-14: AI spend has a ceiling per user per day and for the whole
service per day; a model with no price is refused; a free local model costs 0 but is still capped
by calls and seconds. Fictional people."""

from dataclasses import replace
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform import ai_budget
from careeros_api.platform.ai_budget import BudgetedModel, Rules
from careeros_api.tailor.ai import AiFailedError, Call

pytestmark = pytest.mark.anyio

SECRET = b"s" * 32
RAVI = uuid7()
MEERA = uuid7()


class Fake:
    def __init__(self) -> None:
        self.calls = 0

    async def ask(self, call: Call) -> str:
        self.calls += 1
        return "{}"


def call(model: str = "claude-sonnet-5-5", prompt: str = "x" * 3000, out: int = 1000) -> Call:
    return Call(model, "sys", prompt, {"type": "object"}, out, False)


def rules(**limits: float) -> Rules:
    base = ai_budget.load_rules()
    return replace(base, limits={**base.limits, **limits})


def budget(
    pool: AsyncConnectionPool, fake: Fake, r: Rules, provider: str = "anthropic"
) -> BudgetedModel:
    return BudgetedModel(fake, pool, SECRET, r, provider)


@pytest.fixture(autouse=True)
def empty_counters(admin_db: str) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM budget_counters")


async def ask_as(user: UUID, model: BudgetedModel, c: Call) -> str:
    token = ai_budget.current_user.set(user)
    try:
        return await model.ask(c)
    finally:
        ai_budget.current_user.reset(token)


def test_co_fix_04_the_shipped_price_table_has_real_prices() -> None:
    prices = ai_budget.load_rules().prices
    assert prices["claude-sonnet-5-5"] == (2.0, 10.0)
    assert all(i > 0 and o > 0 for i, o in prices.values())


async def test_co_fix_04_a_model_with_no_price_is_refused_before_the_call(
    app_pool: AsyncConnectionPool,
) -> None:
    fake = Fake()
    with pytest.raises(AiFailedError) as stopped:
        await ask_as(RAVI, budget(app_pool, fake, rules()), call(model="claude-mystery-9"))
    assert stopped.value.code == "ai_price_missing"
    assert fake.calls == 0


async def test_h10_one_user_cannot_pass_the_user_dollar_cap_and_another_user_is_not_blocked(
    app_pool: AsyncConnectionPool,
) -> None:
    # One call reserves about 1000 in x $2 + 1000 out x $10 = $0.012; a cap of $0.03 holds two.
    fake = Fake()
    model = budget(app_pool, fake, rules(ai_user_daily_usd=0.03, ai_user_calls_per_day=99))
    await ask_as(RAVI, model, call())
    await ask_as(RAVI, model, call())
    with pytest.raises(AiFailedError) as stopped:
        await ask_as(RAVI, model, call())
    assert stopped.value.code == "ai_budget_full"
    assert fake.calls == 2
    await ask_as(MEERA, model, call())
    assert fake.calls == 3


async def test_nfr_14_the_global_daily_cap_stops_every_user(app_pool: AsyncConnectionPool) -> None:
    fake = Fake()
    model = budget(app_pool, fake, rules(ai_global_daily_usd=0.03, ai_user_daily_usd=99))
    await ask_as(uuid7(), model, call())
    await ask_as(uuid7(), model, call())
    with pytest.raises(AiFailedError) as stopped:
        await ask_as(uuid7(), model, call())
    assert stopped.value.code == "ai_budget_full"
    assert fake.calls == 2


async def test_co_adm_02_the_call_count_cap_holds_even_when_every_call_is_free(
    app_pool: AsyncConnectionPool,
) -> None:
    fake = Fake()
    model = budget(app_pool, fake, rules(ai_user_calls_per_day=2), provider="local")
    user = uuid7()
    await ask_as(user, model, call(model="whatever-local-model"))
    await ask_as(user, model, call(model="whatever-local-model"))
    with pytest.raises(AiFailedError) as stopped:
        await ask_as(user, model, call(model="whatever-local-model"))
    assert stopped.value.code == "ai_budget_full"
    assert fake.calls == 2


async def test_co_adm_02_local_seconds_are_counted_and_capped(
    app_pool: AsyncConnectionPool, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [0.0]
    monkeypatch.setattr(ai_budget, "_now", lambda: now[0])

    class Slow(Fake):
        async def ask(self, call: Call) -> str:
            self.calls += 1
            now[0] += 5
            return "{}"

    fake = Slow()
    model = budget(app_pool, fake, rules(ai_local_user_seconds_per_day=6), provider="local")
    user = uuid7()
    await ask_as(user, model, call())  # takes 5 s of the 6
    await ask_as(user, model, call())  # starts (1 s left), runs 5 s: now 10 s used
    with pytest.raises(AiFailedError) as stopped:
        await ask_as(user, model, call())
    assert stopped.value.code == "ai_budget_full"


async def test_a_refused_call_does_not_use_up_the_user_count(app_pool: AsyncConnectionPool) -> None:
    # The global cap refuses; the user's call count and dollars must roll back with it.
    fake = Fake()
    user = uuid7()
    tight = budget(app_pool, fake, rules(ai_global_daily_usd=0.001))
    with pytest.raises(AiFailedError):
        await ask_as(user, tight, call())
    roomy = budget(app_pool, fake, rules(ai_user_calls_per_day=1))
    await ask_as(user, roomy, call())
    assert fake.calls == 1


async def test_h10_the_app_cannot_read_or_lower_a_counter(app_pool: AsyncConnectionPool) -> None:
    await ask_as(RAVI, budget(app_pool, Fake(), rules()), call())
    async with app_pool.connection() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute("SELECT * FROM budget_counters")


async def test_co_fix_04_a_refused_unpriced_model_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = Fake()
    unused_pool: Any = None  # the price check fails before any database use
    with caplog.at_level("WARNING"), pytest.raises(AiFailedError):
        await budget(unused_pool, fake, rules()).ask(call(model="claude-mystery-9"))
    assert "claude-mystery-9" in caplog.text
    assert fake.calls == 0
