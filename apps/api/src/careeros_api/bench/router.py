"""The submittal (bench) card: /api/v1/me/bench-card."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.bench import service
from careeros_api.bench.schemas import BenchCardOut
from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/me/bench-card",
    tags=["profile"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}},
)


@router.get("", operation_id="getBenchCard")
async def get_bench_card(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> BenchCardOut:
    """What a vendor needs to submit you, from your own records: no SSN, birth date, visa number
    or ID. Nothing is sent; you print, copy or save it yourself."""
    return await service.bench_card(request.app.state.pool, request.app.state.kek, who)
