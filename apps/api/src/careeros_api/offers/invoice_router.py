"""The invoice tracker for C2C and 1099 contracts."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.offers import invoices
from careeros_api.offers.invoice_schemas import (
    InvoiceIn,
    InvoiceListOut,
    InvoiceOut,
    InvoicePatch,
    InvoiceStatus,
    InvoiceSummaryOut,
    ReminderDraftOut,
)
from careeros_api.platform.errors import ErrorOut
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
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listInvoices")
async def list_invoices(
    request: Request,
    who: Reader,
    contract_id: UUID | None = None,
    status: InvoiceStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> InvoiceListOut:
    """Newest added first."""
    return await invoices.list_invoices(
        request.app.state.pool, who, contract_id, status, cursor, limit
    )


@router.post("", operation_id="createInvoice", status_code=201)
async def create_invoice(body: InvoiceIn, request: Request, who: Writer) -> InvoiceOut:
    """409 conflict when the contract already has an invoice with this number; 404 when the
    contract is not yours; 422 when the period ends before it starts."""
    return await invoices.create(request.app.state.pool, who, body)


@router.get("/summary", operation_id="summarizeInvoices")
async def summarize_invoices(request: Request, who: Reader) -> InvoiceSummaryOut:
    """Totals per month of work: invoiced, paid and still owed."""
    return await invoices.summary(request.app.state.pool, who)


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
async def export_invoices(request: Request, who: Reader) -> Response:
    """A cell that starts with = + - @, a tab or a line break gets a leading ' so Excel never
    runs it."""
    text = await invoices.export_csv(request.app.state.pool, who)
    name = f"careeros-invoices-{datetime.now(UTC).date().isoformat()}.csv"
    return Response(
        text.encode(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@router.patch("/{invoice_id}", operation_id="updateInvoice")
async def update_invoice(
    invoice_id: UUID, body: InvoicePatch, request: Request, who: Writer
) -> InvoiceOut:
    return await invoices.update(request.app.state.pool, who, invoice_id, body)


@router.delete("/{invoice_id}", operation_id="deleteInvoice", status_code=204)
async def delete_invoice(invoice_id: UUID, request: Request, who: Writer) -> Response:
    await invoices.delete(request.app.state.pool, who, invoice_id)
    return Response(status_code=204)


@router.get("/{invoice_id}/reminder-draft", operation_id="draftInvoiceReminder")
async def draft_invoice_reminder(
    invoice_id: UUID, request: Request, who: Reader
) -> ReminderDraftOut:
    """A polite payment reminder to copy, for an overdue or short-paid invoice (422 otherwise).
    Never sent by CareerOS."""
    return await invoices.reminder_draft(request.app.state.pool, who, invoice_id)
