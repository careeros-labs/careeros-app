"""Tailored resumes: start a draft (202 + task), follow the task, then accept or reject each
proposed change and approve the draft. A cover letter is started the same way and is read and
approved as a document too."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Header, Query, Request, Response, UploadFile

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import (
    RETRY_AFTER,
    ErrorOut,
    IdempotencyKeyRequiredError,
    InvalidVersionError,
    PayloadTooLargeError,
)
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT
from careeros_api.profile.resume_text import MAX_UPLOAD
from careeros_api.tailor import service, vendor_copy, versions
from careeros_api.tailor.schemas import (
    AiPauseIn,
    ChangeUpdateIn,
    CoverLetterIn,
    DocumentOut,
    KeywordCheckOut,
    ParserViewOut,
    PinIn,
    PinnedFor,
    PinOut,
    TailorIn,
    TaskOut,
    TaskStarted,
    UsageOut,
    VendorResumeCheckOut,
    VersionListOut,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["tailor"],
    responses={
        400: {"model": ErrorOut},
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
# A repeated click with the same key starts nothing new and gets the same answer.
IdempotencyKey = Annotated[UUID | None, Header(alias="Idempotency-Key")]
IfMatch = Annotated[str, Header(alias="If-Match")]
TAILOR_ERRORS: dict[int | str, dict[str, Any]] = {
    429: {
        "model": ErrorOut,
        "description": "Too many requests (rate_limited), or today's or this month's tailorings"
        " are used up (usage_limit_reached, details.resets_at)",
        "headers": RETRY_AFTER,
    },
    503: {"model": ErrorOut, "description": "No AI key on the server (not_configured)"},
}


@router.post(
    "/jobs/{job_id}/tailor", operation_id="tailorResume", status_code=202, responses=TAILOR_ERRORS
)
async def tailor_resume(
    job_id: UUID,
    body: TailorIn,
    who: Writer,
    request: Request,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> TaskStarted:
    """Starts a tailored resume draft; follow it with getTask. 409 ai_paused while the person
    has paused AI."""
    key = _require(idempotency_key)
    started = await service.start(request, who, job_id, body, key)
    response.headers["Location"] = f"/api/v1/tasks/{started.task_id}"
    return started


@router.post(
    "/jobs/{job_id}/cover-letter",
    operation_id="writeCoverLetter",
    status_code=202,
    responses=TAILOR_ERRORS,
)
async def write_cover_letter(
    job_id: UUID,
    body: CoverLetterIn,
    who: Writer,
    request: Request,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> TaskStarted:
    """Starts a cover letter draft (at most 250 words); follow it with getTask. It counts toward
    the same daily limit as tailorResume."""
    key = _require(idempotency_key)
    started = await service.start(request, who, job_id, body, key)
    response.headers["Location"] = f"/api/v1/tasks/{started.task_id}"
    return started


@router.get("/tasks/{task_id}", operation_id="getTask")
async def get_task(task_id: UUID, who: Reader, request: Request) -> TaskOut:
    return await service.get_task(request.app.state.pool, who, task_id)


@router.get("/documents/{document_id}", operation_id="getDocument")
async def get_document(
    document_id: UUID, who: Reader, request: Request, response: Response
) -> DocumentOut:
    state = request.app.state
    return _with_etag(response, await service.get_document(state.pool, state.kek, who, document_id))


@router.patch("/documents/{document_id}/changes/{change_id}", operation_id="updateDocumentChange")
async def update_document_change(
    document_id: UUID,
    change_id: UUID,
    body: ChangeUpdateIn,
    who: Writer,
    if_match: IfMatch,
    request: Request,
    response: Response,
) -> DocumentOut:
    """Accept, reject, or undo (back to proposed) one change. 409 when the draft changed since."""
    state = request.app.state
    ids = (document_id, change_id)
    changed = await service.update_change(
        state.pool, state.kek, who, ids, body.status, _version(if_match)
    )
    return _with_etag(response, changed)


@router.post("/documents/{document_id}/approve", operation_id="approveDocument")
async def approve_document(
    document_id: UUID, who: Writer, if_match: IfMatch, request: Request, response: Response
) -> DocumentOut:
    """Approves the version the person saw (If-Match); 409 when the draft changed since."""
    state = request.app.state
    approved = await service.approve(state.pool, state.kek, who, document_id, _version(if_match))
    return _with_etag(response, approved)


@router.get("/resume-versions", operation_id="listResumeVersions")
async def list_resume_versions(
    who: Reader,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> VersionListOut:
    """Your approved tailored resumes, the newest approval first, with what each is pinned for."""
    return await versions.list_versions(request.app.state.pool, who, cursor, limit)


@router.get(
    "/documents/{document_id}/docx",
    operation_id="downloadDocumentDocx",
    response_class=Response,
    responses={
        200: {
            "description": "The approved text as a plain one-column Word file",
            "content": {versions.DOCX_TYPE: {"schema": {"type": "string", "format": "binary"}}},
        },
    },
)
async def download_document_docx(
    document_id: UUID, who: Reader, request: Request, layout: versions.Layout = "plain"
) -> Response:
    """409 while the document is still a draft. layout=consultant: each job as "Client | Role |
    Dates" with an Environment line, the work status saved with the person's OK, and the file
    named First_Last_Role."""
    state = request.app.state
    name, content = await versions.word_file(state.pool, state.kek, who, document_id, layout)
    return Response(
        content,
        media_type=versions.DOCX_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/documents/{document_id}/keyword-check", operation_id="checkDocumentKeywords")
async def document_keyword_check(
    document_id: UUID, who: Writer, request: Request
) -> KeywordCheckOut:
    """CO-ATS-01/02 parse and keyword check: the job's skills against the document, as parts,
    label first ("Good · 7 of 9 must-haves shown"); missing skills split into "you have proof,
    tailor again" and "add only if true". Rules only; never "passes the ATS"."""
    state = request.app.state
    return await versions.keyword_check(state.pool, state.kek, who, document_id)


