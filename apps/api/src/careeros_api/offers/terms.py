"""The contract term checklist: what to look for in a contract before signing. The person marks
each item; CareerOS never reads the contract or says whether a clause is fair or legal."""

from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.offers.schemas import TermItem, TermOut, TermsOut, TermsPatch
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.platform.versions import check_version

NOTE = (
    "A list to read your contract with, not legal advice. If a term is unclear or worries you, ask "
    "a lawyer before you sign."
)
TERMS: tuple[tuple[TermItem, str, str], ...] = (
    (
        "payment_terms",
        "Payment terms",
        "How many days after your invoice you are paid (net 30, net 45).",
    ),
    (
        "pay_when_paid",
        "Pay when paid",
        "Whether the vendor pays you only after the client pays them; then you carry the delay.",
    ),
    (
        "termination_notice",
        "Ending the contract",
        "How many days' notice each side gives, and whether they can end it at once.",
    ),
    (
        "non_compete",
        "Non-compete",
        "Whether it stops you working for others after; some states do not allow these.",
    ),
    (
        "non_solicit",
        "Non-solicit",
        "Whether, and for how long, you may not join the client directly.",
    ),
    (
        "right_to_hire_fee",
        "Right-to-hire fee",
        "Whether the client pays a fee if it hires you full time, and if that limits you.",
    ),
    (
        "insurance",
        "Insurance",
        "Which insurance you must carry (general liability, E&O) and the limits asked.",
    ),
    ("hours_cap", "Hours and overtime", "A weekly hours cap, and how extra hours are paid."),
    ("renewal", "Renewal", "Whether it renews by itself, and how an extension is agreed."),
    (
        "intellectual_property",
        "Who owns the work",
        "Who owns what you build, and whether your own tools stay yours.",
    ),
    ("exclusivity", "Other work", "Whether you may work on other contracts at the same time."),
)


def _out(contract_id: UUID, marks: dict[str, Any], version: int) -> TermsOut:
    items = [
        TermOut(item=item, label=label, what_to_check=check, state=marks.get(item, "unchecked"))
        for item, label, check in TERMS
    ]
    return TermsOut(
        contract_id=contract_id,
        items=items,
        checked=sum(i.state != "unchecked" for i in items),
        to_ask=sum(i.state == "ask" for i in items),
        note=NOTE,
        version=version,
    )


async def get_terms(pool: AsyncConnectionPool, who: Principal, contract_id: UUID) -> TermsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT terms, version FROM contracts WHERE workspace_id = %s AND id = %s",
            (who.workspace_id, contract_id),
        )
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError
    return _out(contract_id, row[0], row[1])


async def update_terms(
    pool: AsyncConnectionPool,
    who: Principal,
    contract_id: UUID,
    change: TermsPatch,
    version: int | None = None,
) -> TermsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT terms, version FROM contracts WHERE workspace_id = %s AND id = %s FOR UPDATE",
            (who.workspace_id, contract_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise NotFoundError
        check_version(version, row[1])
        # Unchecked is the default, so it is not stored.
        marks = {k: v for k, v in (row[0] | change.items).items() if v != "unchecked"}
        await conn.execute(
            "UPDATE contracts SET terms = %s, version = version + 1"
            " WHERE workspace_id = %s AND id = %s",
            (Jsonb(marks), who.workspace_id, contract_id),
        )
    return _out(contract_id, marks, row[1] + 1)
