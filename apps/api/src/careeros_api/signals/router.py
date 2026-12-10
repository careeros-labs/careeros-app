"""Early hiring signals: /api/v1/signals. A separate list from jobs: a signal is not a job."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut, NotBuiltError
from careeros_api.signals.schemas import (
    HiringSignalIn,
    HiringSignalListOut,
    HiringSignalOut,
    SignalKind,
)

router = APIRouter(
    prefix="/api/v1/signals",
    tags=["signals"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
        501: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listSignals")
async def list_signals(
    who: Reader,
    kind: SignalKind | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> HiringSignalListOut:
    """Signs that a company may hire soon, newest first: public US federal contract awards for IT
    services, and the ones you noted. Never jobs: shown apart from them, never mixed in."""
    raise NotBuiltError


@router.post("", operation_id="createSignal", status_code=201)
async def create_signal(body: HiringSignalIn, who: Writer) -> HiringSignalOut:
    """Note a signal of your own (news, a talk, a funding round)."""
    raise NotBuiltError


@router.delete("/{signal_id}", operation_id="deleteSignal", status_code=204)
async def delete_signal(signal_id: UUID, who: Writer) -> Response:
    """Remove a signal you noted. Award signals are public and cannot be removed (404)."""
    raise NotBuiltError
