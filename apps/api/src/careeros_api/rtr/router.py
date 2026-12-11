"""The RTR ledger: log, list, check, read, withdraw. There is no delete: the ledger is the proof."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut, IdempotencyKeyRequiredError
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT
from careeros_api.rtr import service
from careeros_api.rtr.schemas import (
    RtrCheckIn,
    RtrCheckOut,
    RtrIn,
    RtrListOut,
    RtrOut,
    RtrPatch,
    RtrStatus,
)

router = APIRouter(
    prefix="/api/v1/rtr",
    tags=["rtr"],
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
# A repeated click with the same key logs nothing new and gets the same answer.
IdempotencyKey = Annotated[UUID | None, Header(alias="Idempotency-Key")]


@router.get("", operation_id="listRtrs")
async def list_rtrs(
    request: Request,
    who: Reader,
    status: Annotated[RtrStatus | None, Query()] = None,
    vendor: Annotated[str | None, Query(max_length=200)] = None,
    end_client: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> RtrListOut:
    """Newest signed first. vendor and end_client match whole names, ignoring case and Inc/LLC."""
    return await service.list_rtrs(
        request.app.state.pool,
        request.app.state.kek,
        who,
        status,
        vendor,
        end_client,
        cursor,
        limit,
    )


@router.get(
    "/export.csv",
    operation_id="exportRtrs",
    response_class=Response,
    responses={
        200: {
            "description": "Every RTR as CSV (UTF-8 with BOM, CRLF), newest signed first",
            "content": {"text/csv": {"schema": {"type": "string"}}},
        },
    },
)
async def export_rtrs(request: Request, who: Reader) -> Response:
    """Every RTR of the workspace with its text and notes, for the user's own records. Times are
    UTC. A cell that starts with = + - @, a tab or a line break gets a leading ' so Excel never
    runs it."""
    text = await service.export_csv(request.app.state.pool, request.app.state.kek, who)
    name = f"careeros-rtrs-{datetime.now(UTC).date().isoformat()}.csv"
    return Response(
        text.encode(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("", operation_id="createRtr", status_code=201)
async def create_rtr(
    body: RtrIn, request: Request, who: Writer, idempotency_key: IdempotencyKey = None
) -> RtrOut:
    """409 rtr_conflict (details: rtr_id, vendor, end_client, signed_at, can_override) when another
    vendor holds an active RTR for the same job or opening (can_override false: always refused) or
    the same end client with a similar title (send override_reason to log it anyway). The same
    Idempotency-Key and body again returns the first RTR; another body gives 422
    idempotency_key_reused."""
    if idempotency_key is None:
        raise IdempotencyKeyRequiredError
    return await service.create_rtr(
        request.app.state.pool, request.app.state.kek, who, body, idempotency_key
    )


@router.post("/check", operation_id="checkRtr")
async def check_rtr(body: RtrCheckIn, request: Request, who: Reader) -> RtrCheckOut:
    """Before signing: which other vendors already hold this opening, and is the end client
    unknown. Changes nothing."""
    return await service.check(request.app.state.pool, request.app.state.kek, who, body)


@router.get("/{rtr_id}", operation_id="getRtr")
async def get_rtr(rtr_id: UUID, request: Request, who: Reader) -> RtrOut:
    return await service.get_rtr(request.app.state.pool, request.app.state.kek, who, rtr_id)


@router.get(
    "/{rtr_id}/proof",
    operation_id="getRtrProof",
    response_class=Response,
    responses={
        200: {
            "description": "A plain-text copy of this RTR from the user's own records",
            "content": {"text/plain": {"schema": {"type": "string"}}},
        },
    },
)
async def get_rtr_proof(rtr_id: UUID, request: Request, who: Reader) -> Response:
    """The RTR as stored (vendor, client, rate, signed time, text, notes, status) as a text file to
    keep or show in a dispute. Times are UTC. CareerOS cannot sign or notarise it. It does not hold
    the vendor's email yet: an RTR has no link to a mail."""
    text = await service.proof_text(request.app.state.pool, request.app.state.kek, who, rtr_id)
    return Response(
        text.encode(),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="rtr-proof-{rtr_id}.txt"',
            "Cache-Control": "no-store",
        },
    )


@router.patch("/{rtr_id}", operation_id="updateRtr")
async def update_rtr(rtr_id: UUID, body: RtrPatch, request: Request, who: Writer) -> RtrOut:
    """Withdraw it or change the notes. There is no delete: the ledger is the user's proof."""
    return await service.update_rtr(
        request.app.state.pool, request.app.state.kek, who, rtr_id, body
    )
