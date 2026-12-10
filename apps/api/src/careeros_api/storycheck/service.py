"""Same-story check: what each paper of one application says about the rate, tax term, end
client, duration and start date, side by side. A warning only, never a block: the person decides.

Only values a paper really states count: a field the person filled in (the RTR's rate, the offer's
duration) or a labelled line ("Rate: $70/hr C2C", "Duration: 6 months") in the vendor's mail or
the RTR text. Values are compared in one form ($70/hr = 70 per hour, C2C = corp-to-corp,
6 months = 26 weeks) but shown with the paper's own words. A paper that says nothing is never
filled in: "Rate: open" in the mail and $65/hr in the RTR is a gap, not a difference.

Availability is not checked: a submit-card share keeps who got the card, not the date it said.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from itertools import combinations
from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import repo as applications
from careeros_api.identity import Principal
from careeros_api.jobs.pay_text import pay_in_text
from careeros_api.jobs.requisitions import norm_company
from careeros_api.mailjobs.vendor import _fields as labelled
from careeros_api.offers import repo as offers
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.rtr import repo as rtrs
from careeros_api.rtr.schemas import RtrOut
from careeros_api.rtr.service import Opener
from careeros_api.storycheck import repo
from careeros_api.storycheck.schemas import (
    StoryCheckDifference,
    StoryCheckField,
    StoryCheckOut,
    StoryCheckSource,
    StoryCheckValue,
)

_TERM = re.compile(r"(?<!\w)(?:(c2c|corp[- ]?(?:to|2)[- ]?corp)|(w-?2)|(1099))(?![\w-])", re.I)
_LENGTH = re.compile(r"(\d{1,3})\s*\+?\s*(months?|mos?|years?|yrs?|weeks?|wks?)\b", re.I)
_RANGE = re.compile(r"\d\s*(?:-|\u2013|to)\s*\d")
_TERM_WORDS = {"c2c": "C2C", "w2": "W2", "1099": "1099", "salary": "Salary"}
_PER = {"hour": "/hr", "day": "/day", "week": "/wk", "month": "/mo", "year": "/yr"}
# Papers that come from the vendor: a field they leave out is shown as a gap. The offer and the
# contract are the person's own notes; a field left empty there is their choice.
_SLOTS: dict[StoryCheckSource, set[StoryCheckField]] = {
    "vendor_mail": {"rate", "client", "duration"},
    "rtr": {"rate", "client"},
}
_FIELDS: tuple[StoryCheckField, ...] = ("rate", "tax_term", "client", "duration", "start")
NOT_CHECKED: list[StoryCheckField] = ["availability"]

Rate = tuple[Decimal, Decimal, str]


@dataclass(frozen=True)
class Paper:
    source: StoryCheckSource
    vendor: str | None
    at: datetime | None


@dataclass(frozen=True)
class Said:
    paper: int
    field: StoryCheckField
    same: Any  # the value in one form, for comparing
    value: str
    quote: str


def _money(amount: Decimal) -> str:
    return f"${amount:,.2f}".removesuffix(".00")


def rate_of(quote: str) -> Rate | None:
    pay = pay_in_text(f"Rate: {quote}")
    if pay is None or pay.min is None or pay.period not in _PER:
        return None
    return (pay.min, pay.max or pay.min, pay.period)


def term_of(quote: str) -> str | None:
    """The tax term when the words name exactly one: "C2C or W2" names none."""
    found = {"c2c" if m[1] else "w2" if m[2] else "1099" for m in _TERM.finditer(quote)}
    return found.pop() if len(found) == 1 else None


def months_of(quote: str) -> Decimal | None:
    """ "6+ months", "26 weeks", "1 year"; a range ("6-12 months") is not one length."""
    found = _LENGTH.findall(quote)
    if len(found) != 1 or _RANGE.search(quote):
        return None
    number, unit = Decimal(found[0][0]), found[0][1][0].casefold()
    return number * 12 if unit == "y" else number * 12 / 52 if unit == "w" else number


def _rate_said(paper: int, rate: Rate, quote: str) -> Said:
    low, high, period = rate
    shown = _money(low) if low == high else f"{_money(low)}-{_money(high)}"
    return Said(paper, "rate", rate, f"{shown}{_PER[period]}", quote)


def _term_said(paper: int, term: str, quote: str) -> Said:
    return Said(paper, "tax_term", term, _TERM_WORDS[term], quote)


def _client_said(paper: int, name: str, quote: str) -> Said:
    return Said(paper, "client", norm_company(name), name, quote)


def _months_said(paper: int, months: Decimal, quote: str) -> Said:
    shown = f"{months.quantize(Decimal('0.1')).normalize():f}"
    return Said(paper, "duration", months, f"{shown} months", quote)


def _start_said(paper: int, day: date, quote: str) -> Said:
    return Said(paper, "start", day, f"{day.day} {day:%b %Y}", quote)


def _from_lines(
    paper: int, rate: str | None, client: str | None, length: str | None
) -> Iterator[Said]:
    if rate and (found := rate_of(rate)):
        yield _rate_said(paper, found, rate)
    if rate and (term := term_of(rate)):
        yield _term_said(paper, term, rate)
    if client:
        yield _client_said(paper, client, client)
    if length and (months := months_of(length)) is not None:
        yield _months_said(paper, months, length)


def _mail(paper: int, job: dict[str, Any]) -> tuple[Paper, list[Said]]:
    """The job keeps the mail's labelled fields as "Rate: ..." lines (mail.repo._summary)."""
    lines = dict(line.partition(": ")[::2] for line in (job["raw_text"] or "").splitlines())
    said = _from_lines(paper, lines.get("Rate"), lines.get("Client"), lines.get("Duration"))
    return Paper("vendor_mail", lines.get("Sent by"), job["posted_at"]), list(said)


