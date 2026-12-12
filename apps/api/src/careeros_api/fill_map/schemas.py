import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from careeros_api.profile.answers import KEYS, YEARS_PREFIX

FillMapAts = Literal["greenhouse", "lever", "workday"]

# The fill profile keys of packages/fill-core/src/profile.ts (ProfileKey).
PROFILE_KEYS = frozenset(
    {
        "email",
        "phone",
        "firstName",
        "lastName",
        "fullName",
        "linkedin",
        "github",
        "website",
        "city",
        "state",
        "country",
        "yearsOfExperience",
        "currentTitle",
        "currentCompany",
        "payExpectation",
        "coverLetter",
        "resume",
    }
)
_LEARNED = re.compile(r"^q_[0-9a-f]{16}$")
_YEARS = re.compile(rf"^{YEARS_PREFIX}[a-z0-9_]{{1,40}}$")


def known_key(key: str) -> bool:
    """Only key names pass; an answer ("Ravi Kumar", an email) never does."""
    return key in PROFILE_KEYS or key in KEYS or bool(_LEARNED.match(key) or _YEARS.match(key))


class FillMapConfirmIn(BaseModel):
    """This form question takes this answer KEY (never the answer itself)."""

    model_config = ConfigDict(extra="forbid")
    ats: FillMapAts
    field_path: Annotated[str, StringConstraints(max_length=200)]
    question_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}$")]
    answer_key: str = Field(
        description="A fill profile key (firstName), an answer-bank key (notice_period,"
        " years_with_python) or a learned key (q_ and 16 hex); never an answer"
    )

    @field_validator("answer_key")
    @classmethod
    def _a_key_never_an_answer(cls, key: str) -> str:
        if not known_key(key):
            raise ValueError("not a known answer key")
        return key


class FillMapItem(BaseModel):
    field_path: str
    question_hash: str
    answer_key: str
    source: Literal["you", "people"] = Field(
        description="you: your own confirmation; people: 10 or more people confirmed it"
    )


class FillMapOut(BaseModel):
    items: list[FillMapItem]


DISCLOSURE = (
    "Help others fill forms: share which saved-answer KEY fits a form question (never your"
    " answers; counted only when 10+ people agree)"
)


class FillMapSharingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    share: bool


class FillMapSharingOut(BaseModel):
    share: bool = Field(description="On unless the person turned it off")
    disclosure: str = Field(description="Shown next to the switch, word for word")


FillSwitch = Literal["fill", "ask", "never"]


class FillSwitchesIn(BaseModel):
    """CO-PROF-07: the person's choice per fill profile field. Fields not named mean "fill"."""

    model_config = ConfigDict(extra="forbid")
    switches: dict[str, FillSwitch] = Field(max_length=len(PROFILE_KEYS))

    @field_validator("switches")
    @classmethod
    def only_profile_keys(cls, switches: dict[str, FillSwitch]) -> dict[str, FillSwitch]:
        unknown = sorted(set(switches) - PROFILE_KEYS)
        if unknown:
            raise ValueError(f"not a fill profile field: {', '.join(unknown)}")
        return switches


class FillSwitchesOut(BaseModel):
    switches: dict[str, FillSwitch] = Field(
        description="Per profile field: fill, ask (decide on the page) or never. Missing = fill"
    )
