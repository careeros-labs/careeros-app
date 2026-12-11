from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.memories import service
from careeros_api.memories.schemas import MemoriesOut, MemoryIn, MemoryOut, MemorySettings
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/memories",
    tags=["memories"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listMemories")
async def list_memories(request: Request, who: Reader) -> MemoriesOut:
    """What CareerOS remembers about how the person writes, newest first, each with where it
    came from; and whether it may learn more. Profile facts are not here: they live in Profile."""
    return await service.list_memories(request.app.state.pool, who)


@router.put("/settings", operation_id="putMemorySettings")
async def put_settings(body: MemorySettings, request: Request, who: Writer) -> MemorySettings:
    """Learning off: nothing new is remembered. What is already kept stays until deleted."""
    return await service.put_settings(request.app.state.pool, who, body)


@router.patch("/{memory_id}", operation_id="updateMemory")
async def update_memory(
    memory_id: UUID, body: MemoryIn, request: Request, who: Writer
) -> MemoryOut:
    """Replaces the words (1-500 characters, trimmed); where it came from stays."""
    return await service.change(request.app.state.pool, who, memory_id, body)


@router.delete("/{memory_id}", operation_id="deleteMemory", status_code=204)
async def delete_memory(memory_id: UUID, request: Request, who: Writer) -> None:
    """Gone for good; the agent stops using it at once."""
    await service.remove(request.app.state.pool, who, memory_id)
