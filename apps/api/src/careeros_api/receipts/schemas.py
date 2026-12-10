from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.platform.sensitive import NoSensitive

ReceiptKind = Literal["posting", "confirmation_text", "file"]


class ReceiptTextIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000), NoSensitive
    ]
    happened_at: datetime | None = Field(default=None, description="Default: now")


class ReceiptOut(BaseModel):
    id: UUID
    kind: ReceiptKind
    content_type: str
    size_bytes: int
    automatic: bool = Field(description="The posting copy taken when the application was applied")
    happened_at: datetime
    created_at: datetime


class ReceiptMailOut(BaseModel):
    id: UUID = Field(description="Opens it in the inbox")
    subject: str
    received_at: datetime


class ReceiptListOut(BaseModel):
    items: list[ReceiptOut] = Field(description="Newest first")
    confirmation_mails: list[ReceiptMailOut] = Field(
        description="Kept confirmation mail linked to this application, newest first; gone once"
        " the mail is deleted"
    )
