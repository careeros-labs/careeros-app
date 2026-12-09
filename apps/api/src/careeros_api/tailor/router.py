"""The tailoring contract. The web app is built against it now; every call answers 501 until the
AI step that writes drafts is built (it needs an AI key)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut, IdempotencyKeyRequiredError, NotBuiltError
from careeros_api.tailor.schemas import (
    ChangeUpdateIn,
    CoverLetterIn,
    DocumentOut,
    TailorIn,
    TaskOut,
    TaskStarted,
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
        501: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
# A repeated click with the same key starts nothing new and gets the same answer.
IdempotencyKey = Annotated[UUID | None, Header(alias="Idempotency-Key")]


@router.post("/jobs/{job_id}/tailor", operation_id="tailorResume", status_code=202)
async def tailor_resume(
    job_id: UUID, body: TailorIn, who: Writer, idempotency_key: IdempotencyKey = None
) -> TaskStarted:
    """Starts a tailored resume draft; follow it with getTask."""
    _require(idempotency_key)
    raise NotBuiltError


@router.post("/jobs/{job_id}/cover-letter", operation_id="writeCoverLetter", status_code=202)
async def write_cover_letter(
    job_id: UUID, body: CoverLetterIn, who: Writer, idempotency_key: IdempotencyKey = None
) -> TaskStarted:
    _require(idempotency_key)
    raise NotBuiltError


@router.get("/tasks/{task_id}", operation_id="getTask")
async def get_task(task_id: UUID, who: Reader) -> TaskOut:
    raise NotBuiltError


@router.get("/documents/{document_id}", operation_id="getDocument")
async def get_document(document_id: UUID, who: Reader) -> DocumentOut:
    raise NotBuiltError


@router.patch("/documents/{document_id}/changes/{change_id}", operation_id="updateDocumentChange")
async def update_document_change(
    document_id: UUID,
    change_id: UUID,
    body: ChangeUpdateIn,
    who: Writer,
    if_match: Annotated[str, Header(alias="If-Match")],
) -> DocumentOut:
    """Accept, reject, or undo (back to proposed) one change. 409 when the draft changed since."""
    raise NotBuiltError


@router.post("/documents/{document_id}/approve", operation_id="approveDocument")
async def approve_document(document_id: UUID, who: Writer) -> DocumentOut:
    raise NotBuiltError


def _require(idempotency_key: UUID | None) -> None:
    if idempotency_key is None:
        raise IdempotencyKeyRequiredError