def _rtr(paper: int, rtr: RtrOut) -> tuple[Paper, list[Said]]:
    text = {name: values[0] for name, values in labelled(rtr.rtr_text or "").items()}
    said: list[Said] = []
    if rtr.rate_per_hour is not None:
        rate = (rtr.rate_per_hour, rtr.rate_per_hour, "hour")
        said.append(_rate_said(paper, rate, f"Rate per hour: {rtr.rate_per_hour}"))
    if rtr.tax_term is not None:
        said.append(_term_said(paper, rtr.tax_term, f"Tax term: {_TERM_WORDS[rtr.tax_term]}"))
    if rtr.end_client is not None:
        said.append(_client_said(paper, rtr.end_client, f"End client: {rtr.end_client}"))
    # The RTR text counts only for what its fields leave out.
    have = {s.field for s in said}
    said += [
        s
        for s in _from_lines(paper, text.get("rate"), text.get("client"), text.get("duration"))
        if s.field not in have
    ]
    return Paper("rtr", rtr.vendor, rtr.signed_at), said


def _offer(paper: int, row: dict[str, Any]) -> tuple[Paper, list[Said]]:
    period = "year" if row["tax_term"] == "salary" else "hour"
    amount = row["rate_amount"]
    said = [
        _rate_said(paper, (amount, amount, period), f"Rate: {amount} per {period}"),
        _term_said(paper, row["tax_term"], f"Tax term: {_TERM_WORDS[row['tax_term']]}"),
    ]
    if row["end_client"]:
        said.append(_client_said(paper, row["end_client"], f"End client: {row['end_client']}"))
    if row["duration_months"]:
        months = Decimal(row["duration_months"])
        said.append(_months_said(paper, months, f"Duration: {row['duration_months']} months"))
    if row["start_date"]:
        said.append(_start_said(paper, row["start_date"], f"Start: {row['start_date']}"))
    vendor = row["vendor_chain"][0] if row["vendor_chain"] else None
    return Paper("offer", vendor, row["created_at"]), said


