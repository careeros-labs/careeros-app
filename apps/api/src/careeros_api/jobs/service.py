"""Job search and job detail for a signed-in user."""

import base64
import binascii
import json
from datetime import UTC, datetime
from typing import Any, get_args
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs import repo
from careeros_api.jobs.repo import JobFilters
from careeros_api.jobs.schemas import (
    ActivityOut,
    CompanyOut,
    EmploymentFact,
    EmploymentType,
    JobCard,
    JobDetail,
    JobSearchOut,
    Money,
    PayOut,
    PayPeriod,
    SourceOut,
    TaxTermsFact,
    TextFact,
    Workplace,
)
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import InvalidCursorError, NotFoundError


async def search(
    pool: AsyncConnectionPool,
    who: Principal,
    filters: JobFilters,
    cursor: str | None,
    limit: int,
) -> JobSearchOut:
    after = _read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows, total = await repo.search_jobs(conn, filters, after, limit + 1)
    page = rows[:limit]
    more = len(rows) > limit
    return JobSearchOut(
        items=[_card(row) for row in page],
        next_cursor=_write_cursor(page[-1]) if more and page else None,
        approx_total=total,
    )


async def get(pool: AsyncConnectionPool, who: Principal, job_id: UUID) -> JobDetail:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get_job(conn, job_id)
    if row is None:
        raise NotFoundError
    card = _card(row)
    opened = row["posted_at"] or row["first_seen_at"]
    return JobDetail(
        **card.model_dump(),
        description=row["raw_text"],
        apply_url=row["apply_url"],
        source=SourceOut(name=row["source"], url=row["url"]),
        activity=ActivityOut(days_open=max(0, (datetime.now(UTC) - opened).days)),
    )


def _card(row: dict[str, Any]) -> JobCard:
    facts: dict[str, Any] = row["facts"]
    company = (
        CompanyOut(id=row["company_id"], name=row["company_name"], kind="unknown")
        if row["company_id"]
        else None
    )
    places = _value(facts.get("location"))
    return JobCard(
        id=row["id"],
        title=row["title"],
        company=company,
        locations=places if isinstance(places, list) else [],
        workplace=_allowed(_value(facts.get("workplace")), Workplace),
        employment_type=EmploymentFact(**_list_fact(facts.get("employment_type"), EmploymentType)),
        tax_terms=TaxTermsFact(**_list_fact(facts.get("tax_terms"), None)),
        pay=_pay(facts.get("pay")),
        end_client=TextFact(**_fact(facts.get("end_client"))),
        posted_at=row["posted_at"],
        first_seen_at=row["first_seen_at"],
        fit=None,
        closed=row["status"] != "active",
    )


def _value(stored: Any) -> Any:
    """Stored facts say {"value": "unknown"} when there is no proof; the API says null."""
    if not isinstance(stored, dict):
        return None
    value = stored.get("value")
    return None if value == "unknown" else value


def _fact(stored: Any) -> dict[str, Any]:
    value = _value(stored)
    if value is None or not isinstance(stored, dict):
        return {}
    return {
        "value": value,
        "quote": stored.get("quote"),
        "source": stored.get("source"),
        "confidence": stored.get("confidence"),
    }


def _list_fact(stored: Any, allowed: Any) -> dict[str, Any]:
    fact = _fact(stored)
    if not fact:
        return {}
    values = fact["value"] if isinstance(fact["value"], list) else [fact["value"]]
    known = [v for v in values if allowed is None or v in get_args(allowed)]
    return {**fact, "value": known} if known else {}


def _allowed(value: Any, choices: Any) -> Any:
    return value if value in get_args(choices) else None


def _pay(stored: Any) -> PayOut | None:
    value = _value(stored)
    if not isinstance(value, dict) or not isinstance(stored, dict):
        return None
    currency = value.get("currency") or "unknown"
    period = _PERIODS.get(str(value.get("period")), "unknown")

    def money(amount: Any) -> Money | None:
        return Money(amount=str(amount), currency=currency, period=period) if amount else None

    return PayOut(
        min=money(value.get("min")), max=money(value.get("max")), quote=stored.get("quote")
    )


_PERIODS: dict[str, PayPeriod] = {p: p for p in get_args(PayPeriod)}


def _write_cursor(row: dict[str, Any]) -> str:
    when: datetime = row["posted_at"] or row["first_seen_at"]
    raw = json.dumps({"t": when.isoformat(), "id": str(row["id"])}).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _read_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        data = json.loads(raw)
        return datetime.fromisoformat(data["t"]), UUID(data["id"])
    except (binascii.Error, ValueError, KeyError, TypeError) as exc:
        raise InvalidCursorError from exc
