"""Job search and job detail for a signed-in user."""

from collections.abc import Awaitable, Callable, Collection
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Literal, get_args
from uuid import UUID

import anyio
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api import activity, sponsors
from careeros_api.applications import MyApplication, my_applications
from careeros_api.apply_source import service as apply_source
from careeros_api.identity import Principal, jobs_visit_since, visit_jobs
from careeros_api.jobs import capture, excludes, repo, requisitions
from careeros_api.jobs.open_to_you import open_to_you
from careeros_api.jobs.quality_score import opened_at, quality_score
from careeros_api.jobs.repo import JobFilters
from careeros_api.jobs.schemas import (
    COUNT_CAP,
    SAME_OPENING_CAP,
    ActivityOut,
    Chip,
    ChipCountOut,
    Citizenship,
    CitizenshipFact,
    Clearance,
    ClearanceFact,
    CompanyKind,
    CompanyOut,
    EmploymentFact,
    EmploymentType,
    ExportControlFact,
    FitOut,
    FitPartOut,
    FitReason,
    FromMailOut,
    JobCaptureIn,
    JobCard,
    JobChipCountsOut,
    JobDetail,
    JobSearchOut,
    JobSkillsOut,
    JobsVisitOut,
    Level,
    LevelFact,
    Money,
    OpeningCopyOut,
    PassedJobsOut,
    PassedOut,
    PassIn,
    PayOut,
    PayPeriod,
    PostingAiUseFact,
    PostingNoticesOut,
    PostingVacancyFact,
    QualityCode,
    QualityFlagOut,
    RequisitionOut,
    SourceOut,
    SponsorHistoryOut,
    Sponsorship,
    SponsorshipFact,
    TaxTerm,
    TaxTermsFact,
    TextFact,
    WorkAuthorizationOut,
    Workplace,
)
from careeros_api.matching import score
from careeros_api.matching.coverage import job_skills
from careeros_api.platform import embed
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    MatchNotConfiguredError,
    NotFoundError,
    NothingToCaptureError,
    ResumeRequiredError,
)
from careeros_api.platform.pagination import (
    read_cursor,
    read_ranked_cursor,
    shown_before,
    write_cursor,
)
from careeros_api.profile import default_preferences, newest_resume_text
from careeros_api.watches.service import search_terms


async def search(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    filters: JobFilters,
    cursor: str | None,
    limit: int,
    since_last_visit: bool = False,
    sort: repo.JobSort = "newest",
    model: Callable[[], Awaitable[embed.Embed | None]] | None = None,
) -> JobSearchOut:
    """Every page is logged as shown (impressions with their positions in the whole list); a
    page link from before the cursor kept the count has no position and is not logged. `model`
    gives the embedding model for the match sort (None: not on this server)."""
    after: tuple[Any, ...] | None = None
    if cursor and sort == "newest":
        after = read_cursor(cursor)
    elif cursor:
        after = read_ranked_cursor(cursor, "match" if sort == "match" else None)
    near = await _resume_vector(pool, kek, who, model) if sort == "match" else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        ready = await _prepared_filters(conn, kek, who, filters, since_last_visit)
        if ready is None:  # a first visit: nothing is new yet
            return JobSearchOut(items=[], next_cursor=None, approx_total=0)
        filters, prefs, hidden_open = ready
        rows, total = await repo.search_jobs(conn, filters, after, limit + 1, sort, near)
        hidden_applied = 0
        if filters.hide_applied and after is None:
            # The same search without the filter, counted only: the difference is what it hid.
            _, everything = await repo.search_jobs(
                conn, replace(filters, hide_applied=False), None, 0, sort, near
            )
            hidden_applied = max(0, everything - total)
        below_floor = await repo.count_below_floor(conn, filters) if after is None else 0
        page = rows[:limit]
        before = 0 if cursor is None else shown_before(cursor)
        if before is not None and before > total and total < COUNT_CAP:
            before = None  # more rows before this page than the search has: made up
        if before is not None and page:
            await activity.jobs_shown(conn, "search", [row["id"] for row in page], before)
        mine = await my_applications(conn, who.workspace_id, [row["id"] for row in page])
    more = len(rows) > limit
    return JobSearchOut(
        items=[job_card(row, mine.get(row["id"]), prefs) for row in page],
        next_cursor=_next_cursor(page, before, sort) if more else None,
        approx_total=total,
        hidden_applied=hidden_applied,
        hidden_not_open=hidden_open,
        hidden_below_floor=below_floor,
    )


