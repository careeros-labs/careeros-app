"""Money items that need the person: insurance expiring, contracts ending, timesheets waiting for
approval, invoices past due. Read only. The contract exists so the web app can be built against
it; it answers 501 until the list behind it is built."""

from typing import Annotated

from fastapi import APIRouter, Depends

from careeros_api.identity import Principal, signed_in
from careeros_api.offers.due_schemas import DueListOut
from careeros_api.platform.errors import ErrorOut, NotBuiltError

router = APIRouter(
    prefix="/api/v1/money",
    tags=["offers"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 501: {"model": ErrorOut}},
)

Reader = Annotated[Principal, Depends(signed_in)]


@router.get("/due", operation_id="listMoneyDue")
async def list_money_due(who: Reader) -> DueListOut:
    """Insurance expiring within 30 days or expired, running contracts ending within 30 days,
    timesheets waiting too long, and invoices overdue or short paid; soonest first."""
    raise NotBuiltError
