"""The rate converter. Pure maths: nothing is stored. The contract exists so the web app can be
built against it; it answers 501 until the maths behind it is built."""

from fastapi import APIRouter, Depends

from careeros_api.identity import signed_in
from careeros_api.offers.schemas import RateConvertIn, RateConvertOut
from careeros_api.platform.errors import ErrorOut, NotBuiltError

router = APIRouter(
    prefix="/api/v1",
    tags=["offers"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        422: {"model": ErrorOut},
        501: {"model": ErrorOut},
    },
)


@router.post("/rates/convert", operation_id="convertRate", dependencies=[Depends(signed_in)])
async def convert_rate(body: RateConvertIn) -> RateConvertOut:
    """A rate or salary as a yearly value in salary dollars, and the matching rate for each other
    tax type, at 0, 4 and 8 bench weeks. Every assumption comes back with its label and source.
    Not tax advice: no income tax, state tax or S-corp split."""
    raise NotBuiltError
