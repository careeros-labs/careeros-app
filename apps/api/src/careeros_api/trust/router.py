from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from careeros_api.identity import Principal, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.trust import screener
from careeros_api.trust.schemas import VendorScreenIn, VendorScreenOut

router = APIRouter(tags=["trust"], responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})


@router.put("/api/v1/vendors/{vendor_key}/screen", operation_id="putVendorScreen")
async def put_vendor_screen(
    body: VendorScreenIn,
    request: Request,
    who: Annotated[Principal, Depends(signed_in_write)],
    vendor_key: Annotated[str, Path(pattern=screener.DOMAIN.pattern, max_length=120)],
) -> VendorScreenOut:
    """Your answer to "Work with them?" for a vendor's mail domain (cookie + CSRF). Yes: a good
    trust sign. No: the vendor's mail is hidden for 90 days, never deleted. Later: ask again in
    7 days. Send a new answer any time to change it."""
    return await screener.answer(request.app.state.pool, who, vendor_key, body.answer)
