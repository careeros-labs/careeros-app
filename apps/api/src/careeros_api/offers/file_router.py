"""The person's own files on a contract: upload, list, download, delete."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Request, Response, UploadFile

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.offers import contract_files
from careeros_api.offers.contract_files import (
    ContractFileKind,
    ContractFileListOut,
    ContractFileOut,
)
from careeros_api.platform.errors import ErrorOut, PayloadTooLargeError
from careeros_api.profile.resume_text import DOCX, MAX_UPLOAD, PDF

router = APIRouter(
    prefix="/api/v1/contracts/{contract_id}/files",
    tags=["offers"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.post(
    "",
    operation_id="uploadContractFile",
    status_code=201,
    responses={413: {"model": ErrorOut}, 415: {"model": ErrorOut}},
)
async def upload_contract_file(
    contract_id: UUID,
    file: UploadFile,
    kind: Annotated[ContractFileKind, Form()],
    request: Request,
    who: Writer,
    label: Annotated[str | None, Form(max_length=100)] = None,
) -> ContractFileOut:
    """PDF or DOCX up to 10 MB, with the same checks as a resume upload. Kept sealed with your own
    key and never read for text."""
    body = await file.read(MAX_UPLOAD + 1)
    if len(body) > MAX_UPLOAD:
        raise PayloadTooLargeError(limit=MAX_UPLOAD)
    state = request.app.state
    return await contract_files.upload(
        state.pool, state.kek, who, contract_id, kind, label, file.filename or "", body
    )


@router.get("", operation_id="listContractFiles")
async def list_contract_files(
    contract_id: UUID, request: Request, who: Reader
) -> ContractFileListOut:
    """Newest first. Names and sizes only; download one to get its bytes."""
    return await contract_files.list_files(
        request.app.state.pool, request.app.state.kek, who, contract_id
    )


@router.get(
    "/{file_id}",
    operation_id="downloadContractFile",
    response_class=Response,
    responses={
        200: {
            "description": "The file as uploaded",
            "content": {
                PDF: {"schema": {"type": "string", "format": "binary"}},
                DOCX: {"schema": {"type": "string", "format": "binary"}},
            },
        },
    },
)
async def download_contract_file(
    contract_id: UUID, file_id: UUID, request: Request, who: Reader
) -> Response:
    name, content_type, body = await contract_files.download(
        request.app.state.pool, request.app.state.kek, who, contract_id, file_id
    )
    return Response(
        body,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/{file_id}", operation_id="deleteContractFile", status_code=204)
async def delete_contract_file(
    contract_id: UUID, file_id: UUID, request: Request, who: Writer
) -> Response:
    await contract_files.delete(request.app.state.pool, who, contract_id, file_id)
    return Response(status_code=204)
