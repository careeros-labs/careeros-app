from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TrustLevel = Literal["known", "unknown", "risky"]
TrustSign = Literal["warning", "good", "fact"]
TrustCode = Literal[
    "young_domain",
    "old_domain",
    "domain_age_unknown",
    "scam_signs",
    "sender_warnings",
    "rtrs",
    "answers",
]
ScreenAnswer = Literal["yes", "no", "later"]


class TrustReason(BaseModel):
    code: TrustCode
    sign: TrustSign
    text: str = Field(description='Plain words, e.g. "domain 3 weeks old"')


class VendorTrust(BaseModel):
    """Signs for and against a vendor from facts CareerOS already has. A warning, never a block:
    risky = at least one warning; known = no warning and you have worked with them; else
    unknown."""

    level: TrustLevel
    summary: str = Field(
        description='One line to show, e.g. "Trust: risky — domain 3 weeks old; 2 scam-shield'
        ' warnings"'
    )
    reasons: list[TrustReason] = Field(description="Warnings first, then good signs, then facts")
    domain: str | None = Field(
        description="The vendor's mail domain, when your job mail shows one; its age is checked"
    )
    registered_on: date | None = Field(description="From public RDAP; null when unknown")
    said_yes_on: date | None = Field(
        default=None, description="The day you answered Yes on the screener card; null if never"
    )


class VendorScreenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: ScreenAnswer = Field(description="Work with this vendor? Yes, No (mute) or Later")


class VendorScreenOut(BaseModel):
    """The person's answer for one vendor's mail domain. No keeps the mail; it only hides it."""

    vendor_key: str = Field(description='The vendor\'s mail domain, e.g. "apexsystems.example"')
    answer: ScreenAnswer
    answered_at: datetime
    muted_until: datetime | None = Field(description="No: 90 days after the answer; else null")
    ask_again_at: datetime | None = Field(description="Later: 7 days after the answer; else null")


class MailScreenerOut(BaseModel):
    """What the mail's screener card needs."""

    vendor_key: str | None = Field(
        description="The vendor's mail domain to send with the answer; null for free mail"
    )
    ask: bool = Field(description="Show the card: unknown vendor, no answer yet (or Later is due)")
    answer: ScreenAnswer | None = Field(description="The current answer, so the card can reopen")
    muted_until: datetime | None
