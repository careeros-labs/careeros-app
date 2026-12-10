"""Insurance for C2C work: policies (what a certificate of insurance shows) and the cover each
contract requires, checked against them. Policy numbers are sealed with the owner's data key and
opened only here. "Today" is the UTC date."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection, errors, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.offers import repo as offers
from careeros_api.offers.insurance_schemas import (
    ContractInsuranceOut,
    InsurancePolicyIn,
    InsurancePolicyListOut,
    InsurancePolicyOut,
    InsurancePolicyPatch,
    InsuranceRequirementIn,
    InsuranceRequirementOut,
    RequirementStatus,
)
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError

EXPIRING_DAYS = 30
KIND_WORDS = {
    "general_liability": "general liability",
    "professional_liability": "professional liability (E&O)",
    "workers_comp": "workers' comp",
    "cyber": "cyber",
    "other": "other",
}
_POLICY = sql.SQL(
    "SELECT id, user_id, kind, insurer, policy_number_enc, limit_amount, expires_on, created_at"
    " FROM insurance_policies WHERE workspace_id = %s"
)


class DuplicateRequirementError(AppError):
    status = 409
    code = "conflict"
    message = "This contract already requires that kind of insurance. Remove it to change it."


def _today() -> date:
    return datetime.now(UTC).date()


def _dollars(amount: Decimal) -> str:
    """Whole dollars when the amount is whole, else cents, so "asks $2,000,000; your policy covers
    $1,999,999.50" never reads as the same number."""
    return f"${amount:,.0f}" if amount == amount.to_integral_value() else f"${amount:,.2f}"


def _ad(workspace_id: UUID, row: dict[str, Any]) -> bytes:
    return crypto.bound_to(
        "insurance_policies", "policy_number_enc", workspace_id, row["user_id"], row["id"]
    )


async def _policies(
    conn: AsyncConnection,
    workspace_id: UUID,
    extra: str = "",
    params: tuple[Any, ...] = (),
    *,
    lock: bool = False,
) -> list[dict[str, Any]]:
    """extra is fixed SQL from this module, never user text; values go in params."""
    tail = " FOR UPDATE" if lock else ""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} {} ORDER BY expires_on, id" + tail).format(_POLICY, sql.SQL(extra)),
            (workspace_id, *params),
        )
        return await cur.fetchall()


def mask(number: str) -> str:
    """'PL-12345' -> '•••• 2345': enough to tell policies apart, not enough to use. Under 8
    characters the last 4 would be most of it, so all of it is hidden."""
    return f"•••• {number[-4:]}" if len(number) >= 8 else "••••"


async def _out(
    conn: AsyncConnection,
    kek: Kek,
    workspace_id: UUID,
    row: dict[str, Any],
    *,
    full: bool = False,
) -> InsurancePolicyOut:
    """The number is masked unless `full`: the single-policy read and the person's own export."""
    number = None
    if row["policy_number_enc"] is not None:
        dek = await crypto.data_key(conn, kek, row["user_id"])
        number = crypto.unseal(dek, row["policy_number_enc"], _ad(workspace_id, row)).decode()
        number = number if full else mask(number)
    days_left = (row["expires_on"] - _today()).days
    status = "expired" if days_left < 0 else "expiring" if days_left <= EXPIRING_DAYS else "ok"
    return InsurancePolicyOut.model_validate(
        row | {"policy_number": number, "status": status, "days_left": days_left}
    )


async def _seal(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, row: dict[str, Any], number: str | None
) -> bytes | None:
    if number is None:
        return None
    dek = await crypto.data_key(conn, kek, row["user_id"])
    return crypto.seal(dek, number.encode(), _ad(workspace_id, row))


