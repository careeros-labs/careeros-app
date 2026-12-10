from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

PostingChangeField = Literal["pay", "workplace", "tax_terms", "status"]


class PostingChangeOut(BaseModel):
    field: PostingChangeField
    before: str | None = Field(description="Short value when you applied; null: not stated")
    after: str | None = Field(description="Short value now; null: not stated")
    before_quote: str | None = Field(description="The posting's own sentence when you applied")
    after_quote: str | None = Field(description="The posting's own sentence now")


class PostingChangesOut(BaseModel):
    has_copy: bool = Field(description="False: no posting copy from when you applied")
    applied_at: datetime | None
    checked_at: datetime | None = Field(
        description="When the board last showed the posting (for a closed one: last seen open)"
    )
    board_unchecked_since: datetime | None = Field(
        description="Set while the job's board is paused, or after a resume until a good read "
        "no longer lists the job: the last good read. Open or closed is then unknown and no "
        "status change is given"
    )
    changes: list[PostingChangeOut] = Field(
        description="Pay, workplace, tax terms and open/closed only; wording changes are left out"
    )
