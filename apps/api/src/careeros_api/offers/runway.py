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
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

APPLY_PER_WEEK = 5  # a starting suggestion, said so in the step text


@dataclass(frozen=True)
class _Rule:
    key: str
    first: int  # the step is for the weeks_left from `first` down to `last`
    last: int
    title: str
    why: str
    path: str


_RULES = (
    _Rule(
        "tell_vendor",
        8,
        6,
        "Tell your vendor you are looking",
        "Vendors hear about new roles first, and an early word costs you nothing.",
        "/network",
    ),
    _Rule(
        "update_resume",
        8,
        6,
        "Update your resume with this contract",
        "Fresh work on the resume is ready the day a good role appears.",
        "/me",
    ),
    _Rule(
        "saved_searches",
        8,
        6,
        "Set saved searches for your next role",
        "New matching jobs then collect for you without a daily hunt.",
        "/saved-searches",
    ),
    _Rule(
        "warm_contacts",
        6,
        4,
        "Write to people who helped you before",
        "Vendors and clients who know your work answer fastest.",
        "/money?tab=contracts",
    ),
    _Rule(
        "apply_weekly",
        6,
        4,
        f"Apply to about {APPLY_PER_WEEK} matching jobs this week",
        "A steady few each week beats a rush at the end (the number is an estimate).",
        "/jobs",
    ),
    _Rule(
        "interviews",
        4,
        2,
        "Keep interviews moving",
        "Rounds take weeks to set up; answer each message the same day.",
        "/applications",
    ),
    _Rule(
        "rtr_care",
        4,
        2,
        "Check your right-to-represent notices",
        "Know which vendor may submit you where, so two vendors do not clash.",
        "/inbox",
    ),
    _Rule(
        "bridge_work",
        1,
        0,
        "Look at short bridge work",
        "A short gig can cover the gap while a longer contract is signed.",
        "/jobs",
    ),
)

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
    estimates: list[str] = Field(description="Keys of steps whose number is an estimate")
    note: str | None = Field(description="Shown when there is no plan, in plain words")


def plan(contract_id: UUID, end: date | None, status: str, today: date) -> RunwayOut:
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
            key=r.key, title=r.title, why=r.why, path=r.path, from_weeks=r.first,
            to_weeks=r.last,
            when="later" if weeks > r.first else "earlier" if weeks < r.last else "now",
        )
        for r in _RULES
    ]  # fmt: skip
    return RunwayOut(
        contract_id=contract_id, state="running", end_date=end, weeks_left=weeks,
        days_left=days, this_week_steps=sum(s.when == "now" for s in steps), steps=steps,
        estimates=["apply_weekly"], note=None,
    )  # fmt: skip


async def runway(pool: AsyncConnectionPool, who: Principal, contract_id: UUID) -> RunwayOut:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT end_date, status FROM contracts"
            " WHERE workspace_id = %s AND id = %s AND user_id = %s",
            (who.workspace_id, contract_id, who.user_id),
        )
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError
    return plan(contract_id, row["end_date"], row["status"], datetime.now(UTC).date())
