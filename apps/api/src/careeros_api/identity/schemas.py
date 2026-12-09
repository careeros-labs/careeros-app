from datetime import datetime
from typing import Annotated, Literal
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


NoticeVersion = Annotated[str, StringConstraints(min_length=1, max_length=100)]


class AcceptanceIn(BaseModel):
    """Sign-up answers: only a person who says they are 18 or older may go on."""

    model_config = ConfigDict(extra="forbid")
    is_18_or_older: Literal[True]
    terms_version: NoticeVersion
    privacy_version: NoticeVersion


class MeOut(BaseModel):
    id: UUID
    email: str
    name: str | None
    role: str
    workspace_id: UUID
    # Feature switches for the web app; a missing name means off.
    flags: dict[str, bool]
    # True until the person accepts the current terms and privacy notice; most routes answer 403
    # acceptance_required until then.
    needs_acceptance: bool


class SessionOut(BaseModel):
    """One signed-in browser. `device` is a short name such as "Chrome on Mac"."""

    id: str
    device: str
    created_at: datetime
    last_seen_at: datetime
    # True for the session this request came from.
    current: bool


class ExtensionGrantOut(BaseModel):
    """One sign-in of the browser extension."""

    id: UUID
    client_id: str
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime


class SignedInOut(BaseModel):
    sessions: list[SessionOut]
    extensions: list[ExtensionGrantOut]
