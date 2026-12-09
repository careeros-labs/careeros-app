"""The user's vendors. The contract exists so the web app can be built against it; every call
answers 501 until the vendor records behind it are built."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.network.schemas import (
    VendorDetail,
    VendorIn,
    VendorListOut,
    VendorOut,
    VendorPatch,
)
from careeros_api.platform.errors import ErrorOut, NotBuiltError

router = APIRouter(
    prefix="/api/v1/network/vendors",
    tags=["network"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
        501: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listVendors")
async def list_vendors(who: Reader, avoid: Annotated[bool | None, Query()] = None) -> VendorListOut:
    """Every vendor the user added or gave an RTR to, the newest RTR first, then by name."""
    raise NotBuiltError


@router.post("", operation_id="createVendor", status_code=201)
async def create_vendor(body: VendorIn, who: Writer) -> VendorOut:
    """201 new; 200 with the existing record when the name matches one (ignoring case and Inc/LLC).
    Logging an RTR adds its vendor here by itself."""
    raise NotBuiltError


@router.get("/{vendor_id}", operation_id="getVendor")
async def get_vendor(vendor_id: UUID, who: Reader) -> VendorDetail:
    raise NotBuiltError


@router.patch("/{vendor_id}", operation_id="updateVendor")
async def update_vendor(vendor_id: UUID, body: VendorPatch, who: Writer) -> VendorOut:
    raise NotBuiltError
