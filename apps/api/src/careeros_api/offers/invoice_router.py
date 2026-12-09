"""The invoice tracker for C2C and 1099 contracts. The contract exists so the web app can be built
against it; every call answers 501 until the tracker behind it is built."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.offers.invoice_schemas import (
    InvoiceIn,
    InvoiceListOut,
    InvoiceOut,
    InvoicePatch,
    InvoiceStatus,
    InvoiceSummaryOut,
    ReminderDraftOut,
)
from careeros_api.platform.errors import ErrorOut, NotBuiltError
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT

router = APIRouter(
    prefix="/api/v1/invoices",
    tags=["offers"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
        501: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listInvoices")
async def list_invoices(
    who: Reader,
    contract_id: UUID | None = None,
    status: InvoiceStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> InvoiceListOut:
    """Newest added first."""
    raise NotBuiltError


@router.post("", operation_id="createInvoice", status_code=201)
async def create_invoice(body: InvoiceIn, who: Writer) -> InvoiceOut:
    """409 conflict when the contract already has an invoice with this number; 404 when the
    contract is not yours; 422 when the period ends before it starts."""
    raise NotBuiltError


@router.get("/summary", operation_id="summarizeInvoices")
async def summarize_invoices(who: Reader) -> InvoiceSummaryOut:
    """Totals per month of work: invoiced, paid and still owed."""
    raise NotBuiltError


@router.get(
    "/export.csv",
    operation_id="exportInvoices",
    response_class=Response,
    responses={
        200: {
            "description": "Every invoice as CSV (UTF-8 with BOM, CRLF), newest added first",
            "content": {"text/csv": {"schema": {"type": "string"}}},
        }
    },
)
async def export_invoices(who: Reader) -> Response:
    """A cell that starts with = + - @, a tab or a line break gets a leading ' so Excel never
    runs it."""
    raise NotBuiltError


@router.patch("/{invoice_id}", operation_id="updateInvoice")
async def update_invoice(invoice_id: UUID, body: InvoicePatch, who: Writer) -> InvoiceOut:
    raise NotBuiltError


@router.delete("/{invoice_id}", operation_id="deleteInvoice", status_code=204)
async def delete_invoice(invoice_id: UUID, who: Writer) -> Response:
    raise NotBuiltError


@router.get("/{invoice_id}/reminder-draft", operation_id="draftInvoiceReminder")
async def draft_invoice_reminder(invoice_id: UUID, who: Reader) -> ReminderDraftOut:
    """A polite payment reminder to copy, for an overdue or short-paid invoice (422 otherwise).
    Never sent by CareerOS."""
    raise NotBuiltError
