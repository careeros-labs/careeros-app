from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from careeros_api.account import service
from careeros_api.account.schemas import ConsentLogOut, DataCountsOut, DeletionOut, ExportOut
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.mail import revoke_grant
from careeros_api.platform import limits
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/me",
    tags=["account"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}},
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
DAY = 24 * limits.HOUR


@router.post(
    "/export",
    operation_id="requestAccountExport",
    status_code=202,
    responses={429: {"model": ErrorOut}},
)
async def request_export(request: Request, who: Writer) -> ExportOut:
    """Starts a JSON file of everything you own; poll getAccountExport until it is ready. Needs a
    sign-in from the last 10 minutes (403 reauth_required). A few a day per person (429)."""
    state = request.app.state
    await service.require_recent_sign_in(state.pool, who, datetime.now(UTC))
    limit = state.settings.limit_account_export_per_user
    await limits.enforce(request, "account_export:user", str(who.user_id), limit, DAY)
    return await service.request_export(state.pool, who, datetime.now(UTC))


@router.get("/exports/{export_id}", operation_id="getAccountExport")
async def get_export(export_id: UUID, request: Request, who: Reader) -> ExportOut:
    return await service.get_export(request.app.state.pool, who, export_id, datetime.now(UTC))


@router.get(
    "/exports/{export_id}/file",
    operation_id="downloadAccountExport",
    response_class=Response,
    responses={
        200: {
            "description": "Everything you own as one JSON file (for 24 hours after it is ready)",
            "content": {"application/json": {"schema": {"type": "object"}}},
        }
    },
)
async def download_export(export_id: UUID, request: Request, who: Reader) -> Response:
    state = request.app.state
    body = await service.export_file(state.pool, state.kek, who, export_id, datetime.now(UTC))
    return Response(
        body,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="careeros-export.json"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("", operation_id="deleteAccount", status_code=202)
async def delete_account(request: Request, who: Writer, background: BackgroundTasks) -> DeletionOut:
    """Everything you own is erased at due_at (30 days from now) unless you cancel first. Asking
    again returns the same request. Needs a sign-in from the last 10 minutes (403
    reauth_required)."""
    state = request.app.state
    await service.require_recent_sign_in(state.pool, who, datetime.now(UTC))
    deletion = await service.request_deletion(state.pool, who)
    # After the answer is sent: Google never holds up the 202 (a cancel means reconnecting Gmail).
    background.add_task(revoke_grant, state.pool, state.kek, state.google_http, who)
    return deletion


@router.get("/deletion", operation_id="getAccountDeletion")
async def get_deletion(request: Request, who: Reader) -> DeletionOut | None:
    """The open deletion request, or null when there is none."""
    return await service.get_deletion(request.app.state.pool, who)


@router.delete("/deletion", operation_id="cancelAccountDeletion", status_code=204)
async def cancel_deletion(request: Request, who: Writer) -> None:
    """Keeps the account; 404 when no deletion is waiting."""
    await service.cancel_deletion(request.app.state.pool, who)


@router.get("/data-counts", operation_id="getDataCounts")
async def get_data_counts(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> DataCountsOut:
    """How many of each kind of record you have, so a delete can say what goes with it."""
    return await service.data_counts(request.app.state.pool, who)


@router.get("/consents", operation_id="listConsents")
async def list_consents(request: Request, who: Reader) -> ConsentLogOut:
    """Your consent log, newest first: what you agreed to, the notice version and when; where an
    OK can be withdrawn, the page to do it."""
    return await service.consent_log(request.app.state.pool, who)
