from psycopg_pool import AsyncConnectionPool

from careeros_api.activity import record
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.skill_plans import repo
from careeros_api.skill_plans.schemas import SkillPlan, SkillPlanList, SkillPlanOut


def key_of(skill: str) -> str:
    """One key per skill, so "Kafka" and "kafka " are the same answer."""
    return " ".join(skill.casefold().split())


async def list_plans(pool: AsyncConnectionPool, who: Principal) -> SkillPlanList:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.rows(conn)
    return SkillPlanList(items=[SkillPlanOut(**row) for row in rows])


async def plans_by_key(pool: AsyncConnectionPool, who: Principal) -> dict[str, SkillPlan]:
    return {key_of(p.skill): p.plan for p in (await list_plans(pool, who)).items if p.plan}


async def put_plan(
    pool: AsyncConnectionPool, who: Principal, skill: str, plan: SkillPlan | None
) -> SkillPlanOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if plan is None:
            await repo.delete(conn, skill)
            out = SkillPlanOut(skill=skill, plan=None, updated_at=None)
        else:
            row = await repo.upsert(conn, skill, plan)
            if row is None:  # RLS let nothing through: the person has no workspace row
                raise NotFoundError
            out = SkillPlanOut(**row)
        # The answer is an action on the gap report (plan/map.md CO-EVAL-06), logged in the same tx.
        await record(conn, "gap.action", data={"skill": skill, "plan": plan})
    return out
