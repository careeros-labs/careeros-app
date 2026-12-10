from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

WatchKind = Literal["company", "skill"]


def _one_space(text: str) -> str:
    return " ".join(text.split())


class WatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: WatchKind
    value: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
        AfterValidator(_one_space),
    ]


class WatchOut(BaseModel):
    id: UUID
    kind: WatchKind
    value: str
    created_at: datetime


class WatchListOut(BaseModel):
    items: list[WatchOut]
