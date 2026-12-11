from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.notifications import service
from careeros_api.notifications.schemas import NotificationsOut
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/notifications", tags=["notifications"], responses={401: {"model": ErrorOut}}
)


@router.get("", operation_id="listNotifications")
async def list_notifications(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> NotificationsOut:
    """CO-NTF-03, the bell: stage moves and replies CareerOS made, interviews within 48 hours,
    follow-ups due, automatic runs that need you, were submitted or failed, and support answers,
    newest first (at most 30, last 14 days), with how many came since the bell was last opened."""
    return await service.feed(request.app.state.pool, request.app.state.kek, who)


@router.post("/read", operation_id="readNotifications", status_code=204)
async def read_notifications(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> Response:
    """Opening the bell: everything shown until now counts as seen."""
    await service.mark_seen(request.app.state.pool, who)
    return Response(status_code=204)
