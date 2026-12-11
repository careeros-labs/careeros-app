from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.assistant import service
from careeros_api.assistant.schemas import AssistantAskIn, AssistantAskOut
from careeros_api.identity import Principal, signed_in_write
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/assistant",
    tags=["assistant"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
        503: {"model": ErrorOut},
    },
)


@router.post("/ask", operation_id="askAssistant")
async def ask_assistant(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)], body: AssistantAskIn
) -> AssistantAskOut:
    """Ask in plain words. The assistant picks from a fixed list of read tools and one draft tool,
    runs them on your own records, and shows which it used. It only reads and writes drafts: it
    never sends mail, applies, or gives an RTR. Uses the free local model and counts toward the
    daily AI allowance (429 when it is used up)."""
    return await service.ask(request, who, body.question)
