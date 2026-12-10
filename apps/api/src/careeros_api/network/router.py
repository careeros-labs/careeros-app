"""The user's vendors: notes, an avoid flag, and a scorecard from their own RTRs. No delete yet."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.network import service
from careeros_api.network.schemas import (
    VendorDetail,
    VendorIn,
    VendorListOut,
    VendorOut,
    VendorPatch,
)
from careeros_api.platform.errors import ErrorOut
from careeros_api.trust.schemas import VendorTrust

router = APIRouter(
    prefix="/api/v1/network/vendors",
    tags=["network"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listVendors")
async def list_vendors(
    request: Request, who: Reader, avoid: Annotated[bool | None, Query()] = None
) -> VendorListOut:
    """Every vendor the user added or gave an RTR to, the newest RTR first, then by name."""
    return await service.list_vendors(request.app.state.pool, who, avoid)


@router.post("", operation_id="createVendor", status_code=201)
async def create_vendor(
    body: VendorIn, request: Request, response: Response, who: Writer
) -> VendorOut:
    """201 new; 200 with the existing record when the name matches one (ignoring case and Inc/LLC).
    Logging an RTR adds its vendor here by itself."""
    vendor, created = await service.create_vendor(request.app.state.pool, who, body)
    response.status_code = 201 if created else 200
    return vendor


@router.get("/{vendor_id}", operation_id="getVendor")
async def get_vendor(vendor_id: UUID, request: Request, who: Reader) -> VendorDetail:
    return await service.get_vendor(request.app.state.pool, request.app.state.kek, who, vendor_id)


@router.get("/{vendor_id}/trust", operation_id="getVendorTrust")
async def get_vendor_trust(vendor_id: UUID, request: Request, who: Reader) -> VendorTrust:
    """Signs for and against this vendor, each with its reason, from the user's own mail, jobs
    and RTRs plus the domain's age from public RDAP (only the domain is sent). A warning, never a
    block."""
    return await service.get_vendor_trust(request.app.state.pool, who, vendor_id)


@router.patch("/{vendor_id}", operation_id="updateVendor")
async def update_vendor(
    vendor_id: UUID, body: VendorPatch, request: Request, who: Writer
) -> VendorOut:
    return await service.update_vendor(request.app.state.pool, who, vendor_id, body)
