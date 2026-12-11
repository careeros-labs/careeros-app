"""The fixed tool list. Each read tool calls an existing service inside the person's own scope and
returns (what it looked at, quoted lines). The model picks a name and arguments; arguments are
checked here, so nothing it writes can reach anything else. Draft tools only return words."""

from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Annotated, Any

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.applications import service as applications
from careeros_api.applications.schemas import ApplicationStage, ListFilters
from careeros_api.identity import Principal
from careeros_api.jobs import service as jobs
from careeros_api.jobs.repo import JobFilters
from careeros_api.jobs.schemas import EmploymentType, TaxTerm
from careeros_api.network import service as vendors
from careeros_api.platform.db import scoped_tx
from careeros_api.rtr import service as rtrs
from careeros_api.rtr.schemas import RtrStatus
from careeros_api.sources.readers.remoteok import NO_AI_SOURCES

SHOWN = 10
# The names a job card gives the sources whose text the AI must never get.
NO_AI_NAMES = {jobs.NAMED_SOURCES[s] for s in NO_AI_SOURCES}
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchJobsArgs(_Args):
    q: Short | None = None
    tax_terms: Annotated[list[TaxTerm], Field(max_length=3)] = []
    employment_type: Annotated[list[EmploymentType], Field(max_length=3)] = []
    min_rate: Annotated[Decimal, Field(ge=0, le=1000, description="USD per hour")] | None = None
    posted_within_days: Annotated[int, Field(ge=1, le=90)] | None = None


class ListApplicationsArgs(_Args):
    stage: ApplicationStage | None = None


class ListRtrsArgs(_Args):
    status: RtrStatus | None = None
    vendor: Short | None = None


class VendorStatsArgs(_Args):
    pass


class DraftReplyArgs(_Args):
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


Result = tuple[str, list[str]]  # what it looked at, then the quoted lines
Run = Callable[[Request, Principal, Any], Awaitable[Result]]


def _day(when: object) -> str:
    return str(when)[:10] if when else "unknown date"


async def search_jobs(request: Request, who: Principal, args: Any) -> Result:
    state = request.app.state
    filters = JobFilters(
        q=args.q,
        tax_terms=tuple(args.tax_terms),
        employment_type=tuple(args.employment_type),
        min_rate=args.min_rate,
        posted_within_days=args.posted_within_days,
        hide_not_open=True,
    )
    found = await jobs.search(state.pool, state.kek, who, filters, None, SHOWN)
    lines, hidden = [], 0
    for card in found.items:
        if card.via in NO_AI_NAMES:  # shown in the jobs list, never given to the model
            hidden += 1
            continue
        company = card.company.name if card.company else card.company_as_given.value
        pay = card.pay.quote if card.pay and card.pay.quote else "pay not stated"
        terms = ",".join(card.tax_terms.value or []) or "terms not stated"
        lines.append(f"{card.title} | {company} | {terms} | {pay} | posted {_day(card.posted_at)}")
    summary = f"Searched your jobs: {len(lines)} jobs shown to the assistant"
    if hidden:
        summary += f" ({hidden} from Remote OK left out: its text never goes to the AI)"
    return summary, lines


async def list_applications(request: Request, who: Principal, args: Any) -> Result:
    stages = (args.stage,) if args.stage else ()
    page = await applications.list_applications(
        request.app.state.pool, who, ListFilters(stages=stages), None, SHOWN
    )
    async with scoped_tx(
        request.app.state.pool, user_id=who.user_id, workspace_id=who.workspace_id
    ) as conn:
        cur = await conn.execute(
            "SELECT id FROM jobs WHERE id = ANY(%s) AND source = ANY(%s)",
            ([a.job.id for a in page.items], list(NO_AI_SOURCES)),
        )
        barred = {row[0] for row in await cur.fetchall()}
    shown = [a for a in page.items if a.job.id not in barred]
    lines = [
        f"{a.job.title} | {a.job.company_name or 'company unknown'} | {a.stage}"
        f" | changed {_day(a.stage_changed_at)}"
        for a in shown
    ]
    summary = f"Read your applications: {len(lines)} listed"
    if barred:
        summary += f" ({len(barred)} from Remote OK left out: its text never goes to the AI)"
    return summary, lines


async def list_rtrs(request: Request, who: Principal, args: Any) -> Result:
    state = request.app.state
    page = await rtrs.list_rtrs(
        state.pool, state.kek, who, args.status, args.vendor, None, None, SHOWN
    )
    lines = [
        f"{r.vendor} | {r.end_client or 'end client unknown'} | {r.title} | {r.status}"
        f" | rate {r.rate_per_hour or 'not stated'} | signed {_day(r.signed_at)}"
        for r in page.items
    ]
    return f"Read your RTR log: {len(lines)} listed", lines


async def vendor_stats(request: Request, who: Principal, args: Any) -> Result:
    found = await vendors.list_vendors(request.app.state.pool, who, None)
    lines = [
        f"{v.name} | {v.scorecard.rtrs} RTRs, {v.scorecard.active_rtrs} active"
        f" | {v.scorecard.replies} replies of {v.scorecard.submissions} submissions"
        f" | last RTR {_day(v.scorecard.last_rtr_at)}"
        for v in found.items[:SHOWN]
    ]
    return f"Read your vendor scorecards: {len(lines)} vendors", lines


# name -> (argument model, what the model is told it does, the function). Order is shown to it.
READ_TOOLS: dict[str, tuple[type[_Args], str, Run]] = {
    "search_jobs": (
        SearchJobsArgs,
        "find jobs: q, tax_terms (c2c, w2, 1099), employment_type, "
        "min_rate (USD per hour), posted_within_days",
        search_jobs,
    ),
    "list_applications": (
        ListApplicationsArgs,
        "my applications: optional stage",
        list_applications,
    ),
    "list_rtrs": (
        ListRtrsArgs,
        "my RTR log: optional status (active, expired, withdrawn), vendor",
        list_rtrs,
    ),
    "vendor_stats": (
        VendorStatsArgs,
        "my vendors with RTR and reply counts, no arguments",
        vendor_stats,
    ),
}
DRAFT_TOOLS: dict[str, tuple[type[_Args], str]] = {
    "draft_reply": (DraftReplyArgs, "write a reply for me to read: subject, body"),
}
NAMES = [*READ_TOOLS, *DRAFT_TOOLS]