async def _resume_vector(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    model: Callable[[], Awaitable[embed.Embed | None]] | None,
) -> str:
    """The person's own newest resume as a vector, made again for every page (tens of
    milliseconds), so nothing made from the resume is stored."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        text = await newest_resume_text(conn, kek, who.workspace_id, who.user_id)
    if not text:
        raise ResumeRequiredError
    run = await model() if model is not None else None
    if run is None:
        raise MatchNotConfiguredError
    # Outside the transaction: the model holds no connection while it runs.
    vectors = await anyio.to_thread.run_sync(run, [text])
    return embed.as_sql(vectors[0])


async def _prepared_filters(
    conn: AsyncConnection, kek: Kek, who: Principal, filters: JobFilters, since_last_visit: bool
) -> tuple[JobFilters, dict[str, Any] | None, int] | None:
    """The person's hide list, watches, last visit and work status added to the filters, with
    their preferences and how many jobs not open to them are hidden; None on a first visit with
    since_last_visit (nothing is new yet)."""
    companies, words = await excludes.lists(conn, who)
    watches = await search_terms(conn, who.workspace_id)
    filters = replace(filters, watches=watches, exclude_companies=companies, exclude_words=words)
    if since_last_visit:
        seen = await jobs_visit_since(conn, who.user_id)
        if seen is None:
            return None
        filters = replace(filters, seen_after=seen)
    prefs = await default_preferences(conn, kek, who.workspace_id)
    status = (prefs or {}).get("work_status")
    hidden_open = 0
    if filters.hide_not_open and status:
        # Eligibility runs only on the newest COUNT_CAP matches' facts, never on all jobs.
        found = await repo.eligibility_facts(conn, filters)
        closed = tuple(i for i, facts in found if _not_open(status, facts))
        filters, hidden_open = replace(filters, exclude_ids=closed), len(closed)
    return filters, prefs, hidden_open


CHIP_NOTE = f"Each count stops at {COUNT_CAP:,}: then it means {COUNT_CAP:,} or more."


async def chip_counts(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, filters: JobFilters, since_last_visit: bool
) -> JobChipCountsOut:
    """CO-SRCH-02: for each on/off chip, the jobs this search would list with it on too (the same
    count as approx_total). Read only; the screen asks after the list, so counts never slow it."""
    chips: list[ChipCountOut] = []
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        ready = await _prepared_filters(conn, kek, who, filters, since_last_visit)
        for chip in get_args(Chip):
            count = 0
            if ready is not None:
                on: dict[str, Any] = {chip: True}
                _, count = await repo.search_jobs(conn, replace(ready[0], **on), None, 0)
            chips.append(ChipCountOut(chip=chip, count=count, at_least=count >= COUNT_CAP))
    return JobChipCountsOut(chips=chips, note=CHIP_NOTE)


def _not_open(status: str, facts: dict[str, Any]) -> bool:
    got = open_to_you(status, facts)
    return got is not None and got.state == "not_open"


async def visit(pool: AsyncConnectionPool, who: Principal) -> JobsVisitOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        since = await visit_jobs(conn, who.user_id)
        count = 0
        if since is not None:
            companies, words = await excludes.lists(conn, who)
            new = JobFilters(seen_after=since, exclude_companies=companies, exclude_words=words)
            _, count = await repo.search_jobs(conn, new, None, 0)
    return JobsVisitOut(since=since, count=count)


async def get(pool: AsyncConnectionPool, kek: Kek, who: Principal, job_id: UUID) -> JobDetail:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get_job(conn, job_id, await search_terms(conn, who.workspace_id))
        if row:
            await activity.job_opened(conn, job_id)
        mine = await my_applications(conn, who.workspace_id, [job_id]) if row else {}
        at_source = await apply_source.find(conn, row) if row else None
        prefs = await default_preferences(conn, kek, who.workspace_id)
        copies = await repo.same_opening(conn, who.workspace_id, job_id, SAME_OPENING_CAP)
        sponsor = await sponsors.history(conn, row["company_name"]) if row else None
    if row is None:
        raise NotFoundError
    card = job_card(row, mine.get(job_id), prefs)
    return JobDetail(
        **card.model_dump(),
        description=row["raw_text"],
        source=SourceOut(name=row["source"], url=row["url"]),
        activity=ActivityOut(days_open=max(0, (datetime.now(UTC) - opened_at(card)).days)),
        work_authorization=_work_authorization(row["facts"]),
        posting_notices=_posting_notices(row["facts"]),
        apply_at_source=at_source,
        skills=JobSkillsOut(
            **job_skills(
                f"{row['title']}\n{row['raw_text'] or ''}",
                (prefs or {}).get("skills") or [],
                row["company_name"],
            )
        ),
        same_opening=[_opening_copy(c) for c in copies],
        sponsor_history=SponsorHistoryOut.model_validate(sponsor) if sponsor else None,
    )


def _opening_copy(row: dict[str, Any]) -> OpeningCopyOut:
    facts: dict[str, Any] = row["facts"]
    return OpeningCopyOut(
        job_id=row["id"],
        match=row["match"],
        source_kind=row["source_kind"],
        poster=row["poster"],
        pay=pay_out(facts.get("pay")),
        tax_terms=_list_fact(facts.get("tax_terms"), get_args(TaxTerm)).get("value", []),
        first_seen_at=row["first_seen_at"],
    )


async def pass_job(pool: AsyncConnectionPool, who: Principal, job_id: UUID, body: PassIn) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.pass_job(
            conn, (who.workspace_id, who.user_id), job_id, body.reason, body.note
        )
        if found:  # the reason only; the note stays in the person's own pass
            await activity.record(conn, "job.pass", job_id=job_id, data={"reason": body.reason})
    if not found:
        raise NotFoundError


async def undo_pass(pool: AsyncConnectionPool, who: Principal, job_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.undo_pass(conn, (who.workspace_id, who.user_id), job_id)
    if not found:
        raise NotFoundError


async def passed(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, cursor: str | None, limit: int
) -> PassedJobsOut:
    after = read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.passed_jobs(conn, after, limit + 1)
        page = rows[:limit]
        mine = await my_applications(conn, who.workspace_id, [row["id"] for row in page])
        prefs = await default_preferences(conn, kek, who.workspace_id)
    last = page[-1] if page else None
    return PassedJobsOut(
        items=[job_card(row, mine.get(row["id"]), prefs) for row in page],
        next_cursor=write_cursor(last["passed_at"], last["id"])
        if last and len(rows) > limit
        else None,
    )


async def capture_job(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    body: JobCaptureIn,
    read_link: Callable[[str, str], Awaitable[capture.Captured]],
) -> tuple[JobCard, bool]:
    """The job for a page the person found: a public job with that link, this workspace's earlier
    capture, or a new private job. Returns the card and whether it is new. A link alone is read
    once (read_link(key, link)), outside any transaction, only when the job is not known yet."""
    link = capture.canonical_url(body.url)
    key = capture.source_job_id(who.workspace_id, link)
    found = capture.read(key, link, body.posting, body.text, datetime.now(UTC))
    if found is None and (body.posting is not None or body.text is not None):
        raise NothingToCaptureError
    links = [link, body.url.strip()]
    if found is None:
        async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
            known = await repo.public_job_with_link(conn, links) or await repo.captured_job(
                conn, who.workspace_id, key
            )
        if known is None:
            found = await read_link(key, link)
            links += [found.job.url, found.job.apply_url or link]
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        job_id = await repo.public_job_with_link(conn, links)
        job_id = job_id or await repo.captured_job(conn, who.workspace_id, key)
        created = job_id is None
        if job_id is None:
            if found is None:
                raise NotFoundError  # known a moment ago, gone now
            job_id = await repo.add_private_job(
                conn, who.workspace_id, who.user_id, found.job, found.facts, found.raw
            )
        row = await repo.get_job(conn, job_id)
        mine = await my_applications(conn, who.workspace_id, [job_id])
        prefs = await default_preferences(conn, kek, who.workspace_id)
    if row is None:
        raise NotFoundError
    return job_card(row, mine.get(job_id), prefs), created


def _work_authorization(facts: dict[str, Any]) -> WorkAuthorizationOut:
    return WorkAuthorizationOut(
        citizenship=CitizenshipFact(**_one_of(facts.get("citizenship"), Citizenship)),
        sponsorship=SponsorshipFact(**_one_of(facts.get("sponsorship"), Sponsorship)),
        clearance=ClearanceFact(**_one_of(facts.get("clearance"), Clearance)),
        export_control=ExportControlFact(
            **_one_of(facts.get("export_control"), Literal["mentioned"])
        ),
    )


def _posting_notices(facts: dict[str, Any]) -> PostingNoticesOut:
    return PostingNoticesOut(
        vacancy_status=PostingVacancyFact(
            **_one_of(facts.get("vacancy_status"), Literal["current", "pipeline_only"])
        ),
        expected_hire_by=TextFact(**_fact(facts.get("expected_hire_by"))),
        ai_used_disclosed=PostingAiUseFact(
            **_one_of(facts.get("ai_used_disclosed"), Literal["disclosed"])
        ),
        jurisdiction=TextFact(**_fact(facts.get("jurisdiction"))),
    )


# Boards whose terms ask us to name them as the source, not only link to them.
NAMED_SOURCES = {"remoteok": "Remote OK", "dice": "Dice"}


def _closeness(match_score: int | None) -> float | None:
    """The match sort's similarity, kept in millionths for its page keys; None when the row was
    not compared (another sort, or a job without a vector yet)."""
    if match_score is None or match_score == repo.NO_VECTOR:
        return None
    return round(match_score / 1_000_000, 3)


def job_card(
    row: dict[str, Any], mine: MyApplication | None, prefs: dict[str, Any] | None
) -> JobCard:
    facts: dict[str, Any] = row["facts"]
    poster = _fact(facts.get("poster_kind"))
    company = (
        CompanyOut(
            id=row["company_id"],
            name=row["company_name"],
            kind=_allowed(poster.get("value"), CompanyKind) or "unknown",
            kind_quote=poster.get("quote"),
        )
        if row["company_id"]
        else None
    )
    places = _value(facts.get("location"))
    client = _fact(facts.get("end_client")) or _client_in(row.get("raw_text"))
    if client and requisitions.norm_company(client["value"]) == requisitions.norm_company(
        row["company_name"]
    ):
        client = {}  # the poster's own name is not its client
    from_vendor = bool(row.get("from_mail") and row["from_mail"].get("vendors"))
    card = JobCard(
        id=row["id"],
        title=row["title"],
        company=company,
        company_as_given=TextFact(**_fact(facts.get("company_as_given"))),
        locations=places if isinstance(places, list) else [],
        workplace=_allowed(_value(facts.get("workplace")), Workplace),
        workplace_quote=_fact(facts.get("workplace")).get("quote"),
        employment_type=EmploymentFact(
            **_list_fact(facts.get("employment_type"), get_args(EmploymentType))
        ),
        tax_terms=tax_terms_fact(facts.get("tax_terms")),
        level=LevelFact(**_one_of(facts.get("level"), Level)),
        pay=pay_out(facts.get("pay")),
        end_client=TextFact(**client),
        end_client_unknown=(poster.get("value") in _MIDDLE or from_vendor) and not client,
        posted_at=row["posted_at"],
        first_seen_at=row["first_seen_at"],
        last_checked_at=row.get("last_seen_at"),
        unchecked_since=row.get("unchecked_since"),
        fit=None,
        closed=row["status"] != "active",
        my_application=mine,
        apply_url=row["apply_url"],
        quality_flags=stored_quality_flags(facts.get("quality_flags")),
        watching=row.get("watching") or [],
        resume_closeness=_closeness(row.get("match_score")),
        requisition=RequisitionOut(
            id=row["requisition_id"],
            copies=row["copies"],
            first_seen_at=row["requisition_first_seen_at"],
            repost_count=row["repost_count"],
        )
        if row["requisition_id"]
        else None,
        passed=PassedOut(reason=row["passed_reason"], note=row["passed_note"], at=row["passed_at"])
        if row.get("passed_at")  # rows built elsewhere carry no pass
        else None,
        from_mail=FromMailOut.model_validate(row["from_mail"]) if row.get("from_mail") else None,
        via=NAMED_SOURCES.get(row.get("source") or ""),
    )
    # Rows built without the card columns count the words here, the same way (test_quality_sort).
    words = row.get("description_words")
    if words is None:
        words = len((row.get("raw_text") or "").split())
    card.quality = quality_score(card, words, datetime.now(UTC))
    if prefs is None:
        return card
    card.open_to_you = open_to_you(prefs.get("work_status"), facts)
    # Fit reads the same facts the card and the job detail show, so a reason never cites something
    # the user can't see.
    shown = card.model_dump(mode="json")
    shown["work_authorization"] = _work_authorization(facts).model_dump(mode="json")
    # Fit also reads no_w2, which the API does not send: a new value in a response enum would
    # break clients that switch on it.
    shown["tax_terms"] = _list_fact(facts.get("tax_terms"), (*get_args(TaxTerm), "no_w2"))
    result = score(prefs, card.title, row.get("raw_text") or "", shown)
    card.fit = FitOut(
        score=result.score,
        label=result.label,
        reasons=[FitReason(fact=p.name, status=p.status, text=p.reason) for p in result.parts],
        parts=[
            FitPartOut(name=p.name, points=p.points, max=p.max, status=p.status)
            for p in result.parts
        ]
        + ([FitPartOut(name="cap", points=result.cap, max=0, status="miss")] if result.cap else []),
    )
    return card


def _value(stored: Any) -> Any:
    """Stored facts say {"value": "unknown"} when there is no proof; the API says null."""
    if not isinstance(stored, dict):
        return None
    value = stored.get("value")
    return None if value == "unknown" else value


# Companies that place people at a client: their posting should name that client.
_MIDDLE = {"staffing_agency", "prime_vendor", "implementation_partner", "consulting"}


def _client_in(text: str | None) -> dict[str, Any]:
    """The end client the posting names, read by code from its first 20,000 characters."""
    said = requisitions.end_client_said((text or "")[:20_000])
    if said is None:
        return {}
    return {"value": said[0], "quote": said[1], "source": "rules", "confidence": 0.9}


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


def _list_fact(stored: Any, allowed: Collection[str]) -> dict[str, Any]:
    fact = _fact(stored)
    if not fact:
        return {}
    values = fact["value"] if isinstance(fact["value"], list) else [fact["value"]]
    known = [v for v in values if v in allowed]
    return {**fact, "value": known} if known else {}


def _one_of(stored: Any, allowed: Any) -> dict[str, Any]:
    """A stored value this API version does not know reads as null, never as an error."""
    fact = _fact(stored)
    return fact if fact.get("value") in get_args(allowed) else {}


def _allowed(value: Any, choices: Any) -> Any:
    return value if value in get_args(choices) else None


def stored_quality_flags(stored: Any) -> list[QualityFlagOut]:
    """Flags whose code and level this API version knows; others are left out, never an error."""
    if not isinstance(stored, list):
        return []
    return [
        QualityFlagOut.model_validate(f)
        for f in stored
        if isinstance(f, dict)
        and f.get("code") in get_args(QualityCode)
        and f.get("level") in ("high", "check")
    ]


def tax_terms_fact(stored: Any) -> TaxTermsFact:
    return TaxTermsFact(**_list_fact(stored, get_args(TaxTerm)))


def pay_out(stored: Any) -> PayOut | None:
    """The stored pay fact as on the job card (and a vendor mail's "understood")."""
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


def _next_cursor(page: list[dict[str, Any]], before: int | None, sort: repo.JobSort) -> str | None:
    if not page:
        return None
    last = page[-1]
    when = last["posted_at"] or last["first_seen_at"]
    shown = None if before is None else before + len(page)
    if sort == "match":
        return write_cursor(when, last["id"], last["match_score"], shown, "match")
    return write_cursor(when, last["id"], last.get("quality_score"), shown)
