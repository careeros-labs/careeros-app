import json
from collections.abc import AsyncIterable, AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from fastapi.sse import KEEPALIVE_COMMENT, EventSourceResponse, format_sse_event

from careeros_api.identity import Principal, signed_in
from careeros_api.live import service

router = APIRouter(prefix="/api/v1", tags=["live"])

# How long a browser waits before it reconnects by itself.
RETRY_MS = 5000
# Described by hand: the generated item schema of a streaming route is OpenAPI 3.2, which the
# client generator refuses, and errors stay JSON.
EVENT_STREAM: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "The event stream",
        "content": {"text/event-stream": {"schema": {"type": "string"}}},
    }
}


async def _stream_slot(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> AsyncIterator[Principal]:
    """Holds one of the person's few open-stream places until the stream closes."""
    with request.app.state.live.slot(who.user_id):
        yield who


@router.get(
    "/live",
    operation_id="streamLiveEvents",
    response_class=StreamingResponse,
    responses=EVENT_STREAM,
)
async def stream_live_events(
    request: Request,
    who: Annotated[Principal, Depends(_stream_slot)],
    last_event_id: Annotated[int | None, Header(ge=0)] = None,
    after: Annotated[int | None, Query(alias="last_event_id", ge=0)] = None,
) -> EventSourceResponse:
    """The signed-in person's live events (Server-Sent Events), for the web app's own pages.

    Each message: `id:` = stream position, `data:` = JSON {type, at, data}; there is no `event:`
    line. Data holds ids and counts only; fetch the details. A reconnect sends the last id as
    the Last-Event-ID header (or, from a new tab, `?last_event_id=`; the header wins) and gets
    what it missed first. Too far behind: one `stream.reset`, then reload what the page shows.
    A `: ping` comment comes every 15 s. 429 rate_limited past 5 open streams per person.
    Types now: task.done {task_id, state} (tailoring and account exports) and stream.reset.
    """
    state = request.app.state
    since = last_event_id if last_event_id is not None else after
    events = service.stream(state.pool, state.live, who, since)
    # no-cache and no proxy buffering (nginx reads X-Accel-Buffering), or events arrive late.
    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return EventSourceResponse(_wire(events), headers=headers)


async def _wire(
    events: AsyncIterable[tuple[int, service.Message | None] | None],
) -> AsyncIterator[bytes]:
    retry: int | None = RETRY_MS
    async for event in events:
        if event is None:
            yield KEEPALIVE_COMMENT
            continue
        position, message = event
        data = None if message is None else json.dumps(jsonable_encoder(message))
        yield format_sse_event(data_str=data, id=str(position), retry=retry)
        retry = None
