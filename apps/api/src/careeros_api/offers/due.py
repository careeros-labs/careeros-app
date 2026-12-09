"""Money items that need the person, from each module's own read functions so the rules (what is
expiring, overdue or waiting too long) live in one place. Read only. "Today" is the UTC date."""

from datetime import UTC, datetime, timedelta

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.offers import contracts, insurance, invoices, timesheets
from careeros_api.offers.due_schemas import DueItem, DueListOut
from careeros_api.platform.crypto import Kek
from careeros_api.platform.pagination import MAX_LIMIT

WINDOW = timedelta(days=30)


async def money_due(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> DueListOut:
    today = datetime.now(UTC).date()
    items: list[DueItem] = []

    for p in (await insurance.list_policies(pool, kek, who)).items:
        if p.status == "ok":
            continue
        words = insurance.KIND_WORDS[p.kind]
        message = (
            f"Expired on {p.expires_on:%d %b %Y}."
            if p.status == "expired"
            else f"Ends in {p.days_left} days."
        )
        items.append(
            DueItem(
                kind="insurance_expiring",
                due_on=p.expires_on,
                title=f"{p.insurer} ({words})",
                message=message,
                policy_id=p.id,
            )
        )

    # shortcut: the newest page of contracts (100); add paging when a person has more.
    running = [
        c
        for c in (await contracts.list_contracts(pool, who, None, MAX_LIMIT)).items
        if c.status not in contracts.OVER_STATUSES
    ]
    for c in running:
        name = c.client or "Your contract"
        if c.end_date and today <= c.end_date <= today + WINDOW:
            items.append(
                DueItem(
                    kind="contract_ending",
                    due_on=c.end_date,
                    title=name,
                    message=f"Ends in {(c.end_date - today).days} days.",
                    contract_id=c.id,
                )
            )
        for sheet in (await timesheets.list_for(pool, who, c.id)).items:
            if sheet.status == "waiting_too_long" and sheet.submitted_on:
                items.append(
                    DueItem(
                        kind="timesheet_waiting",
                        due_on=sheet.submitted_on,
                        title=f"{name}: week of {sheet.week_start:%d %b %Y}",
                        message=(
                            f"Not approved after {sheet.working_days_waiting} working days. "
                            "Ask the approver."
                        ),
                        contract_id=c.id,
                        timesheet_id=sheet.id,
                    )
                )

    for status in ("overdue", "short_paid"):
        page = await invoices.list_invoices(pool, who, None, status, None, MAX_LIMIT)
        for inv in page.items:
            items.append(
                DueItem(
                    kind="invoice_overdue",
                    due_on=inv.due_on or inv.period_end,
                    title=f"{inv.number} · {inv.client or 'Client unknown'}",
                    message=(
                        f"{inv.days_late} days late."
                        if status == "overdue"
                        else "Paid in part; the rest is still owed."
                    ),
                    contract_id=inv.contract_id,
                    invoice_id=inv.id,
                )
            )
    return DueListOut(items=sorted(items, key=lambda i: (i.due_on, i.kind)))
