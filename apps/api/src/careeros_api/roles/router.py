"""Project briefs (/api/v1/projects/briefs) and the job rubric (/api/v1/jobs/{job_id}/rubric)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.versions import IfMatch, wanted_version
from careeros_api.roles import briefs, gaps, rubric
from careeros_api.roles.schemas import (
    BriefDoneIn,
    BriefIn,
    BriefListOut,
    BriefOut,
    BriefPatch,
    GapActionIn,
    GapActionListOut,
    GapActionOut,
    JobRubricOut,
    TopGapsOut,
)

router = APIRouter(
    prefix="/api/v1/projects/briefs",
    tags=["evidence"],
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


@router.get("", operation_id="listProjectBriefs")
async def list_briefs(request: Request, who: Reader) -> BriefListOut:
    return await briefs.list_briefs(request.app.state.pool, who)


@router.post("", operation_id="createProjectBrief", status_code=201)
async def create_brief(
    body: BriefIn, request: Request, response: Response, who: Writer
) -> BriefOut:
    """A small project that would prove a skill you have not used yet. 201 new, 200 when you
    already have a brief for this skill."""
    brief, made = await briefs.create(request.app.state.pool, who, body.skill)
    response.status_code = 201 if made else 200
    return brief


@router.patch("/{brief_id}", operation_id="updateProjectBrief")
async def update_brief(
    brief_id: UUID,
    body: BriefPatch,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch = None,
) -> BriefOut:
    """Planned or in progress. An older If-Match gives 409; a done brief stays done (409)."""
    changed = await briefs.update(
        request.app.state.pool, who, brief_id, body, wanted_version(if_match)
    )
    response.headers["ETag"] = f'"{changed.version}"'
    return changed


@router.post("/{brief_id}/done", operation_id="finishProjectBrief")
async def finish_brief(
    brief_id: UUID, body: BriefDoneIn, request: Request, who: Writer
) -> BriefOut:
    """Your result becomes a DRAFT story about the skill; it counts once you confirm it."""
    return await briefs.done(request.app.state.pool, request.app.state.kek, who, brief_id, body)


@router.delete("/{brief_id}", operation_id="deleteProjectBrief", status_code=204)
async def delete_brief(brief_id: UUID, request: Request, who: Writer) -> Response:
    """Remove a plan you no longer want. A story its result became stays on your bank."""
    await briefs.delete(request.app.state.pool, who, brief_id)
    return Response(status_code=204)


rubric_router = APIRouter(
    tags=["jobs"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}},
)


@rubric_router.get("/api/v1/jobs/{job_id}/rubric", operation_id="getJobRubric")
async def get_job_rubric(job_id: UUID, request: Request, who: Reader) -> JobRubricOut:
    """What this job asks for, with the posting's words, and what recruiters check for your
    target role; each with your proof from the evidence bank. Rules only, no AI."""
    return await rubric.job_rubric(request.app.state.pool, request.app.state.kek, who, job_id)


@rubric_router.post("/api/v1/jobs/{job_id}/gaps/actions", operation_id="actOnGap", status_code=201)
async def act_on_gap(
    job_id: UUID, body: GapActionIn, request: Request, who: Writer
) -> GapActionOut:
    """Say "learn later" or "not for me" about one priority of this job. Kept in your own
    append-only log; nothing is written to your resume or evidence."""
    return await gaps.act(request.app.state.pool, who, job_id, body)


@rubric_router.get("/api/v1/jobs/{job_id}/gaps/actions", operation_id="listGapActions")
async def list_gap_actions(job_id: UUID, request: Request, who: Reader) -> GapActionListOut:
    """Your newest choice per priority of this job."""
    return await gaps.choices(request.app.state.pool, who, job_id)


@rubric_router.get("/api/v1/gaps/top", operation_id="getTopGaps")
async def get_top_gaps(request: Request, who: Reader) -> TopGapsOut:
    """The must-haves most of your saved and applied jobs ask for that you cannot prove yet."""
    return await gaps.top(request.app.state.pool, request.app.state.kek, who)
