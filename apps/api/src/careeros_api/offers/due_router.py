"""Money items that need the person: insurance expiring, contracts ending, timesheets waiting for
approval, invoices past due. Read only."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.offers.due import money_due
from careeros_api.offers.due_schemas import MoneyDueListOut
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/money",
    tags=["offers"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}},
)

Reader = Annotated[Principal, Depends(signed_in)]


@router.get("/due", operation_id="listMoneyDue")
async def list_money_due(request: Request, who: Reader) -> MoneyDueListOut:
    """Insurance expiring within 30 days or expired, running contracts ending within 30 days,
    timesheets waiting too long, and invoices overdue or short paid; soonest first."""
    return await money_due(request.app.state.pool, request.app.state.kek, who)
