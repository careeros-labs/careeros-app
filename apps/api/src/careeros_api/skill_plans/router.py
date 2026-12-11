from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.skill_plans import service
from careeros_api.skill_plans.schemas import Skill, SkillPlanIn, SkillPlanList, SkillPlanOut

router = APIRouter(
    prefix="/api/v1/me/skill-plans",
    tags=["skill-plans"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listSkillPlans")
async def list_skill_plans(request: Request, who: Reader) -> SkillPlanList:
    """Every skill the person answered "Learn later" or "Not for me" on, A to Z."""
    return await service.list_plans(request.app.state.pool, who)


@router.put("/{skill}", operation_id="putSkillPlan")
async def put_skill_plan(
    skill: Skill, body: SkillPlanIn, request: Request, who: Writer
) -> SkillPlanOut:
    """Sets the answer for one skill (create or change, both 200); a null plan clears it."""
    return await service.put_plan(request.app.state.pool, who, skill, body.plan)