@router.get("/documents/{document_id}/parser-view", operation_id="getDocumentParserView")
async def document_parser_view(
    document_id: UUID, who: Reader, request: Request, layout: versions.Layout = "plain"
) -> ParserViewOut:
    """CO-ATS-03 "What an ATS reads": the document exported in the same layout as the Word download
    and read back by our parser, with the fields and order that survived. A parse check, never a
    pass or fail."""
    state = request.app.state
    return await versions.parser_view(state.pool, state.kek, who, document_id, layout)


@router.put("/documents/{document_id}/pin", operation_id="pinResumeVersion")
async def pin_resume_version(
    document_id: UUID, body: PinIn, who: Writer, request: Request
) -> PinOut:
    """Use this version for its company (or end client) from now on; it replaces an older pin.
    409 for a draft, a cover letter, or a posting that names no end client."""
    return await versions.pin(request.app.state.pool, who, document_id, body.on)


@router.delete(
    "/documents/{document_id}/pin/{on}", operation_id="unpinResumeVersion", status_code=204
)
async def unpin_resume_version(
    document_id: UUID, on: PinnedFor, who: Writer, request: Request
) -> None:
    """204 also when it was not pinned for that."""
    await versions.unpin(request.app.state.pool, who, document_id, on)


@router.post(
    "/applications/{application_id}/vendor-resume-check",
    operation_id="checkVendorResume",
    responses={413: {"model": ErrorOut}, 415: {"model": ErrorOut}},
)
async def check_vendor_resume(
    application_id: UUID,
    file: UploadFile,
    who: Writer,
    request: Request,
    version_id: Annotated[UUID | None, Form()] = None,
) -> VendorResumeCheckOut:
    """The vendor's copy of your resume (PDF or DOCX up to 10 MB), compared with `version_id`,
    else with the newest version you sent or approved for this job: lines they added, dates and
    titles they changed, jobs left out. Rules only; the file is read and forgotten, never stored.
    422 when no version is given and none is linked."""
    body = await file.read(MAX_UPLOAD + 1)
    if len(body) > MAX_UPLOAD:
        raise PayloadTooLargeError(limit=MAX_UPLOAD)
    state = request.app.state
    return await vendor_copy.check(state.pool, state.kek, who, application_id, body, version_id)


@router.get("/jobs/{job_id}/resume-pins", operation_id="listJobResumePins")
async def list_job_resume_pins(job_id: UUID, who: Reader, request: Request) -> list[PinOut]:
    """Your pinned versions for this job's company and end client (at most one each)."""
    return await versions.job_pins(request.app.state.pool, who, job_id)


@router.get("/usage", operation_id="getUsage")
async def get_usage(who: Reader, request: Request) -> UsageOut:
    """AI runs today and this month against their limits, when each starts again, and whether
    AI is paused. Counts and dates only."""
    state = request.app.state
    return await service.usage(state.pool, state.settings, who)


@router.patch("/usage", operation_id="updateUsage")
async def update_usage(body: AiPauseIn, who: Writer, request: Request) -> UsageOut:
    """Pause or resume AI (cookie + CSRF). Paused: tailoring answers 409 ai_paused and waiting
    runs end without calling the AI."""
    state = request.app.state
    await service.set_ai_paused(state.pool, who, body.ai_paused)
    return await service.usage(state.pool, state.settings, who)


def _require(idempotency_key: UUID | None) -> UUID:
    if idempotency_key is None:
        raise IdempotencyKeyRequiredError
    return idempotency_key


def _version(if_match: str) -> int:
    """Reads "3", W/"3" or 3, like the applications endpoints."""
    tag = if_match.strip().removeprefix("W/").strip('"')
    if not tag.isdigit():
        raise InvalidVersionError
    return int(tag)


def _with_etag(response: Response, document: DocumentOut) -> DocumentOut:
    response.headers["ETag"] = f'"{document.version}"'
    return document
