"""The invoice tracker: due dates from net days, overdue and short-paid status, monthly totals, a
formula-safe export and a reminder draft. "Today" is the UTC date, passed into every query, so
the status and the reminders always agree. All money is Decimal, never float.
"""

import csv
import io
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, errors, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.offers import rates
from careeros_api.offers import repo as offers
from careeros_api.offers.invoice_schemas import (
    InvoiceIn,
    InvoiceListOut,
    InvoiceOut,
    InvoicePatch,
    InvoiceSummaryOut,
    MonthTotal,
    ReminderDraftOut,
)
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.platform.spreadsheet import safe_cell

_CENT = Decimal("0.01")
# The export has no row cap, like the other exports.
_ALL = 1_000_000
_REQUIRED = {"number", "amount"}
_SELECT = sql.SQL(
    "SELECT * FROM (SELECT i.id, i.contract_id, c.client, i.number, i.period_start, i.period_end,"
    " i.hours, i.amount, i.currency, i.sent_on, coalesce(i.net_days, c.net_days) AS net_days,"
    " d.due AS due_on, i.paid_on, i.paid_amount, i.created_at,"
    " CASE WHEN i.paid_on IS NOT NULL AND i.paid_amount < i.amount THEN 'short_paid'"
    " WHEN i.paid_on IS NOT NULL THEN 'paid' WHEN i.sent_on IS NULL THEN 'draft'"
    " WHEN d.due < %(today)s THEN 'overdue' ELSE 'open' END AS status,"
    " CASE WHEN i.paid_on IS NOT NULL THEN greatest(coalesce(i.paid_on - d.due, 0), 0)"
    " WHEN d.due < %(today)s THEN %(today)s - d.due ELSE 0 END AS days_late"
    " FROM invoices i JOIN contracts c ON c.workspace_id = i.workspace_id AND c.id = i.contract_id"
    " CROSS JOIN LATERAL (SELECT i.sent_on + coalesce(i.net_days, c.net_days) AS due) d"
    " WHERE i.workspace_id = %(ws)s) x WHERE {} ORDER BY created_at DESC, id DESC LIMIT %(limit)s"
)
CSV_HEADER = (
    "Client",
    "Number",
    "Period start",
    "Period end",
    "Hours",
    "Amount",
    "Currency",
    "Sent",
    "Net days",
    "Due",
    "Paid on",
    "Paid amount",
    "Status",
    "Days late",
)


class DuplicateNumberError(AppError):
    status = 409
    code = "conflict"
    message = "This contract already has an invoice with this number."


def _today() -> Any:
    return datetime.now(UTC).date()


