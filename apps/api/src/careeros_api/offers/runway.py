"""The contract runway: how many weeks are left and a plain week-by-week plan, from fixed rules
(no AI). Read only. Marking a step done is the web page's own convenience; nothing is stored."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from careeros_api.identity import Principal
from careeros_api.plan import repo as plan_repo
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError


@dataclass(frozen=True)
class _Rule:
    key: str
    first: int  # the step is for the weeks_left from `first` down to `last`
    last: int
    title: str
    why: str
    path: str


# A suggested order, not a rule. Sourced: ask about an extension 6-8 weeks before the end (book
# research/notes/tsenta/design.md B4), and write to past vendors and clients 4-6 weeks before the
# end (book market/recruiters.md, "The user's own contract end date"). The other windows are only
# a sensible order for the same weeks; no number here is a measured fact.
_RULES = (
    _Rule(
        "extension", 8, 6, "Ask about an extension",
        "Asking early leaves time to plan if the answer is no.", "/money?tab=contracts",
    ),
    _Rule(
        "tell_vendor", 8, 6, "Tell your vendor you are looking",
        "A vendor can only help if they know you are free soon.", "/network",
    ),
    _Rule(
        "update_resume", 8, 6, "Add this contract to your resume",
        "It is easiest to write while the work is fresh.", "/me",
    ),
    _Rule(
        "saved_searches", 8, 6, "Set saved searches for your next role",
        "New matching jobs then collect for you.", "/saved-searches",
    ),
    _Rule(
        "warm_contacts", 6, 4, "Write to people who helped you before",
        "People who know your work are the quickest way to a next role.", "/money?tab=contracts",
    ),
    _Rule(
        "apply_weekly", 6, 4, "Apply to a few matching jobs this week",
        "A steady few each week is calmer than a rush at the end.", "/jobs",
    ),
    _Rule(
        "interviews", 4, 2, "Keep interviews moving",
        "Answering each message soon keeps a round from slipping.", "/applications",
    ),
    _Rule(
        "rtr_care", 4, 2, "Check which vendor may submit you where",
        "Two vendors on one job can cost you both.", "/inbox",
    ),
    _Rule(
        "bridge_work", 1, 0, "Look at short bridge work",
        "A short gig can cover the gap while a longer contract is signed.", "/jobs",
    ),
)  # fmt: skip

Mine = Literal["no_end_date", "running", "ended"]


class RunwayStepOut(BaseModel):
    key: str
    title: str
    why: str = Field(description="One plain line: why this step now")
    path: str = Field(description="The screen that does it, an in-app path")
    from_weeks: int = Field(description="The first weeks_left value this step is for")
    to_weeks: int = Field(description="The last weeks_left value this step is for")
    when: Literal["later", "now", "earlier"] = Field(
        description="now: for this week; later: not yet; earlier: its weeks have passed"
    )


class RunwayOut(BaseModel):
    contract_id: UUID
    state: Mine
    end_date: date | None
    weeks_left: int | None = Field(description="Whole weeks to the end, rounded up")
    days_left: int | None
    this_week_steps: int
    steps: list[RunwayStepOut]
    estimates: list[str] = Field(
        description="Keys of steps whose number is an estimate; none now, kept for the contract"
    )
    note: str | None = Field(description="Shown when there is no plan, in plain words")


def _title(rule: _Rule, target: int | None) -> str:
    """The number of applications is the person's own weekly plan target, never a guess."""
    if rule.key == "apply_weekly" and target:
        return f"Apply to {target} matching jobs this week (your weekly plan)"
    return rule.title


def plan(
    contract_id: UUID, end: date | None, status: str, today: date, target: int | None = None
) -> RunwayOut:
    if end is None:
        return RunwayOut(
            contract_id=contract_id, state="no_end_date", end_date=None, weeks_left=None,
            days_left=None, this_week_steps=0, steps=[], estimates=[],
            note="Add the end date of this contract and the plan will appear. Nothing is guessed.",
        )  # fmt: skip
    days = (end - today).days
    if days < 0 or status not in ("active", "extended"):
        return RunwayOut(
            contract_id=contract_id, state="ended", end_date=end, weeks_left=None,
            days_left=None, this_week_steps=0, steps=[], estimates=[],
            note="This contract is over, so there is no plan.",
        )  # fmt: skip
    weeks = -(-days // 7)
    steps = [
        RunwayStepOut(
            key=r.key, title=_title(r, target), why=r.why, path=r.path, from_weeks=r.first,
            to_weeks=r.last,
            when="later" if weeks > r.first else "earlier" if weeks < r.last else "now",
        )
        for r in _RULES
    ]  # fmt: skip
    return RunwayOut(
        contract_id=contract_id, state="running", end_date=end, weeks_left=weeks,
        days_left=days, this_week_steps=sum(s.when == "now" for s in steps), steps=steps,
        estimates=[], note=None,
    )  # fmt: skip


async def runway(pool: AsyncConnectionPool, who: Principal, contract_id: UUID) -> RunwayOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT end_date, status FROM contracts"
                " WHERE workspace_id = %s AND id = %s AND user_id = %s",
                (who.workspace_id, contract_id, who.user_id),
            )
            row = await cur.fetchone()
        mine = await plan_repo.get(conn, who.workspace_id, who.user_id)
    if row is None:
        raise NotFoundError
    target = mine["applications_target"] if mine else None
    return plan(contract_id, row["end_date"], row["status"], datetime.now(UTC).date(), target)
