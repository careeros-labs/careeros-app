"""Offer cards and the side-by-side compare. Values use each offer's own copy of the converter
assumptions; notes are sealed with the owner's data key and opened only here."""

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.service import list_evidence
from careeros_api.identity import Principal
from careeros_api.offers import counter, rates, repo
from careeros_api.offers.schemas import (
    CounterDraftOut,
    OfferCompared,
    OfferCompareOut,
    OfferFlag,
    OfferIn,
    OfferListOut,
    OfferOut,
    OfferPatch,
    OfferValue,
    RateAssumptions,
)
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.profile.service import default_rate_floors

# A required field sent as null means "leave it", never "clear it".
_REQUIRED = {"vendor_chain", "rate_amount", "tax_term", "pay_when_paid", "status"}


def _ad(workspace_id: UUID, row: dict[str, Any]) -> bytes:
    return crypto.bound_to("offers", "notes_enc", workspace_id, row["user_id"], row["id"])


def _contract(row: dict[str, Any]) -> dict[str, Any] | None:
    if row["contract_id"] is None:
        return None
    until = row["contract_undo_until"]
    return {"id": row["contract_id"], "undo_until": until if until > datetime.now(UTC) else None}


async def _out(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, row: dict[str, Any]
) -> OfferOut:
    notes = None
    if row["notes_enc"] is not None:
        dek = await crypto.data_key(conn, kek, row["user_id"])
        notes = crypto.unseal(dek, row["notes_enc"], _ad(workspace_id, row)).decode()
    return OfferOut.model_validate(
        row
        | {
            "notes": notes,
            "layers": len(row["vendor_chain"]),
            "client_unknown": row["end_client"] is None,
            "rate_period": "year" if row["tax_term"] == "salary" else "hour",
            "contract": _contract(row),
        }
    )


async def _seal_notes(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, row: dict[str, Any], notes: str | None
) -> bytes | None:
    if notes is None:
        return None
    dek = await crypto.data_key(conn, kek, row["user_id"])
    return crypto.seal(dek, notes.encode(), _ad(workspace_id, row))


async def create_offer(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, wanted: OfferIn
) -> OfferOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        for table, linked in (
            ("applications", wanted.application_id),
            ("rtr_records", wanted.rtr_id),
        ):
            if linked is not None and not await repo.owns(conn, who.workspace_id, table, linked):
                raise NotFoundError
        row: dict[str, Any] = {"id": uuid7(), "user_id": who.user_id}
        snapshot = {k: str(v) for k, v in rates.settle(RateAssumptions()).items()}
        await repo.insert(
            conn,
            wanted.model_dump(exclude={"notes"})
            | row
            | {
                "workspace_id": who.workspace_id,
                "notes_enc": await _seal_notes(conn, kek, who.workspace_id, row, wanted.notes),
                "assumptions_snapshot": snapshot,
            },
        )
        saved = await repo.select(conn, who.workspace_id, [row["id"]])
        return await _out(conn, kek, who.workspace_id, saved[0])


async def list_offers(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, cursor: str | None, limit: int
) -> OfferListOut:
    after = read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_page(conn, who.workspace_id, after, limit + 1)
        items = [await _out(conn, kek, who.workspace_id, r) for r in rows[:limit]]
    last = rows[limit - 1] if len(rows) > limit else None
    return OfferListOut(
        items=items, next_cursor=write_cursor(last["created_at"], last["id"]) if last else None
    )


async def get_offer(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, offer_id: UUID
) -> OfferOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.select(conn, who.workspace_id, [offer_id])
        if not rows:
            raise NotFoundError
        return await _out(conn, kek, who.workspace_id, rows[0])


async def update_offer(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, offer_id: UUID, change: OfferPatch
) -> OfferOut:
    values = {
        k: v
        for k, v in change.model_dump(exclude_unset=True).items()
        if v is not None or k not in _REQUIRED
    }
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.select(conn, who.workspace_id, [offer_id])
        if not rows:
            raise NotFoundError
        # A salary is per year, the rest per hour: a new unit needs a new amount.
        unit_changes = (values.get("tax_term", rows[0]["tax_term"]) == "salary") != (
            rows[0]["tax_term"] == "salary"
        )
        if unit_changes and "rate_amount" not in values:
            raise rates.FieldError(
                ["body", "rate_amount"], "Send the new amount when switching salary and hourly."
            )
        if "notes" in values:
            values["notes_enc"] = await _seal_notes(
                conn, kek, who.workspace_id, rows[0], values.pop("notes")
            )
        if values:
            await repo.update(conn, who.workspace_id, offer_id, values)
            rows = await repo.select(conn, who.workspace_id, [offer_id])
        return await _out(conn, kek, who.workspace_id, rows[0])