async def _rows(
    conn: AsyncConnection, workspace_id: UUID, where: str = "true", limit: int = _ALL, **params: Any
) -> list[dict[str, Any]]:
    """where is fixed SQL from this module, never user text; values go in params."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _SELECT.format(sql.SQL(where)),
            {"ws": workspace_id, "today": _today(), "limit": limit} | params,
        )
        return await cur.fetchall()


async def _one(conn: AsyncConnection, workspace_id: UUID, invoice_id: UUID) -> dict[str, Any]:
    rows = await _rows(conn, workspace_id, "id = %(id)s", id=invoice_id)
    if not rows:
        raise NotFoundError
    return rows[0]


async def create(pool: AsyncConnectionPool, who: Principal, wanted: InvoiceIn) -> InvoiceOut:
    if wanted.period_end < wanted.period_start:
        raise rates.FieldError(["body", "period_end"], "The period must end on or after its start.")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await offers.owns(conn, who.workspace_id, "contracts", wanted.contract_id):
            raise NotFoundError
        try:
            cur = await conn.execute(
                "INSERT INTO invoices (workspace_id, user_id, contract_id, number, period_start,"
                " period_end, hours, amount, sent_on, net_days) VALUES (%(ws)s, %(user)s,"
                " %(contract_id)s, %(number)s, %(period_start)s, %(period_end)s, %(hours)s,"
                " %(amount)s, %(sent_on)s, %(net_days)s) RETURNING id",
                wanted.model_dump() | {"ws": who.workspace_id, "user": who.user_id},
            )
        except errors.UniqueViolation:
            raise DuplicateNumberError from None
        made = await cur.fetchone()
        if made is None:
            raise RuntimeError("invoice insert returned no row")
        return InvoiceOut.model_validate(await _one(conn, who.workspace_id, made[0]))


async def update(
    pool: AsyncConnectionPool, who: Principal, invoice_id: UUID, change: InvoicePatch
) -> InvoiceOut:
    values = {
        k: v
        for k, v in change.model_dump(exclude_unset=True).items()
        if v is not None or k not in _REQUIRED
    }
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        # Lock first: "Mark paid" copies the amount, so an amount edit at the same moment must
        # wait, never leave paid_amount holding the old amount.
        await conn.execute(
            "SELECT 1 FROM invoices WHERE workspace_id = %s AND id = %s FOR UPDATE",
            (who.workspace_id, invoice_id),
        )
        current = await _one(conn, who.workspace_id, invoice_id)
        paid_on = values.get("paid_on", current["paid_on"])
        if "paid_on" in values and "paid_amount" not in values:
            # Paid without an amount = paid in full; un-paid clears the amount too.
            values["paid_amount"] = values.get("amount", current["amount"]) if paid_on else None
        if paid_on is None and values.get("paid_amount", current["paid_amount"]) is not None:
            raise rates.FieldError(["body", "paid_amount"], "Send the date it was paid as well.")
        if values:
            sets = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in values)
            try:
                await conn.execute(
                    sql.SQL("UPDATE invoices SET {} WHERE workspace_id = %s AND id = %s").format(
                        sets
                    ),
                    (*values.values(), who.workspace_id, invoice_id),
                )
            except errors.UniqueViolation:
                raise DuplicateNumberError from None
        return InvoiceOut.model_validate(await _one(conn, who.workspace_id, invoice_id))


async def delete(pool: AsyncConnectionPool, who: Principal, invoice_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM invoices WHERE workspace_id = %s AND id = %s",
            (who.workspace_id, invoice_id),
        )
    if cur.rowcount != 1:
        raise NotFoundError


async def list_invoices(
    pool: AsyncConnectionPool,
    who: Principal,
    contract_id: UUID | None,
    status: str | None,
    cursor: str | None,
    limit: int,
) -> InvoiceListOut:
    clauses: list[str] = ["true"]
    params: dict[str, Any] = {}
    if contract_id is not None:
        clauses.append("contract_id = %(contract_id)s")
        params["contract_id"] = contract_id
    if status is not None:
        clauses.append("status = %(status)s")
        params["status"] = status
    if cursor:
        clauses.append("(created_at, id) < (%(after_at)s, %(after_id)s)")
        params["after_at"], params["after_id"] = read_cursor(cursor)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _rows(conn, who.workspace_id, " AND ".join(clauses), limit + 1, **params)
    last = rows[limit - 1] if len(rows) > limit else None
    return InvoiceListOut(
        items=[InvoiceOut.model_validate(r) for r in rows[:limit]],
        next_cursor=write_cursor(last["created_at"], last["id"]) if last else None,
    )


async def summary(pool: AsyncConnectionPool, who: Principal) -> InvoiceSummaryOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT to_char(period_end, 'YYYY-MM'), sum(amount), coalesce(sum(paid_amount), 0),"
            " coalesce(sum(amount - coalesce(paid_amount, 0)) FILTER (WHERE sent_on IS NOT NULL"
            " AND (paid_on IS NULL OR paid_amount < amount)), 0)"
            " FROM invoices WHERE workspace_id = %s GROUP BY 1 ORDER BY 1 DESC",
            (who.workspace_id,),
        )
        rows = await cur.fetchall()
    return InvoiceSummaryOut(
        months=[
            MonthTotal(
                month=month,
                invoiced=Decimal(invoiced).quantize(_CENT),
                paid=Decimal(paid).quantize(_CENT),
                owed=Decimal(owed).quantize(_CENT),
            )
            for month, invoiced, paid, owed in rows
        ]
    )


async def export_csv(pool: AsyncConnectionPool, who: Principal) -> str:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _rows(conn, who.workspace_id)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for r in rows:
        writer.writerow(
            safe_cell(None if r[k] is None else str(r[k]))
            for k in (
                "client",
                "number",
                "period_start",
                "period_end",
                "hours",
                "amount",
                "currency",
                "sent_on",
                "net_days",
                "due_on",
                "paid_on",
                "paid_amount",
                "status",
                "days_late",
            )
        )
    return "﻿" + out.getvalue()


def _day(day: Any) -> str:
    return f"{day.day} {day:%b %Y}"


async def reminder_draft(
    pool: AsyncConnectionPool, who: Principal, invoice_id: UUID
) -> ReminderDraftOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        r = await _one(conn, who.workspace_id, invoice_id)
    if r["status"] not in ("overdue", "short_paid"):
        raise rates.FieldError(
            ["path", "invoice_id"], "Only an overdue or short-paid invoice needs a reminder."
        )
    amount = f"{r['amount']:,.2f} USD"
    if r["status"] == "short_paid":
        owed = f"{r['amount'] - r['paid_amount']:,.2f} USD"
        state = f"We received {r['paid_amount']:,.2f} USD of {amount}, so {owed} is still open."
    else:
        state = f"It was due on {_day(r['due_on'])} and is now {r['days_late']} days past due."
    body = (
        "Hello,\n\n"
        f"I hope you are well. This is a friendly reminder about invoice {r['number']}"
        f" for the work from {_day(r['period_start'])} to {_day(r['period_end'])},"
        f" for {amount}. {state}\n\n"
        "Could you please let me know when the payment will be made?\n\n"
        "Thank you,\n"
    )
    return ReminderDraftOut(subject=f"Payment reminder: invoice {r['number']}", body=body)
