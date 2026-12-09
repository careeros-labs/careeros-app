from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.journal import service
from careeros_api.journal.schemas import JournalEntryIn, JournalEntryOut, JournalListOut
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT

router = APIRouter(
    prefix="/api/v1/journal",
    tags=["journal"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listJournalEntries")
async def list_entries(
    request: Request,
    who: Reader,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> JournalListOut:
    """The signed-in person's own entries, newest first. Nobody else, not even another member of
    the workspace, can read them."""
    state = request.app.state
    return await service.list_entries(state.pool, state.kek, who, cursor, limit)


@router.post("", operation_id="createJournalEntry", status_code=201)
async def create_entry(body: JournalEntryIn, request: Request, who: Writer) -> JournalEntryOut:
    """A new entry dated now. The text (1-4000 characters, trimmed) is stored sealed."""
    state = request.app.state
    return await service.add(state.pool, state.kek, who, body)


@router.patch("/{entry_id}", operation_id="updateJournalEntry")
async def update_entry(
    entry_id: UUID, body: JournalEntryIn, request: Request, who: Writer
) -> JournalEntryOut:
    """Replaces the text; the entry keeps its date. The last save wins."""
    state = request.app.state
    return await service.change(state.pool, state.kek, who, entry_id, body)


@router.delete("/{entry_id}", operation_id="deleteJournalEntry", status_code=204)
async def delete_entry(entry_id: UUID, request: Request, who: Writer) -> None:
    """Gone for good; there is no undo."""
    await service.remove(request.app.state.pool, who, entry_id)
