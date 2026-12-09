from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, UploadFile

from careeros_api.contacts import service
from careeros_api.contacts.linkedin_export import MAX_BYTES
from careeros_api.contacts.schemas import (
    ImportPreviewOut,
    ImportResultOut,
    PersonIn,
    PersonListOut,
    PersonOut,
    PersonUpdateIn,
)
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut, PayloadTooLargeError
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT
from careeros_api.platform.versions import required_version

router = APIRouter(
    prefix="/api/v1/contacts",
    tags=["contacts"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        413: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
IfMatch = Annotated[
    str, Header(max_length=20, description='The ETag you loaded, e.g. "3"; an older one gives 409')
]


@router.post("", operation_id="createPerson", status_code=201)
async def create_person(
    body: PersonIn, request: Request, response: Response, who: Writer
) -> PersonOut:
    """A new contact. application_ids must be the workspace's own applications (else 422)."""
    state = request.app.state
    return _with_etag(response, await service.add(state.pool, state.kek, who, body))


@router.post("/import/linkedin/preview", operation_id="previewLinkedinImport")
async def preview_linkedin_import(
    file: UploadFile, request: Request, who: Writer
) -> ImportPreviewOut:
    """Connections.csv from the user's own LinkedIn data export (at most 2 MB and 5,000 rows):
    each row new, existing or bad. Nothing is stored; LinkedIn is never contacted."""
    state = request.app.state
    return await service.preview_linkedin(state.pool, state.kek, who, await _upload(file))


@router.post("/import/linkedin", operation_id="importLinkedin", status_code=201)
async def import_linkedin(file: UploadFile, request: Request, who: Writer) -> ImportResultOut:
    """The same file again: its new rows become contacts (source linkedin_export, role other).
    Running it twice adds nobody twice."""
    state = request.app.state
    return await service.import_linkedin(state.pool, state.kek, who, await _upload(file))


async def _upload(file: UploadFile) -> bytes:
    body = await file.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise PayloadTooLargeError(limit=MAX_BYTES)
    return body


@router.get("", operation_id="listPeople")
async def list_people(
    request: Request,
    who: Reader,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> PersonListOut:
    """The workspace's contacts, newest first."""
    state = request.app.state
    return await service.list_people(state.pool, state.kek, who, cursor, limit)


@router.get("/{contact_id}", operation_id="getPerson")
async def get_person(
    contact_id: UUID, request: Request, response: Response, who: Reader
) -> PersonOut:
    state = request.app.state
    return _with_etag(response, await service.get(state.pool, state.kek, who, contact_id))


@router.patch("/{contact_id}", operation_id="updatePerson")
async def update_person(
    contact_id: UUID,
    body: PersonUpdateIn,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch,
) -> PersonOut:
    """Only the fields sent change. application_ids, when sent, replaces the linked set."""
    state = request.app.state
    changed = await service.change(
        state.pool, state.kek, who, contact_id, required_version(if_match), body
    )
    return _with_etag(response, changed)


@router.delete("/{contact_id}", operation_id="deletePerson", status_code=204)
async def delete_person(contact_id: UUID, request: Request, who: Writer, if_match: IfMatch) -> None:
    """Removes the contact and its links; the applications stay."""
    await service.remove(request.app.state.pool, who, contact_id, required_version(if_match))


def _with_etag(response: Response, person: PersonOut) -> PersonOut:
    response.headers["ETag"] = f'"{person.version}"'
    return person
