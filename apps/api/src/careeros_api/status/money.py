"""CO-USR-07 money clock: /api/v1/me/money-clock. A range by default, exact numbers optional, off
allowed. Exact numbers are sealed with the person's key; the runway is worked out on read. It is
the person's own estimate: never sent to AI, never shared."""

from typing import Annotated, Any, Literal, Self
from uuid import UUID, uuid7

from fastapi import APIRouter, Depends, Request
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, ConfigDict, Field, model_validator

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ErrorOut
from careeros_api.status import clocks
from careeros_api.status.rules_file import rules

Bucket = Literal["lt1", "1to3", "3to6", "6plus"]
# The longest case of each range in months; 6plus has no upper end, so it never offers.
LONGEST_MONTHS: dict[str, float | None] = {"lt1": 1, "1to3": 3, "3to6": 6, "6plus": None}
DAYS_PER_MONTH = 30.4
NOTE = "Your estimate, only for you. It is not sent to AI and not shared with anyone."


class MoneyClockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["exact", "range", "off"]
    range: Bucket | None = None
    savings: int | None = Field(default=None, ge=0, le=100_000_000)
    monthly_spend: int | None = Field(default=None, gt=0, le=10_000_000)

    @model_validator(mode="after")
    def needs(self) -> Self:
        if self.mode == "range" and self.range is None:
            raise ValueError("pick a range")
        if self.mode == "exact" and (self.savings is None or self.monthly_spend is None):
            raise ValueError("send savings and monthly_spend together")
        return self


class MoneyClockOut(BaseModel):
    mode: Literal["exact", "range", "off"]
    range: Bucket | None
    savings: int | None
    monthly_spend: int | None
    runway_months: float | None = Field(description="Exact mode only: savings / monthly spend")
    deadline_offer: bool = Field(
        description="The runway or a legal clock is shorter than a typical search: offer it"
    )
    deadline_reason: Literal["money", "legal"] | None = Field(
        description="Why it is offered; legal when both. Money is never the reason while off"
    )
    note: str


def _ad(who: Principal, column: str, row_id: UUID) -> bytes:
    return crypto.bound_to("money_profile", column, who.workspace_id, who.user_id, row_id)


async def _read(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, with_legal: bool = True
) -> MoneyClockOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT id, runway_mode, range_bucket, savings_enc, monthly_spend_enc"
                " FROM money_profile WHERE workspace_id = %s AND user_id = %s",
                (who.workspace_id, who.user_id),
            )
            row = await cur.fetchone()
        if row is None:
            row = {
                "id": None,
                "runway_mode": "range",
                "range_bucket": None,
                "savings_enc": None,
                "monthly_spend_enc": None,
            }
        savings = spend = None
        if row["savings_enc"] is not None and row["monthly_spend_enc"] is not None:
            dek = await crypto.data_key(conn, kek, who.user_id)
            savings = int(
                crypto.unseal(dek, row["savings_enc"], _ad(who, "savings_enc", row["id"]))
            )
            spend = int(
                crypto.unseal(
                    dek, row["monthly_spend_enc"], _ad(who, "monthly_spend_enc", row["id"])
                )
            )
    mode = row["runway_mode"]
    months = round(savings / spend, 1) if savings is not None and spend else None
    longest = months if months is not None else LONGEST_MONTHS.get(row["range_bucket"] or "")
    typical = rules()["typical_search"]["days"]
    short = longest is not None and longest * DAYS_PER_MONTH < typical
    legal = with_legal and await _legal_offer(pool, kek, who)
    reason: Literal["money", "legal"] | None = (
        "legal" if legal else "money" if short and mode != "off" else None
    )
    return MoneyClockOut(
        mode=mode,
        range=row["range_bucket"],
        savings=savings,
        monthly_spend=spend,
        runway_months=months,
        deadline_offer=reason is not None,
        deadline_reason=reason,
        note=NOTE,
    )


async def _legal_offer(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> bool:
    return (await clocks.status(pool, kek, who)).deadline_offer is not None


async def put(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, body: MoneyClockIn
) -> MoneyClockOut:
    """Switching mode drops the numbers that mode does not use, so off keeps nothing."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT id FROM money_profile WHERE workspace_id = %s AND user_id = %s FOR UPDATE",
            (who.workspace_id, who.user_id),
        )
        found = await cur.fetchone()
        row_id = found[0] if found else uuid7()
        bucket = body.range if body.mode == "range" else None
        savings = spend = None
        if body.mode == "exact":
            dek = await crypto.data_key(conn, kek, who.user_id)
            savings = crypto.seal(dek, str(body.savings).encode(), _ad(who, "savings_enc", row_id))
            spend = crypto.seal(
                dek, str(body.monthly_spend).encode(), _ad(who, "monthly_spend_enc", row_id)
            )
        values: tuple[Any, ...] = (body.mode, bucket, savings, spend)
        if found:
            await conn.execute(
                "UPDATE money_profile SET runway_mode = %s, range_bucket = %s, savings_enc = %s,"
                " monthly_spend_enc = %s, confirmed_at = now(), updated_at = now()"
                " WHERE workspace_id = %s AND id = %s",
                (*values, who.workspace_id, row_id),
            )
        else:
            await conn.execute(
                "INSERT INTO money_profile (id, workspace_id, user_id, runway_mode, range_bucket,"
                " savings_enc, monthly_spend_enc) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (row_id, who.workspace_id, who.user_id, *values),
            )
    return await _read(pool, kek, who)


async def export_money_clock(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> dict[str, Any]:
    """Opened for the download; without the legal-clock part, which is in work_permits."""
    return (await _read(pool, kek, who, with_legal=False)).model_dump(mode="json")


router = APIRouter(
    prefix="/api/v1/me/money-clock",
    tags=["money-clock"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)
Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="getMoneyClock")
async def get_money_clock(request: Request, who: Reader) -> MoneyClockOut:
    """Your own runway estimate. Nothing is stored until you choose a range or numbers."""
    return await _read(request.app.state.pool, request.app.state.kek, who)


@router.put("", operation_id="putMoneyClock")
async def put_money_clock(body: MoneyClockIn, request: Request, who: Writer) -> MoneyClockOut:
    """A range, exact numbers (months of runway = savings / monthly spend), or off (clears them)."""
    return await put(request.app.state.pool, request.app.state.kek, who, body)
