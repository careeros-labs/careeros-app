from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BeforeValidator

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.interviews import service
from careeros_api.interviews.prep import Minutes
from careeros_api.interviews.schemas import (
    AfterRoundOut,
    InterviewListOut,
    PrepOut,
    QuestionReviewIn,
    RoundIn,
    RoundListOut,
    RoundOut,
    RoundUpdateIn,
    TaskCheckIn,
    TaskCheckOut,
)
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT
from careeros_api.platform.versions import required_version

router = APIRouter(
    prefix="/api/v1",
    tags=["interviews"],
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


@router.post("/applications/{application_id}/rounds", operation_id="createInterviewRound")
async def create_round(
    application_id: UUID, body: RoundIn, request: Request, response: Response, who: Writer
) -> RoundOut:
    """201 for a new round. When this application already has a round of this type at this
    moment (a double click), 200 with that round unchanged: the rest of this second body, e.g.
    other notes, is ignored; change a round with updateInterviewRound. Adding a round never
    changes the stage."""
    state = request.app.state
    made, created = await service.add(state.pool, state.kek, who, application_id, body)
    response.status_code = 201 if created else 200
    return _with_etag(response, made)


@router.get("/applications/{application_id}/rounds", operation_id="listInterviewRounds")
async def list_rounds(application_id: UUID, request: Request, who: Reader) -> RoundListOut:
    """All rounds of one application, soonest first."""
    state = request.app.state
    return await service.for_application(state.pool, state.kek, who, application_id)


@router.get("/rounds/{round_id}", operation_id="getInterviewRound")
async def get_round(round_id: UUID, request: Request, response: Response, who: Reader) -> RoundOut:
    state = request.app.state
    return _with_etag(response, await service.get(state.pool, state.kek, who, round_id))


@router.get("/rounds/{round_id}/prep", operation_id="getInterviewPrep")
async def get_prep(
    round_id: UUID,
    request: Request,
    who: Reader,
    minutes: Annotated[
        Minutes,
        BeforeValidator(int),
        Query(description="The time you have to prepare: 10, 30, 60, 180 or 480 (a day)"),
    ],
) -> PrepOut:
    """Fixed prep steps that add up to the time chosen, questions to ask them by round type, and
    your own records cut to fit: the job's skills with their proof, case studies to say out loud,
    and your notes. Rules only. Empty with `hidden` while the round is on."""
    state = request.app.state
    return await service.prep_plan(state.pool, state.kek, who, round_id, minutes)


@router.post("/rounds/{round_id}/task-check", operation_id="checkTakeHomeTask")
async def check_task(
    round_id: UUID, body: TaskCheckIn, request: Request, who: Writer
) -> TaskCheckOut:
    """Read a pasted take-home task for scam signs (fees, cheques, chat apps, passwords, downloads,
    free production work). A warning only, never a block. The text is not stored."""
    state = request.app.state
    return await service.task_check(state.pool, state.kek, who, round_id, body.text)


@router.get("/rounds/{round_id}/drafts", operation_id="getAfterRoundDrafts")
async def get_drafts(round_id: UUID, request: Request, who: Reader) -> AfterRoundOut:
    """The thank-you (from the moment the round ends, for a week) and the follow-up (when due;
    at most two) as drafts. Nothing is sent: you send them. Mark one sent in the debrief."""
    state = request.app.state
    return await service.after_round(state.pool, state.kek, who, round_id)


@router.get(
    "/rounds/{round_id}/calendar.ics",
    operation_id="getRoundCalendarFile",
    response_class=Response,
    responses={200: {"content": {"text/calendar": {"schema": {"type": "string"}}}}},
)
async def get_calendar_file(round_id: UUID, request: Request, who: Reader) -> Response:
    """The round as a calendar file (.ics) to add to any calendar. Holds the times, the job, who
    you meet, the place and the link you entered; never your notes or debrief."""
    state = request.app.state
    text = await service.calendar_file(state.pool, state.kek, who, round_id)
    return Response(
        text,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="interview.ics"'},
    )


@router.patch("/rounds/{round_id}", operation_id="updateInterviewRound")
async def update_round(
    round_id: UUID,
    body: RoundUpdateIn,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch,
) -> RoundOut:
    """Only the fields sent change. outcome other than pending needs a round that has started."""
    state = request.app.state
    changed = await service.change(
        state.pool, state.kek, who, round_id, required_version(if_match), body
    )
    return _with_etag(response, changed)


@router.post("/rounds/{round_id}/question-reviews", operation_id="markQuestionReviewed")
async def mark_question_reviewed(
    round_id: UUID, body: QuestionReviewIn, request: Request, response: Response, who: Writer
) -> RoundOut:
    """You went over a question that felt weak: it comes back on its next review day (1, 3, 7
    and 14 days after the round), and stops after the fourth. A `step` already done changes
    nothing. 422 when the debrief has no weak question with this text."""
    state = request.app.state
    return _with_etag(
        response, await service.mark_reviewed(state.pool, state.kek, who, round_id, body)
    )


@router.delete("/rounds/{round_id}", operation_id="deleteInterviewRound", status_code=204)
async def delete_round(round_id: UUID, request: Request, who: Writer, if_match: IfMatch) -> None:
    await service.remove(request.app.state.pool, who, round_id, required_version(if_match))


@router.get("/interviews", operation_id="listInterviews")
async def list_interviews(
    request: Request,
    who: Reader,
    upcoming: bool = True,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> InterviewListOut:
    """The person's rounds across applications, each with its job. upcoming=true: not ended yet
    (a round without an end counts as one hour), soonest first; upcoming=false: ended, latest
    first."""
    state = request.app.state
    return await service.interviews(state.pool, state.kek, who, upcoming, limit)


def _with_etag(response: Response, round_out: RoundOut) -> RoundOut:
    response.headers["ETag"] = f'"{round_out.version}"'
    return round_out
