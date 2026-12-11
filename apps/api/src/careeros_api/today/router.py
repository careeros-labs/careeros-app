from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.today import digest, service
from careeros_api.today.schemas import (
    DigestSettingsIn,
    DigestSettingsOut,
    TodayDifferentSlot,
    TodayDigestOut,
    TodayOut,
)

router = APIRouter(prefix="/api/v1", tags=["today"], responses={401: {"model": ErrorOut}})


@router.get("/today", operation_id="getToday")
async def get_today(request: Request, who: Annotated[Principal, Depends(signed_in)]) -> TodayOut:
    """What to do today, in one answer: follow-ups due, new strong matches and saved jobs
    waiting, each list capped, with the full counts. Only this workspace's own data."""
    return await service.today(request.app.state.pool, request.app.state.kek, who)


@router.get("/today/something-different", operation_id="getTodayDifferent")
async def get_today_different(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> TodayDifferentSlot | None:
    """One new job that is not a strong fit, at a random place in the list, the same all day.
    null when nothing else is new. A page that has the switch off simply never asks."""
    return await service.something_different(request.app.state.pool, request.app.state.kek, who)


@router.get("/today/digest", operation_id="getTodayDigest")
async def get_digest(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> TodayDigestOut | None:
    """The newest daily digest, or null before the first one. In the app only."""
    return await digest.latest(request.app.state.pool, who)


@router.get("/today/digest/settings", operation_id="getDigestSettings")
async def get_digest_settings(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> DigestSettingsOut:
    """Off, at 08:30, until the person saves their own settings."""
    return await digest.get_settings(request.app.state.pool, who)


@router.put("/today/digest/settings", operation_id="putDigestSettings")
async def put_digest_settings(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)], body: DigestSettingsIn
) -> DigestSettingsOut:
    return await digest.put_settings(request.app.state.pool, who, body)
