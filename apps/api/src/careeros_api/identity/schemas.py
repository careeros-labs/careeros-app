from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from careeros_api.platform.clock import TimeZone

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
    # The person's IANA time zone, such as America/Chicago; null until they set one (days then
    # count in UTC).
    timezone: str | None
    # CO-FND-13: how numbers and money are written for the person, and the currency they think in.
    # Plain strings here, so a value added later never breaks an older app.
    locale: str
    currency: str


# The values the web can format today; the database keeps only their shape.
Locale = Literal["en-US", "en-IN", "en-CA", "en-GB"]
Currency = Literal["USD", "INR", "CAD", "GBP", "EUR"]


class MeUpdateIn(BaseModel):
    """Leave a field out to keep it; send at least one. timezone: null clears it. locale and
    currency (CO-FND-13): null is refused."""

    model_config = ConfigDict(extra="forbid")
    timezone: TimeZone | None = None
    locale: Locale | None = None
    currency: Currency | None = None

    @field_validator("locale", "currency", mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("leave the field out to keep it")
        return value

    @model_validator(mode="after")
    def _something(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("send at least one of timezone, locale and currency")
        return self


class AuthOptionsOut(BaseModel):
    """Which sign-in ways this server offers, for the sign-in page (no sign-in needed)."""

    google: bool


# CO-UX-02: the welcome steps in their order (the web's /welcome?step=1..7).
ONBOARDING_STEPS = ("path", "work_status", "titles", "places", "jobs_and_pay", "skills", "matches")
OnboardingStep = Literal[
    "path", "work_status", "titles", "places", "jobs_and_pay", "skills", "matches"
]


class OnboardingOut(BaseModel):
    """The welcome steps this person has done, in the steps' order, so they can stop and come back.
    Values: path, work_status, titles, places, jobs_and_pay, skills, matches."""

    steps_done: list[str]


class OnboardingIn(BaseModel):
    """Steps to add to the done list; steps already done stay done."""

    model_config = ConfigDict(extra="forbid")
    done: Annotated[list[OnboardingStep], Field(min_length=1, max_length=len(ONBOARDING_STEPS))]
