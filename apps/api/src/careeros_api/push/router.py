"""Web push: /api/v1/push."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.push import service
from careeros_api.push.service import PushConfigOut, PushEndpointIn, PushSubscriptionIn

router = APIRouter(
    prefix="/api/v1/push",
    tags=["push"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)


@router.get("/config", operation_id="getPushConfig")
async def get_config(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> PushConfigOut:
    """The server's public VAPID key for pushManager.subscribe; empty = push is off."""
    return service.config(request.app.state.vapid)


@router.post(
    "/subscribe",
    operation_id="subscribeToPush",
    status_code=204,
    responses={503: {"model": ErrorOut}},
)
async def subscribe(
    body: PushSubscriptionIn, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> Response:
    """Saves this browser's push subscription (the same address again replaces its keys). 422
    url_not_allowed when the address is not a known push service; 503 not_configured when push
    is off."""
    state = request.app.state
    user_agent = request.headers.get("user-agent", "")
    await service.subscribe(state.pool, state.kek, state.vapid, who, body, user_agent)
    return Response(status_code=204)


@router.delete("/subscribe", operation_id="unsubscribeFromPush", status_code=204)
async def unsubscribe(
    body: PushEndpointIn, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> Response:
    """Forgets this browser's subscription; 204 also when there was none."""
    await service.unsubscribe(request.app.state.pool, who, body.endpoint)
    return Response(status_code=204)