async def delete_offer(pool: AsyncConnectionPool, who: Principal, offer_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.delete(conn, who.workspace_id, offer_id):
            raise NotFoundError


# Which of the person's rate floors an offer is held against; salary is a full-time floor.
_FLOOR_FOR = {"c2c": "c2c", "1099": "1099", "w2": "w2", "salary": "full_time"}


def below_floor(row: dict[str, Any], floors: dict[str, Any]) -> bool:
    """Only like with like: the same tax type, dollars, and per hour (per year for a salary).
    A floor in another unit decides nothing, so nothing is guessed."""
    floor = floors.get(_FLOOR_FOR[row["tax_term"]])
    period = "year" if row["tax_term"] == "salary" else "hour"
    if (
        not isinstance(floor, dict)
        or floor.get("currency") != "USD"
        or floor.get("period") != period
    ):
        return False
    return bool(row["rate_amount"] < Decimal(str(floor["amount"])))


def flags(row: dict[str, Any], floors: dict[str, Any]) -> list[OfferFlag]:
    found: list[OfferFlag] = []
    if row["pay_when_paid"]:
        found.append("pay_when_paid")
    if (row["net_days"] or 0) >= 60:
        found.append("net_60_or_more")
    if len(row["vendor_chain"]) >= 3:
        found.append("three_or_more_layers")
    if row["end_client"] is None and row["tax_term"] != "salary":
        found.append("client_unknown")
    if below_floor(row, floors):
        found.append("below_rate_floor")
    return found


def cash_gap(row: dict[str, Any], a: dict[str, Decimal]) -> Decimal | None:
    """CO-OFR-09: work is done about 15 days before a month-end invoice, approved in 5, paid net-N.
    Only invoiced work (C2C, 1099) waits; the card's own net days, never the saved default."""
    if row["tax_term"] not in ("c2c", "1099") or row["net_days"] is None:
        return None
    revenue = Decimal(row["rate_amount"]) * rates.paid_hours(4, a)
    days = Decimal(15 + 5 + int(row["net_days"]))
    return (revenue * days / 365).quantize(Decimal(1), ROUND_HALF_UP)


async def compare(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, ids: list[UUID]
) -> OfferCompareOut:
    wanted = list(dict.fromkeys(ids))
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = {r["id"]: r for r in await repo.select(conn, who.workspace_id, wanted)}
        if len(rows) != len(wanted):
            raise NotFoundError
        found = await default_rate_floors(conn, kek, who.workspace_id)
        floors = {f["tax_term"]: f for f in found if isinstance(f, dict)}
        items = []
        for offer_id in wanted:
            row = rows[offer_id]
            a = {k: Decimal(v) for k, v in row["assumptions_snapshot"].items()}
            if row["net_days"] is not None:
                a["net_days"] = Decimal(row["net_days"])
            rates.check_hours(a, ["query", "ids"])
            values = [
                OfferValue(
                    bench_weeks=bench,
                    yearly_value=Decimal(
                        rates.yearly_value(row["rate_amount"], row["tax_term"], bench, a)
                    ).quantize(Decimal(1), ROUND_HALF_UP),
                )
                for bench in rates.BENCH_WEEKS
            ]
            months = row["duration_months"]
            # The middle case (4 bench weeks) is the default everywhere else too.
            middle = values[1].yearly_value
            items.append(
                OfferCompared(
                    offer=await _out(conn, kek, who.workspace_id, row),
                    values=values,
                    contract_value=(middle * months / 12).quantize(Decimal(1), ROUND_HALF_UP)
                    if months
                    else None,
                    flags=flags(row, floors),
                    cash_gap=cash_gap(row, a),
                )
            )
    return OfferCompareOut(items=items, note=rates.NOTE)


async def counter_draft(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, offer_id: UUID, ask: Decimal | None
) -> CounterDraftOut:
    """CO-OFR-06: the offer, the person's floors, its job's text and their confirmed stories."""
    offer = await get_offer(pool, kek, who, offer_id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await default_rate_floors(conn, kek, who.workspace_id)
        job = None
        if offer.application_id is not None:
            cur = await conn.execute(
                "SELECT j.title, j.title || ' ' || j.raw_text FROM applications a"
                " JOIN jobs j ON j.id = a.job_id WHERE a.workspace_id = %s AND a.id = %s",
                (who.workspace_id, offer.application_id),
            )
            job = await cur.fetchone()
    floors = {f["tax_term"]: f for f in found if isinstance(f, dict)}
    stories = (await list_evidence(pool, kek, who)).items
    return counter.draft(
        offer, floors, stories, job[0] if job else None, job[1] if job else None, ask
    )
