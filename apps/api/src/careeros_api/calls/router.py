from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from careeros_api.calls import service
from careeros_api.calls.schemas import (
    BriefingOut,
    CallIn,
    CallListOut,
    CallOut,
    PromiseOut,
    PromiseUpdateIn,
)
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.versions import required_version

router = APIRouter(
    prefix="/api/v1",
    tags=["calls"],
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
IfMatch = Annotated[
    str, Header(max_length=20, description='The ETag you loaded, e.g. "3"; an older one gives 409')
]


@router.post("/contacts/{contact_id}/calls", operation_id="logCall", status_code=201)
async def log_call(
    contact_id: UUID,
    body: CallIn,
    request: Request,
    response: Response,
    who: Writer,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> CallOut:
    """A call with this contact, after it happened: notes, what the user told them (rate,
    availability), whether an RTR was given, and promises (who owes what by when).
    Optional Idempotency-Key (a UUID): the same key again gives the first call, 200 and
    Idempotent-Replayed: true; the same key with another request is 422 idempotency_key_reused."""
    state = request.app.state
    made, created = await service.log(state.pool, state.kek, who, contact_id, body, idempotency_key)
    if not created:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    return made


@router.get("/contacts/{contact_id}/calls", operation_id="listCalls")
async def list_calls(contact_id: UUID, request: Request, who: Reader) -> CallListOut:
    """This contact's calls, newest first (at most 100)."""
    state = request.app.state
    return await service.calls(state.pool, state.kek, who, contact_id)


@router.get("/contacts/{contact_id}/briefing", operation_id="getCallBriefing")
async def get_call_briefing(contact_id: UUID, request: Request, who: Reader) -> BriefingOut:
    """Before a call: applications with stages, the last call, open promises and what the user
    told this contact last (with the different value told before it)."""
    state = request.app.state
    return await service.briefing(state.pool, state.kek, who, contact_id)


@router.delete("/calls/{call_id}", operation_id="deleteCall", status_code=204)
async def delete_call(call_id: UUID, request: Request, who: Writer, if_match: IfMatch) -> None:
    """Removes the call with its promises; the contact and the applications stay."""
    await service.remove(request.app.state.pool, who, call_id, required_version(if_match))


@router.patch("/promises/{promise_id}", operation_id="updatePromise")
async def update_promise(
    promise_id: UUID,
    body: PromiseUpdateIn,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch,
) -> PromiseOut:
    """done true marks it done (the first time counts); false opens it again."""
    state = request.app.state
    changed = await service.mark_promise(
        state.pool, state.kek, who, promise_id, required_version(if_match), body.done
    )
    response.headers["ETag"] = f'"{changed.version}"'
    return changed
