"""Proof of each application: /api/v1/applications/{application_id}/receipts."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, UploadFile

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut, PayloadTooLargeError
from careeros_api.receipts import service
from careeros_api.receipts.schemas import ReceiptListOut, ReceiptOut, ReceiptTextIn

router = APIRouter(
    prefix="/api/v1/applications/{application_id}/receipts",
    tags=["receipts"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        413: {"model": ErrorOut},
        415: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
_EXTENSION = {
    "application/json": ".json",
    "text/plain": ".txt",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}


@router.get("", operation_id="listReceipts")
async def list_receipts(application_id: UUID, request: Request, who: Reader) -> ReceiptListOut:
    state = request.app.state
    return await service.list_receipts(state.pool, state.kek, who, application_id)


@router.post("/posting", operation_id="savePostingReceipt", status_code=201)
async def save_posting(
    application_id: UUID, request: Request, response: Response, who: Writer
) -> ReceiptOut:
    """Copy the job posting as it is now (never fetched). 200 when the same text is kept already."""
    receipt, created = await service.save_posting(request.app.state.pool, who, application_id)
    response.status_code = 201 if created else 200
    return receipt


@router.post("/text", operation_id="addTextReceipt", status_code=201)
async def add_text(
    application_id: UUID, body: ReceiptTextIn, request: Request, response: Response, who: Writer
) -> ReceiptOut:
    """A pasted confirmation, sealed with your key. 200 when the same text is kept already."""
    receipt, created = await service.add_text(
        request.app.state.pool,
        request.app.state.kek,
        who,
        application_id,
        body.text,
        body.happened_at,
    )
    response.status_code = 201 if created else 200
    return receipt


@router.post("/files", operation_id="addFileReceipt", status_code=201)
async def add_file(
    application_id: UUID, file: UploadFile, request: Request, response: Response, who: Writer
) -> ReceiptOut:
    """A screenshot (PNG, JPEG, WebP) or a PDF up to 10 MB, sealed with your key; the type is read
    from the file itself. 415 for other files, 413 when too large."""
    body = await file.read(service.MAX_FILE + 1)
    if len(body) > service.MAX_FILE:
        raise PayloadTooLargeError(limit=service.MAX_FILE)
    receipt, created = await service.add_file(
        request.app.state.pool, request.app.state.kek, who, application_id, body
    )
    response.status_code = 201 if created else 200
    return receipt


@router.get(
    "/{receipt_id}/download",
    operation_id="downloadReceipt",
    response_class=Response,
    responses={200: {"description": "The receipt as it was kept"}},
)
async def download(
    application_id: UUID, receipt_id: UUID, request: Request, who: Reader
) -> Response:
    content_type, body = await service.download(
        request.app.state.pool, request.app.state.kek, who, application_id, receipt_id
    )
    name = f"receipt-{receipt_id}{_EXTENSION[content_type]}"
    return Response(
        body,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{receipt_id}", operation_id="deleteReceipt", status_code=204)
async def delete(application_id: UUID, receipt_id: UUID, request: Request, who: Writer) -> Response:
    await service.delete(request.app.state.pool, who, application_id, receipt_id)
    return Response(status_code=204)
