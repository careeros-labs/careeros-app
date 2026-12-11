"""GET /api/v1/rules/freshness."""

from typing import Annotated

from fastapi import APIRouter, Depends

from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut
from careeros_api.rules_check import freshness
from careeros_api.rules_check.freshness import RulesFreshnessOut

router = APIRouter(prefix="/api/v1/rules", tags=["rules"], responses={401: {"model": ErrorOut}})


@router.get("/freshness", operation_id="getRulesFreshness")
async def get_freshness(_who: Annotated[Principal, Depends(signed_in)]) -> RulesFreshnessOut:
    """When each rules file was last checked. A file with no date is "not_checked"."""
    return freshness.report()
