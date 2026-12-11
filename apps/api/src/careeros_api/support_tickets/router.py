"""Contact support: /api/v1/support/tickets. The team answers by email, usually within 2 working
days; the answer also shows on the ticket."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.identity.router import refuse_cross_site
from careeros_api.platform import limits
from careeros_api.platform.errors import ErrorOut
from careeros_api.support_tickets import service
from careeros_api.support_tickets.schemas import (
    BarrierReportIn,
    SupportReplyIn,
    SupportReplyOut,
    SupportTicketDetailOut,
    SupportTicketIn,
    SupportTicketListOut,
    SupportTicketOut,
)

router = APIRouter(
    prefix="/api/v1/support/tickets",
    tags=["support"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
# A person writes a few questions a week; more than this in an hour is a loop or a flood.
WRITES_PER_HOUR = 20


@router.get("", operation_id="listSupportTickets")
async def list_tickets(
    request: Request,
    who: Reader,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> SupportTicketListOut:
    """Your questions to the team, newest first."""
    return await service.list_tickets(request.app.state.pool, who, limit, cursor)


@router.post("", operation_id="createSupportTicket", status_code=201)
async def create_ticket(body: SupportTicketIn, request: Request, who: Writer) -> SupportTicketOut:
    """Ask the team a question (state open). Attach the page and records you want them to see;
    the team sees nothing else of yours."""
    await limits.enforce(request, "support_write", str(who.user_id), WRITES_PER_HOUR, limits.HOUR)
    return await service.create(request.app.state.pool, who, body)


@router.get("/{ticket_id}", operation_id="getSupportTicket")
async def get_ticket(ticket_id: UUID, request: Request, who: Reader) -> SupportTicketDetailOut:
    """One of your tickets with every reply, oldest first. Another person's is 404."""
    return await service.get(request.app.state.pool, who, ticket_id)


@router.post("/{ticket_id}/replies", operation_id="addSupportReply", status_code=201)
async def add_reply(
    ticket_id: UUID, body: SupportReplyIn, request: Request, who: Writer
) -> SupportReplyOut:
    """Add to your ticket; it goes back to the team (waiting_on_team), also when solved."""
    await limits.enforce(request, "support_write", str(who.user_id), WRITES_PER_HOUR, limits.HOUR)
    return await service.add_reply(request.app.state.pool, who, ticket_id, body)


public_router = APIRouter(
    prefix="/api/v1/public/support", tags=["support"], responses={422: {"model": ErrorOut}}
)


@public_router.post("/barrier", operation_id="reportAccessibilityBarrier", status_code=202)
async def report_barrier(body: BarrierReportIn, request: Request) -> Response:
    """Report an accessibility barrier without an account (NFR-10b): for someone who cannot sign
    in. Signed in, use createSupportTicket with kind accessibility_barrier, so the answer shows on
    the ticket. 429 rate_limited with Retry-After when this IP address reported too often."""
    refuse_cross_site(request)
    limit = request.app.state.settings.limit_barrier_reports_per_ip
    await limits.enforce(request, "barrier:ip", limits.client_ip(request), limit, limits.HOUR)
    await service.add_barrier_report(request.app.state.pool, body)
    return Response(status_code=202)
