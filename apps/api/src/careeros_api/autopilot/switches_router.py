from fastapi import APIRouter, Request

from careeros_api.autopilot import switches
from careeros_api.autopilot.router import Writer
from careeros_api.autopilot.schemas import MySwitchIn, SwitchOut, TeamSwitchIn
from careeros_api.platform.errors import ErrorOut
from careeros_api.sources.router import AdminReader, AdminWriter

router = APIRouter(
    tags=["autopilot"], responses={401: {"model": ErrorOut}, 404: {"model": ErrorOut}}
)


@router.get("/api/v1/admin/kill-switches", operation_id="listKillSwitches")
async def list_kill_switches(request: Request, who: AdminReader) -> list[SwitchOut]:
    """Team only. Every global and per-ATS switch that was ever set, paused or not."""
    return await switches.list_switches(request.app.state.pool, who)


@router.put("/api/v1/admin/kill-switches", operation_id="putKillSwitch")
async def put_kill_switch(body: TeamSwitchIn, request: Request, who: AdminWriter) -> SwitchOut:
    """Team only. Pause or resume one scope by hand. Paused means nothing is submitted there."""
    key = "global" if body.scope == "global" else body.key
    return await switches.put_team_switch(
        request.app.state.pool, who, body.scope, key, body.paused, body.reason
    )


@router.put("/api/v1/autopilot/switch", operation_id="putMyAutopilotSwitch")
async def put_my_switch(body: MySwitchIn, request: Request, who: Writer) -> SwitchOut:
    """Pause (or resume) your own autopilot with no end date; Prepare makes nothing while paused."""
    return await switches.put_my_switch(request.app.state.pool, who, body.paused)
