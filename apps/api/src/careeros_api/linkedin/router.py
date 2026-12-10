"""LinkedIn vs resume: POST /api/v1/linkedin-check. Rules only; the pasted text is not stored."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.identity import Principal, signed_in_write
from careeros_api.linkedin import check
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ErrorOut
from careeros_api.profile import default_preferences
from careeros_api.profile import service as profile

NOTE = (
    "Rules only, no AI: dated job lines are compared by employer. Nothing you paste is stored. "
    "Advice only: change your resume or LinkedIn yourself."
)

router = APIRouter(
    prefix="/api/v1/linkedin-check",
    tags=["profile"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)


class LinkedInIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(min_length=1, max_length=20000)] = Field(
        description="Your LinkedIn About and Experience text, pasted; never stored"
    )


class LinkedInCheckOut(BaseModel):
    mismatches: list[str]
    linkedin_roles: int = Field(description="Jobs read from the pasted text")
    resume_roles: int = Field(description="Jobs read from your newest resume")
    note: str


@router.post("", operation_id="checkLinkedIn")
async def check_linkedin(
    body: LinkedInIn, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> LinkedInCheckOut:
    """Compare pasted LinkedIn text with your newest resume and profile skills: different titles
    or dates, and employers or skills on only one side. A POST only because the text can be long."""
    pool, kek = request.app.state.pool, request.app.state.kek
    today = datetime.now(UTC).date()
    resumes = await profile.list_resumes(pool, who)
    newest = max(resumes, key=lambda r: r.created_at, default=None)
    resume = ""
    if newest is not None:
        lines = await profile.resume_lines(pool, kek, who, newest.id)
        resume = "\n".join(line.text for line in lines.lines)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        prefs = await default_preferences(conn, kek, who.workspace_id) or {}
    skills = [s for s in prefs.get("skills") or [] if isinstance(s, str)]
    return LinkedInCheckOut(
        mismatches=check.compare(body.text, resume, skills, today) if resume else [],
        linkedin_roles=len(check.linkedin_roles(body.text, today)),
        resume_roles=len(check.resume_roles(resume, today)),
        note=NOTE,
    )
