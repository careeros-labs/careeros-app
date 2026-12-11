from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import (
    Principal,
    signed_in,
    signed_in_write,
    signed_in_write_or_token,
)
from careeros_api.jobs import by_link, service
from careeros_api.jobs.capture import Captured
from careeros_api.jobs.repo import JobFilters, JobSort
from careeros_api.jobs.schemas import (
    COUNT_CAP,
    PLACE_PART,
    CompanyKind,
    EmploymentType,
    JobCaptureIn,
    JobCard,
    JobChipCountsOut,
    JobDetail,
    JobEducation,
    JobSearchOut,
    JobsVisitOut,
    Level,
    PassedJobsOut,
    PassIn,
    PostedWithin,
    Since,
    TaxTerm,
    Workplace,
)
from careeros_api.mail.pages import host_turn
from careeros_api.platform import limits
from careeros_api.platform.errors import RATE_LIMITED, ErrorOut

router = APIRouter(
    prefix="/api/v1/jobs",
    tags=["jobs"],
    responses={401: {"model": ErrorOut}, 404: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)

SignedIn = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
# The browser extension sends the job page you are on with its token (scope jobs:save).
Saver = Annotated[Principal, Depends(signed_in_write_or_token("jobs:save"))]


def _pool(request: Request) -> AsyncConnectionPool:
    pool: AsyncConnectionPool = request.app.state.pool
    return pool


def search_filters(
    q: Annotated[
        str | None,
        Query(
            max_length=200,
            description='Words, or a search language: "exact phrase", a OR b (capital OR),'
            " -word to leave out, company:, title:, skill: (a whole word); a field takes a quoted"
            ' value too (company:"Example Bank"). Plain words are one text, as before. Text it'
            " cannot read (an unclosed quote, company: alone) is searched as plain text.",
        ),
    ] = None,
    location: Annotated[str | None, Query(max_length=100)] = None,
    workplace: Annotated[list[Workplace] | None, Query(max_length=3)] = None,
    employment_type: Annotated[list[EmploymentType] | None, Query(max_length=6)] = None,
    tax_terms: Annotated[list[TaxTerm] | None, Query(max_length=6)] = None,
    level: Annotated[list[Level] | None, Query(max_length=12)] = None,
    posted_within: Annotated[PostedWithin | None, Query(description="days")] = None,
    watched: Annotated[
        bool, Query(description="Only jobs that match a company or skill you watch")
    ] = False,
    include_passed: Annotated[
        bool, Query(description="Also jobs you passed (said are not for you)")
    ] = False,
    sponsors_visa: Annotated[bool, Query(description="The job says it sponsors visas")] = False,
    no_citizenship_required: Annotated[
        bool,
        Query(
            description="Leave out jobs that say US citizens only (citizen-or-green-card and"
            " US-person jobs stay)"
        ),
    ] = False,
    hide_staffing: Annotated[
        bool, Query(description="Hide jobs posted by staffing agencies and vendors")
    ] = False,
    hide_ghost: Annotated[
        bool, Query(description="Hide likely ghost jobs (talent pools, general applications)")
    ] = False,
    hide_applied: Annotated[bool, Query(description="Hide jobs you already applied to")] = False,
    new_grad: Annotated[
        bool, Query(description="The posting says it is for new or recent graduates")
    ] = False,
    opt_cpt_ok: Annotated[
        bool, Query(description="The posting names OPT or CPT as welcome (never a no)")
    ] = False,
    nonprofit: Annotated[
        bool, Query(description="The posting says the employer is a non-profit or cap-exempt")
    ] = False,
    max_years: Annotated[
        int | None,
        Query(
            ge=0,
            le=40,
            description="Only jobs that ask for at most this many years of experience. A job that"
            " does not say stays unless hide_unknown.",
        ),
    ] = None,
    max_education: Annotated[
        JobEducation | None,
        Query(
            description="Only jobs whose lowest asked degree is this or lower. A job that does"
            " not say stays unless hide_unknown."
        ),
    ] = None,
    no_clearance: Annotated[
        bool,
        Query(description="Leave out jobs that require a security clearance (preferred stays)"),
    ] = False,
    company_kind: Annotated[
        list[CompanyKind] | None,
        Query(
            max_length=6,
            description="Who posted the job. unknown is a kind too; it stays unless hide_unknown.",
        ),
    ] = None,
    city: Annotated[str | None, Query(max_length=60, pattern=PLACE_PART)] = None,
    state: Annotated[
        str | None,
        Query(max_length=60, pattern=PLACE_PART, description="A US state: TX or Texas"),
    ] = None,
    country: Annotated[str | None, Query(max_length=60, pattern=PLACE_PART)] = None,
    hide_unknown: Annotated[
        bool,
        Query(
            description="Also hide jobs that do not say (years, degree, who posted, place) for the"
            " filters you chose; without it they stay."
        ),
    ] = False,
    hide_not_open: Annotated[
        bool,
        Query(
            description="Hide jobs whose posting clearly refuses your work status (open_to_you"
            " not_open); needs a saved work status. It only filters within the newest"
            f" {COUNT_CAP:,} matches, so older jobs can still show, and"
            " JobSearchOut.hidden_not_open is a lower bound."
        ),
    ] = False,
    min_rate: Annotated[
        Decimal | None,
        Query(
            gt=0,
            lt=10_000_000,
            description="Minimum pay. Hides only jobs whose stated USD pay (its top figure) is"
            " below it, compared per hour or per year (2,080 hours a year). A job with no stated"
            " pay, another currency or a per-day/week/month figure stays; hidden_below_floor"
            " counts the ones hidden. The tax term is not compared: pass the floor you chose.",
        ),
    ] = None,
    min_rate_unit: Annotated[
        Literal["hour", "year"], Query(description="Whether min_rate is per hour or per year")
    ] = "hour",
) -> JobFilters:
    """The search's filters, shared by the list and its chip counts."""
    return JobFilters(
        q=q.strip() or None if q else None,
        location=location.strip() or None if location else None,
        workplace=tuple(workplace or ()),
        employment_type=tuple(employment_type or ()),
        tax_terms=tuple(tax_terms or ()),
        level=tuple(level or ()),
        posted_within_days=int(posted_within) if posted_within else None,
        only_watched=watched,
        include_passed=include_passed,
        sponsors_visa=sponsors_visa,
        no_citizenship_required=no_citizenship_required,
        hide_staffing=hide_staffing,
        hide_ghost=hide_ghost,
        hide_applied=hide_applied,
        new_grad=new_grad,
        opt_cpt_ok=opt_cpt_ok,
        nonprofit=nonprofit,
        hide_not_open=hide_not_open,
        max_years=max_years,
        max_education=max_education,
        no_clearance=no_clearance,
        company_kind=tuple(company_kind or ()),
        city=city.strip() or None if city else None,
        state=state.strip() or None if state else None,
        country=country.strip() or None if country else None,
        hide_unknown=hide_unknown,
        min_rate=min_rate,
        min_rate_unit=min_rate_unit,
    )


SearchFilters = Annotated[JobFilters, Depends(search_filters)]


@router.get(
    "/search",
    operation_id="searchJobs",
    responses={
        409: {"model": ErrorOut, "description": "sort=match without a resume: resume_required"},
        503: {"model": ErrorOut, "description": "sort=match without the model: not_configured"},
    },
)
async def search_jobs(
    request: Request,
    who: SignedIn,
    filters: SearchFilters,
    since: Annotated[
        Since | None,
        Query(
            description="last_visit: only jobs first seen after you last looked at the jobs list"
            " before this visit (the `since` of visitJobs); none on a first visit."
        ),
    ] = None,
    sort: Annotated[
        JobSort,
        Query(
            description="newest (the default): newest first. quality: best job quality first"
            " (JobCard.quality.score), then newest, among the newest"
            f" {COUNT_CAP:,} jobs that match. match: closest in meaning to your newest resume first"
            " (compared by a model on CareerOS's own server; no resume text leaves it), then"
            f" newest, among the same newest {COUNT_CAP:,}; jobs not compared yet come last,"
            " newest first."
            " match answers 409 resume_required without a resume with text, and 503"
            " not_configured when the server has no model files."
            " A page link from one sort does not work in another."
        ),
    ] = "newest",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> JobSearchOut:
    return await service.search(
        _pool(request),
        request.app.state.kek,
        who,
        filters,
        cursor,
        limit,
        since == "last_visit",
        sort,
        request.app.state.embedder.get,
    )


@router.get("/search/chips", operation_id="countJobChips")
async def count_job_chips(
    request: Request,
    who: SignedIn,
    filters: SearchFilters,
    since: Annotated[Since | None, Query(description="As in searchJobs")] = None,
) -> JobChipCountsOut:
    """CO-SRCH-02: for the same search as searchJobs, how many jobs each on/off chip would leave
    when turned on too. Each count stops at the same cap as approx_total; at_least says so. Ask
    after the list: counts never hold up results."""
    return await service.chip_counts(
        _pool(request), request.app.state.kek, who, filters, since == "last_visit"
    )


@router.post("/visit", operation_id="visitJobs")
async def visit_jobs(request: Request, who: Writer) -> JobsVisitOut:
    """Call when the person opens the jobs list. Opening it again within 30 minutes is the same
    visit, so `since` stays the same and the "New" marks stay. A job is new when its
    first_seen_at is later than `since`; searchJobs with since=last_visit lists only those."""
    return await service.visit(_pool(request), who)


@router.post(
    "/capture",
    operation_id="captureJob",
    status_code=201,
    responses={
        200: {"model": JobCard, "description": "Already known: a public job or your capture"},
        403: {"model": ErrorOut},
        429: RATE_LIMITED,
    },
)
async def capture_job(
    body: JobCaptureIn, request: Request, response: Response, who: Saver
) -> JobCard:
    """Add a job you found on any page as a private job only your workspace sees.
    Send the page's url plus the posting fields the extension read (at least a title), or job
    text you pasted. A url with nothing else is read once, on this click: a job on a known ATS
    board comes from that board's list, any other page from its JobPosting data or its text. A
    page that is not a job, is blocked, behind a sign-in or gone answers 422 page_not_readable
    (paste the text instead). Nothing is read when the job is already known. Tracking parameters
    (utm_*, gclid, fbclid) and the #part are dropped from the url. 201 for a new private job; 200
    when a public job has that page or apply link, or your workspace captured it before (the
    earlier capture is kept as it was). 422 url_not_allowed for links that are not plain public
    http(s). Also takes `Authorization: Bearer` with scope jobs:save (the browser extension), then
    no cookie and no X-CSRF-Token. Then call createApplication with the returned id to save it. At
    most 30 captures an hour per person (429 rate_limited with Retry-After)."""
    limit = request.app.state.settings.limit_job_capture_per_user
    await limits.enforce(request, "job_capture:user", str(who.user_id), limit, limits.HOUR)
    state = request.app.state

    async def read(key: str, link: str) -> Captured:
        return await by_link.read_link(
            state.page_http, state.page_resolver, host_turn(state.pool), key, link
        )

    card, created = await service.capture_job(_pool(request), state.kek, who, body, read)
    response.status_code = 201 if created else 200
    return card


@router.get("/passed", operation_id="listPassedJobs")
async def list_passed_jobs(
    request: Request,
    who: SignedIn,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> PassedJobsOut:
    """Jobs you said are not for you, open or closed, the latest first. Undo with unpassJob."""
    return await service.passed(_pool(request), request.app.state.kek, who, cursor, limit)


@router.post("/{job_id}/pass", operation_id="passJob", status_code=204)
async def pass_job(job_id: UUID, body: PassIn, request: Request, who: Writer) -> None:
    """Say a job is not for you, with an optional reason and a short note. Search and Today then
    hide it from you (only you); the job itself stays. Passing again replaces the reason."""
    await service.pass_job(_pool(request), who, job_id, body)


@router.delete("/{job_id}/pass", operation_id="unpassJob", status_code=204)
async def unpass_job(job_id: UUID, request: Request, who: Writer) -> None:
    """Undo a pass. 204 also when the job was not passed; 404 when you cannot see the job."""
    await service.undo_pass(_pool(request), who, job_id)


@router.get("/{job_id}", operation_id="getJob")
async def get_job(request: Request, who: SignedIn, job_id: UUID) -> JobDetail:
    return await service.get(_pool(request), request.app.state.kek, who, job_id)