def _contract(paper: int, row: dict[str, Any]) -> tuple[Paper, list[Said]]:
    said: list[Said] = []
    if row["rate_history"]:
        # The first rate is the one agreed; an extension may change it on purpose.
        first = row["rate_history"][0]
        amount = Decimal(first["amount"])
        rate = (amount, amount, first["period"])
        said.append(_rate_said(paper, rate, f"Rate: {first['amount']} per {first['period']}"))
        term = first["tax_term"]
        said.append(_term_said(paper, term, f"Tax term: {_TERM_WORDS[term]}"))
    if row["client"]:
        said.append(_client_said(paper, row["client"], f"Client: {row['client']}"))
    if row["start_date"]:
        said.append(_start_said(paper, row["start_date"], f"Start: {row['start_date']}"))
    vendor = row["vendor_chain"][0] if row["vendor_chain"] else None
    return Paper("contract", vendor, row["created_at"]), said


def _equal(a: Any, b: Any) -> bool:
    return bool(a == b)


def _rates_agree(a: Rate, b: Rate) -> bool:
    return a[2] == b[2] and a[0] <= b[1] and b[0] <= a[1]


_AGREE: dict[StoryCheckField, Callable[[Any, Any], bool]] = {
    "rate": _rates_agree,
    "duration": lambda a, b: abs(a - b) < Decimal("0.5"),
}


def compare(papers: list[Paper], said: list[Said]) -> list[StoryCheckDifference]:
    terms = {s.paper: s.same for s in said if s.field == "tax_term"}
    out = []
    for field in _FIELDS:
        found = [s for s in said if s.field == field]
        agree = _AGREE.get(field, _equal)
        differs = any(not agree(a.same, b.same) for a, b in combinations(found, 2))
        stated = {s.paper for s in found}
        gaps = [
            p.source
            for n, p in enumerate(papers)
            if field in _SLOTS.get(p.source, set()) and n not in stated
        ]
        if not differs and not (found and gaps):
            continue
        values = [
            StoryCheckValue(
                source=papers[s.paper].source,
                vendor=papers[s.paper].vendor,
                value=s.value,
                quote=s.quote,
                at=papers[s.paper].at,
            )
            for s in found
        ]
        out.append(
            StoryCheckDifference(
                field=field,
                level="differs" if differs else "missing",
                values=values,
                missing_in=list(dict.fromkeys(gaps)),
                different_tax_terms=field == "rate"
                and len({terms[s.paper] for s in found if s.paper in terms}) > 1,
            )
        )
    return out


async def story_check(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, application_id: UUID
) -> StoryCheckOut:
    ws, me = who.workspace_id, who.user_id
    async with scoped_tx(pool, user_id=me, workspace_id=ws) as conn:
        if await applications.owner(conn, ws, application_id) != me:
            raise NotFoundError
        app = await applications.get(conn, ws, application_id)
        if app is None:
            raise NotFoundError
        found: list[tuple[Paper, list[Said]]] = []
        job = await repo.job(conn, app["job_id"])
        if job is not None and job["kind"] == "vendor_requirement":
            found.append(_mail(len(found), job))
        offer_rows = await offers.select(
            conn, ws, await repo.offer_ids(conn, ws, me, application_id)
        )
        linked = [r["rtr_id"] for r in offer_rows if r["rtr_id"] is not None]
        opener = Opener(conn, kek)
        for rtr_id in await repo.rtr_ids(conn, ws, me, app["job_id"], linked):
            if (row := await rtrs.get(conn, ws, rtr_id)) is not None:
                found.append(_rtr(len(found), await opener.out(ws, row)))
        for row in sorted(offer_rows, key=lambda r: r["created_at"]):
            found.append(_offer(len(found), row))
        for row in await repo.contracts(conn, ws, me, application_id):
            found.append(_contract(len(found), row))
    papers = [paper for paper, _ in found]
    said = [s for _, stated in found for s in stated]
    differences = compare(papers, said)
    return StoryCheckOut(
        application_id=application_id,
        all_consistent=all(d.level != "differs" for d in differences),
        differences=differences,
        sources_read=list(dict.fromkeys(p.source for p in papers)),
        fields_compared=[f for f in _FIELDS if len({s.paper for s in said if s.field == f}) > 1],
        not_checked=NOT_CHECKED,
    )
