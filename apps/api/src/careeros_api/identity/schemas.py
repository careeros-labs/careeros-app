from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

EmailText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]


class EmailStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailText


class EmailVerifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[str, StringConstraints(min_length=20, max_length=200)]


class MeOut(BaseModel):
    id: UUID
    email: str
    name: str | None
    role: str
    workspace_id: UUID
    # Feature switches for the web app; a missing name means off.
    flags: dict[str, bool]
