from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.export import service
from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/export",
    tags=["export"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}},
)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get(
    "/workbook.xlsx",
    operation_id="exportWorkbook",
    response_class=Response,
    responses={
        200: {
            "description": "One Excel workbook with everything (see the endpoint description)",
            "content": {XLSX: {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def export_workbook(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> Response:
    """Sheets: Dashboard (counts by stage and tax term, applied this week), Applications,
    Interview rounds, Saved searches, Job sources. Header rows are bold and frozen. Times are
    Excel dates in UTC; pay is a number with its currency and period in their own columns. A text
    cell that starts with = + - @, a tab or a line break gets a leading ' so Excel never runs it."""
    state = request.app.state
    now = datetime.now(UTC)
    body = await service.workbook(state.pool, state.kek, who, now)
    return Response(
        body,
        media_type=XLSX,
        headers={
            "Content-Disposition": f'attachment; filename="careeros-{now.date().isoformat()}.xlsx"',
            "Cache-Control": "no-store",
        },
    )