async def list_policies(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, *, full: bool = False
) -> InsurancePolicyListOut:
    """`full` only for the person's own export; the screen shows masked numbers."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _policies(conn, who.workspace_id)
        return InsurancePolicyListOut(
            items=[await _out(conn, kek, who.workspace_id, r, full=full) for r in rows]
        )


async def get_policy(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, policy_id: UUID
) -> InsurancePolicyOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await _policies(conn, who.workspace_id, "AND id = %s", (policy_id,))
        if not found:
            raise NotFoundError
        return await _out(conn, kek, who.workspace_id, found[0], full=True)


async def create_policy(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, wanted: InsurancePolicyIn
) -> InsurancePolicyOut:
    row: dict[str, Any] = {"id": uuid7(), "user_id": who.user_id}
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await conn.execute(
            "INSERT INTO insurance_policies (id, workspace_id, user_id, kind, insurer,"
            " policy_number_enc, limit_amount, expires_on) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                row["id"],
                who.workspace_id,
                who.user_id,
                wanted.kind,
                wanted.insurer,
                await _seal(conn, kek, who.workspace_id, row, wanted.policy_number),
                wanted.limit_amount,
                wanted.expires_on,
            ),
        )
        found = await _policies(conn, who.workspace_id, "AND id = %s", (row["id"],))
        return await _out(conn, kek, who.workspace_id, found[0])


async def update_policy(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    policy_id: UUID,
    change: InsurancePolicyPatch,
) -> InsurancePolicyOut:
    values = change.model_dump(exclude_unset=True)
    for required in ("insurer", "limit_amount", "expires_on"):
        if values.get(required, 0) is None:
            values.pop(required)  # null on a required field means "leave it"
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await _policies(conn, who.workspace_id, "AND id = %s", (policy_id,), lock=True)
        if not found:
            raise NotFoundError
        if "policy_number" in values:
            number = values.pop("policy_number")
            values["policy_number_enc"] = await _seal(conn, kek, who.workspace_id, found[0], number)
        if values:
            sets = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in values)
            await conn.execute(
                sql.SQL(
                    "UPDATE insurance_policies SET {} WHERE workspace_id = %s AND id = %s"
                ).format(sets),
                (*values.values(), who.workspace_id, policy_id),
            )
        found = await _policies(conn, who.workspace_id, "AND id = %s", (policy_id,))
        return await _out(conn, kek, who.workspace_id, found[0])


async def delete_policy(pool: AsyncConnectionPool, who: Principal, policy_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM insurance_policies WHERE workspace_id = %s AND id = %s",
            (who.workspace_id, policy_id),
        )
    if cur.rowcount != 1:
        raise NotFoundError


def _best(policies: list[InsurancePolicyOut]) -> InsurancePolicyOut | None:
    """The policy that covers it best: one still in force, then the highest cover, then the
    latest expiry."""
    if not policies:
        return None
    return max(policies, key=lambda p: (p.status != "expired", p.limit_amount, p.expires_on))


def _requirement(
    row: dict[str, Any], policies: list[InsurancePolicyOut]
) -> InsuranceRequirementOut:
    words = KIND_WORDS[row["kind"]]
    best = _best([p for p in policies if p.kind == row["kind"]])
    minimum = row["minimum_amount"]
    status: RequirementStatus
    if best is None:
        status, message = "missing", f"No {words} policy on file."
    elif best.status == "expired":
        status, message = "expired", f"Your {words} policy expired on {best.expires_on:%d %b %Y}."
    elif best.limit_amount < minimum:
        status = "too_low"
        message = (
            f"The contract asks {_dollars(minimum)}; your policy covers "
            f"{_dollars(best.limit_amount)}."
        )
    elif best.status == "expiring":
        status = "expiring"
        message = f"Your {words} policy ends in {best.days_left} days ({best.expires_on:%d %b %Y})."
    else:
        status = "ok"
        message = f"Covered: {_dollars(best.limit_amount)} until {best.expires_on:%d %b %Y}."
    return InsuranceRequirementOut(
        id=row["id"],
        kind=row["kind"],
        minimum_amount=minimum,
        status=status,
        policy=best,
        message=message,
    )


async def _contract_insurance(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, contract_id: UUID
) -> ContractInsuranceOut:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, kind, minimum_amount FROM contract_insurance"
            " WHERE workspace_id = %s AND contract_id = %s ORDER BY created_at, id",
            (workspace_id, contract_id),
        )
        needs = await cur.fetchall()
    policies = [await _out(conn, kek, workspace_id, r) for r in await _policies(conn, workspace_id)]
    return ContractInsuranceOut(
        contract_id=contract_id, requirements=[_requirement(r, policies) for r in needs]
    )


async def get_contract_insurance(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, contract_id: UUID
) -> ContractInsuranceOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await offers.owns(conn, who.workspace_id, "contracts", contract_id):
            raise NotFoundError
        return await _contract_insurance(conn, kek, who.workspace_id, contract_id)


async def add_requirement(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    contract_id: UUID,
    wanted: InsuranceRequirementIn,
) -> ContractInsuranceOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await offers.owns(conn, who.workspace_id, "contracts", contract_id):
            raise NotFoundError
        try:
            await conn.execute(
                "INSERT INTO contract_insurance (workspace_id, user_id, contract_id, kind,"
                " minimum_amount) VALUES (%s, %s, %s, %s, %s)",
                (who.workspace_id, who.user_id, contract_id, wanted.kind, wanted.minimum_amount),
            )
        except errors.UniqueViolation:
            raise DuplicateRequirementError from None
        return await _contract_insurance(conn, kek, who.workspace_id, contract_id)


async def remove_requirement(
    pool: AsyncConnectionPool, who: Principal, contract_id: UUID, requirement_id: UUID
) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM contract_insurance WHERE workspace_id = %s AND contract_id = %s"
            " AND id = %s",
            (who.workspace_id, contract_id, requirement_id),
        )
    if cur.rowcount != 1:
        raise NotFoundError
