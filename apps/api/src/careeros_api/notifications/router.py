from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.notifications import service
from careeros_api.notifications.schemas import NotificationSettings, NotificationsOut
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


settings_router = APIRouter(
    prefix="/api/v1/notification-settings",
    tags=["notifications"],
    responses={401: {"model": ErrorOut}},
)


@settings_router.get("", operation_id="getNotificationSettings")
async def get_settings(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> NotificationSettings:
    """CO-AUTO-06 (part): quiet hours, in the person's time zone (null = none)."""
    return NotificationSettings(quiet_hours=await service.quiet_hours(request.app.state.pool, who))


@settings_router.put("", operation_id="putNotificationSettings")
async def put_settings(
    request: Request,
    body: NotificationSettings,
    who: Annotated[Principal, Depends(signed_in_write)],
) -> NotificationSettings:
    """Between these times nothing is shown as new and opening the bell does not mark it seen."""
    await service.set_quiet_hours(request.app.state.pool, who, body.quiet_hours)
    return body
