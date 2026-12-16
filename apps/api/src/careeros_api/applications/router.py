from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Header, Query, Request, Response, UploadFile

from careeros_api.applications import importer, service
from careeros_api.applications.schemas import (
    ApplicationCreateIn,
    ApplicationImportIn,
    ApplicationImportOut,
    ApplicationImportPreviewOut,
    ApplicationListOut,
    ApplicationOut,
    ApplicationStage,
    ApplicationSubmittedIn,
    ApplicationSubmittedOut,
    ApplicationUpdateIn,
    ApplicationViewIn,
    ApplicationViewOut,
    BulkUpdateIn,
    BulkUpdateOut,
    EventIn,
    ImportField,
    ListFilters,
    ListSort,
    Tag,
    TimelineEventOut,
    TimelineOut,
)
from careeros_api.identity import Principal, signed_in, signed_in_write, signed_in_write_or_token
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT
from careeros_api.platform.versions import required_version
from careeros_api.tailor import screening
from careeros_api.tailor.local_ai import LocalModel
from careeros_api.tailor.screening import ScreeningAnswersIn, ScreeningAnswersOut

router = APIRouter(
    prefix="/api/v1/applications",
    tags=["applications"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
# The browser extension saves the job page you are on with its token (scope jobs:save).
Saver = Annotated[Principal, Depends(signed_in_write_or_token("jobs:save"))]


@router.post("", operation_id="createApplication", status_code=201)
async def create_application(
    body: ApplicationCreateIn, request: Request, response: Response, who: Saver
) -> ApplicationOut:
    """201 for a new application; 200 when this job was already saved (one per job).
    Also takes `Authorization: Bearer` with scope jobs:save (the browser extension), then no
    cookie and no X-CSRF-Token; 403 insufficient_scope when the token lacks it."""
    application, created = await service.save_job(request.app.state.pool, who, body.job_id)
    response.status_code = 201 if created else 200
    return _with_etag(response, application)


@router.post("/submitted", operation_id="markApplicationSubmitted")
async def mark_submitted(
    body: ApplicationSubmittedIn, request: Request, who: Saver
) -> ApplicationSubmittedOut:
    """The person's "Yes, I submitted it" after Apply (in Jobs or the browser extension): creates
    the application as applied, or moves a saved one to applied, with today's date; a later stage
    stays. Marks the resume version they sent as sent (frozen). Nothing calls this without that
    click. 404 for a job they cannot see or a named version that is not theirs for this job.
    Also takes `Authorization: Bearer` with scope jobs:save (the browser extension)."""
    return await service.submitted(
        request.app.state.pool, who, body.job_id, body.resume_document_id
    )


@router.delete("/{application_id}", operation_id="deleteApplication", status_code=204)
async def delete_application(application_id: UUID, request: Request, who: Writer) -> Response:
    """Unsave a job: removes an application that is only saved and has nothing else yet (no step,
    note, interview, offer, contract, receipt or mail). 409 application_has_history otherwise, 404
    for anyone else's."""
    await service.unsave(request.app.state.pool, who, application_id)
    return Response(status_code=204)


@router.get("", operation_id="listApplications")
async def list_applications(
    request: Request,
    who: Reader,
    stage: Annotated[list[ApplicationStage] | None, Query(max_length=12)] = None,
    tag: Annotated[Tag | None, Query()] = None,
    archived: Annotated[bool, Query(description="true lists only archived ones")] = False,
    sort: ListSort = "changed_desc",
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> ApplicationListOut:
    """Newest stage change first (sort=changed_asc: oldest first). Archived ones are left out
    unless archived=true, which lists only them. A cursor belongs to the sort it came from."""
    filters = ListFilters(stages=tuple(stage or ()), tag=tag, archived=archived, sort=sort)
    return await service.list_applications(request.app.state.pool, who, filters, cursor, limit)


@router.post("/bulk", operation_id="bulkUpdateApplications")
async def bulk_update_applications(
    body: BulkUpdateIn, request: Request, who: Writer
) -> BulkUpdateOut:
    """One action on up to 100 applications, each with the version you loaded. Always 200: every
    row has its own outcome, so a conflict on one row never stops the others. Undo = send the
    opposite action with the versions this answer gave."""
    return BulkUpdateOut(results=await service.bulk_update(request.app.state.pool, who, body))


@router.get("/views", operation_id="listApplicationViews")
async def list_application_views(request: Request, who: Reader) -> list[ApplicationViewOut]:
    return await service.list_views(request.app.state.pool, who)


@router.post("/views", operation_id="saveApplicationView", status_code=201)
async def save_application_view(
    body: ApplicationViewIn, request: Request, response: Response, who: Writer
) -> ApplicationViewOut:
    """201 for a new name; 200 when you already have a view with this name (it is replaced).
    409 view_cap_reached past 30 views."""
    view, created = await service.save_view(request.app.state.pool, who, body)
    response.status_code = 201 if created else 200
    return view


@router.delete("/views/{view_id}", operation_id="deleteApplicationView", status_code=204)
async def delete_application_view(view_id: UUID, request: Request, who: Writer) -> Response:
    await service.delete_view(request.app.state.pool, who, view_id)
    return Response(status_code=204)


@router.get(
    "/export.csv",
    operation_id="exportApplications",
    response_class=Response,
    responses={
        200: {
            "description": "Every application as CSV (UTF-8 with BOM, CRLF), newest change first",
            "content": {"text/csv": {"schema": {"type": "string"}}},
        }
    },
)
async def export_applications(request: Request, who: Reader) -> Response:
    """Every application of the workspace as a CSV file Excel opens. Times are UTC. A cell that
    starts with = + - @, a tab or a line break gets a leading ' so Excel never runs it."""
    text = await service.export_csv(request.app.state.pool, who)
    name = f"careeros-applications-{datetime.now(UTC).date().isoformat()}.csv"
    return Response(
        text.encode(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


HeaderChoice = Annotated[str | None, Form(max_length=300)]
_IMPORT_ERRORS: dict[int | str, dict[str, Any]] = {
    413: {"model": ErrorOut},
    415: {"model": ErrorOut},
}


@router.post("/import/preview", operation_id="previewApplicationImport", responses=_IMPORT_ERRORS)
async def preview_import(
    file: UploadFile,
    request: Request,
    who: Writer,
    company: HeaderChoice = None,
    title: HeaderChoice = None,
    link: HeaderChoice = None,
    stage: HeaderChoice = None,
    applied_on: HeaderChoice = None,
    notes: HeaderChoice = None,
) -> ApplicationImportPreviewOut:
    """Your own spreadsheet (.csv or .xlsx, first sheet, header in the first row; at most 2 MB
    and 2,000 rows) read row by row: what would be created, or why a row is skipped. Saves
    nothing; no link is opened. Columns are guessed from the header names; send a field with a
    header name to choose its column, or with "-" to use no column. A LinkedIn "Get a copy of
    your data" .zip (at most 50 MB) is read too: only its Job Applications and Saved Jobs files,
    saved jobs with stage saved and no date. 415 for other files."""
    body = await file.read(importer.MAX_ZIP + 1)
    chosen: dict[ImportField, str | None] = {
        "company": company,
        "title": title,
        "link": link,
        "stage": stage,
        "applied_on": applied_on,
        "notes": notes,
    }
    return await importer.preview_import(
        request.app.state.pool, who, file.filename or "", body, chosen
    )


@router.post("/import", operation_id="importApplications")
async def import_applications(
    body: ApplicationImportIn, request: Request, who: Writer
) -> ApplicationImportOut:
    """Creates the preview rows you confirmed, after checking each one again. A row whose job
    you already track is skipped, so sending the same rows twice creates nothing new."""
    state = request.app.state
    return await importer.import_rows(state.pool, state.kek, who, body)


@router.get("/{application_id}", operation_id="getApplication")
async def get_application(
    request: Request, response: Response, who: Reader, application_id: UUID
) -> ApplicationOut:
    return _with_etag(response, await service.get(request.app.state.pool, who, application_id))


@router.patch("/{application_id}", operation_id="updateApplication")
async def update_application(
    application_id: UUID,
    body: ApplicationUpdateIn,
    request: Request,
    response: Response,
    who: Writer,
    if_match: Annotated[
        str,
        Header(max_length=20, description='The ETag you loaded, e.g. "3"; an older one gives 409'),
    ],
) -> ApplicationOut:
    version = required_version(if_match)
    moved = await service.move(request.app.state.pool, who, application_id, version, body.stage)
    return _with_etag(response, moved)


@router.get("/{application_id}/timeline", operation_id="getApplicationTimeline")
async def get_timeline(application_id: UUID, request: Request, who: Reader) -> TimelineOut:
    """Every row of the application's history, newest first: stage changes, notes, follow-ups
    sent, replies, snoozes and interview rounds added. Rows are never changed or removed."""
    state = request.app.state
    return await service.timeline(state.pool, state.kek, who, application_id)


@router.post("/{application_id}/screening-answers", operation_id="draftScreeningAnswers")
async def draft_screening_answers(
    application_id: UUID, body: ScreeningAnswersIn, request: Request, who: Writer
) -> ScreeningAnswersOut:
    """CO-TLR-08: draft answers to the form's screening questions from your own stories, each with
    the lines it quotes and Sure / Fairly sure / Estimate. Legal and work-status questions get
    "legal: answered by code only". With the local model on it may reword, never add a fact.
    Nothing is stored or sent: you confirm or edit each draft."""
    state = request.app.state
    local = None
    if state.settings.ai_provider == "local":
        if getattr(state, "screening_model", None) is None:
            state.screening_model = LocalModel(
                state.settings.local_ai_url, state.settings.local_ai_model
            )
        local = (state.screening_model, state.settings.local_ai_model)
    return await screening.answers(state.pool, state.kek, who, application_id, body, local)


@router.post("/{application_id}/events", operation_id="addApplicationEvent", status_code=201)
async def add_event(
    application_id: UUID,
    body: EventIn,
    request: Request,
    response: Response,
    who: Writer,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> TimelineEventOut:
    """Add a note, "I sent a follow-up", "they replied", or "remind me on" a day (follow_up_snoozed
    with remind_on, at most 60 days ahead). Never changes the stage: that is updateApplication.
    Optional Idempotency-Key (a UUID): the same key again gives the first row, 200 and
    Idempotent-Replayed: true; the same key with another request is 422 idempotency_key_reused."""
    state = request.app.state
    made, created = await service.add_event(
        state.pool, state.kek, who, application_id, body, idempotency_key
    )
    if not created:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    return made


def _with_etag(response: Response, application: ApplicationOut) -> ApplicationOut:
    response.headers["ETag"] = f'"{application.version}"'
    return application
