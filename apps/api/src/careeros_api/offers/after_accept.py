"""CO-OFR-08: after Accept, what CareerOS OFFERS next. A read only: it pauses nothing, moves
nothing and sends nothing. The person pauses autopilot with its own call and reads each withdrawal
note draft, edits it and sends it themselves."""

from datetime import UTC, date, datetime
from typing import Any, Literal
from uuid import UUID

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from careeros_api.autopilot import service as autopilot
from careeros_api.identity import Principal
from careeros_api.notify.messages import render
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

# Still in play: a person who only saved a job never applied, so there is nothing to withdraw.
_OPEN = (
    "applied",
    "submitted_by_vendor",
    "screening",
    "assessment",
    "interview",
    "offer",
    "negotiating",
)
MAX_DRAFTS = 50


class AutopilotOfferOut(BaseModel):
    paused: bool = Field(description="Autopilot is already paused")
    suggested_until: date | None = Field(
        description="The offer's start date when it is today or later, else null (a past or"
        " empty date would END a pause, so the person picks one)"
    )
    pause_path: Literal["/api/v1/autopilot/pause"] = Field(
        description="POST here with the date, only when the person agrees"
    )


class WithdrawalDraftOut(BaseModel):
    application_id: UUID
    job_title: str
    company: str | None
    stage: str
    subject: str
    body: str = Field(description="A draft to read and edit. CareerOS never sends it")


class AfterAcceptOut(BaseModel):
    autopilot: AutopilotOfferOut
    withdrawals: list[WithdrawalDraftOut] = Field(
        description="One draft per other open application, newest first, at most 50"
    )


_OFFER = (
    "SELECT o.application_id, o.start_date FROM offers o JOIN contracts c"
    " ON c.offer_id = o.id AND c.workspace_id = o.workspace_id"
    " WHERE o.workspace_id = %s AND o.id = %s AND o.user_id = %s"
)
_OTHERS = (
    "SELECT a.id, a.stage, j.title, coalesce(c.name, f.facts->'company_as_given'->>'value')"
    " AS company FROM applications a JOIN jobs j ON j.id = a.job_id"
    " LEFT JOIN companies c ON c.id = j.company_id LEFT JOIN job_facts f ON f.job_id = j.id"
    " WHERE a.workspace_id = %s AND a.user_id = %s AND a.stage = ANY(%s)"
    " AND a.id IS DISTINCT FROM %s ORDER BY a.created_at DESC, a.id LIMIT %s"
)


def _draft(row: dict[str, Any]) -> WithdrawalDraftOut:
    note = render(
        "WITHDRAWAL_NOTE_DRAFT", job_title=row["title"], company=row["company"] or "your company"
    )
    return WithdrawalDraftOut(
        application_id=row["id"],
        job_title=row["title"],
        company=row["company"],
        stage=row["stage"],
        subject=note.subject,
        body=note.body,
    )


async def after_accept(pool: AsyncConnectionPool, who: Principal, offer_id: UUID) -> AfterAcceptOut:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(_OFFER, (who.workspace_id, offer_id, who.user_id))
        offer = await cur.fetchone()
        if offer is None:
            raise NotFoundError
        await cur.execute(
            _OTHERS,
            (who.workspace_id, who.user_id, list(_OPEN), offer["application_id"], MAX_DRAFTS),
        )
        others = await cur.fetchall()
    settings = await autopilot.get_settings(pool, who)
    start = offer["start_date"]
    return AfterAcceptOut(
        autopilot=AutopilotOfferOut(
            paused=settings.paused,
            suggested_until=start if start and start >= datetime.now(UTC).date() else None,
            pause_path="/api/v1/autopilot/pause",
        ),
        withdrawals=[_draft(row) for row in others],
    )
