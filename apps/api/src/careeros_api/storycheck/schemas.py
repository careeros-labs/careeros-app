from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

StoryCheckField = Literal["rate", "tax_term", "client", "duration", "start", "availability"]
StoryCheckSource = Literal["vendor_mail", "rtr", "submit_card", "offer", "contract"]
StoryCheckLevel = Literal["differs", "missing"]


class StoryCheckValue(BaseModel):
    source: StoryCheckSource
    vendor: str | None = Field(description="Who sent or holds this paper, when it names one")
    value: str = Field(description="The value read, written one way: $70/hr, C2C, 6 months")
    quote: str = Field(
        description="The paper's own words, unchanged; for a value the person typed into a form,"
        " the form field and its value (Rate per hour: 65.00)"
    )
    at: datetime | None = Field(description="When the mail came, the RTR was signed, ...")


class StoryCheckDifference(BaseModel):
    field: StoryCheckField
    level: StoryCheckLevel = Field(
        description="differs: two papers disagree; missing: some papers do not say it"
    )
    values: list[StoryCheckValue] = Field(description="Only values a paper really states")
    missing_in: list[StoryCheckSource] = Field(description="Papers that do not state it")
    different_tax_terms: bool = Field(
        default=False, description="A rate on papers with different tax terms"
    )


class StoryCheckOut(BaseModel):
    """A warning only, never a block: the person decides."""

    application_id: UUID
    all_consistent: bool = Field(description="No two papers disagree (gaps do not count)")
    differences: list[StoryCheckDifference]
    sources_read: list[StoryCheckSource] = Field(description="Each kind of paper read, once")
    fields_compared: list[StoryCheckField] = Field(
        description="Fields stated on two or more papers, so really compared"
    )
    not_checked: list[StoryCheckField] = Field(
        description="Fields CareerOS keeps no value for yet, so they are never compared"
    )
