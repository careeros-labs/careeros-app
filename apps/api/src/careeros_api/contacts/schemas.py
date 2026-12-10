from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from careeros_api.applications import ApplicationJobOut
from careeros_api.profile import Phone

# Who the person is to the user; the book's role chip, plus the vendor rep of contract searches.
PersonRole = Literal[
    "recruiter", "vendor_rep", "hiring_manager", "referral", "interviewer", "other"
]
# Where the details came from: typed by the user, or their own LinkedIn data export.
PersonSource = Literal["manual", "linkedin_export"]
ImportStatus = Literal["new", "existing", "bad"]

# Ported from careeros network/desk.py (LIMITS and EMAIL): the same lengths and email shape.
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Company = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=254, pattern=r'^[^@\s<>"]+@[^@\s<>"]+\.[^@\s<>"]+$'
    ),
]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
# Checked in the service: public http(s) on linkedin.com only.
Link = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Tags = Annotated[list[Annotated[str, StringConstraints(max_length=40)]], Field(max_length=10)]
ApplicationIds = Annotated[list[UUID], Field(max_length=50)]


class _Form(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_none(cls, value: object) -> object:
        """An emptied form box means "not set", not a 422."""
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("tags", mode="before", check_fields=False)
    @classmethod
    def clean_tags(cls, value: object) -> object:
        """Trimmed, blanks dropped, and the same tag in another case kept once."""
        if not isinstance(value, list):
            return value
        seen: dict[str, str] = {}
        for tag in value:
            text = tag.strip() if isinstance(tag, str) else tag
            if text and isinstance(text, str):
                seen.setdefault(text.casefold(), text)
        return list(seen.values())


class PersonIn(_Form):
    """application_ids: the workspace's own applications this person is about."""

    name: Name
    role: PersonRole
    company: Company | None = None
    title: Title | None = None
    email: Email | None = None
    phone: Phone | None = None
    linkedin_url: Link | None = None
    notes: Notes | None = None
    tags: Tags = []
    last_contacted_on: date | None = None
    application_ids: ApplicationIds = []


class PersonUpdateIn(_Form):
    """Only the fields sent change; null clears an optional field. name and role cannot be null.
    application_ids, when sent, replaces the whole set of linked applications."""

    name: Name | None = None
    role: PersonRole | None = None
    company: Company | None = None
    title: Title | None = None
    email: Email | None = None
    phone: Phone | None = None
    linkedin_url: Link | None = None
    notes: Notes | None = None
    tags: Tags | None = None
    last_contacted_on: date | None = None
    application_ids: ApplicationIds | None = None


REQUIRED = ("name", "role", "tags", "application_ids")
# Personal data about someone else: stored only sealed (see the migration).
PRIVATE = ("name", "company", "title", "email", "phone", "linkedin_url", "notes", "tags")


class LinkedApplication(BaseModel):
    application_id: UUID
    job: ApplicationJobOut


class PersonOut(BaseModel):
    id: UUID
    name: str
    role: PersonRole
    company: str | None
    title: str | None
    email: str | None
    phone: str | None
    linkedin_url: str | None
    notes: str | None
    tags: list[str]
    last_contacted_on: date | None
    source: PersonSource
    applications: list[LinkedApplication]
    created_at: datetime
    updated_at: datetime
    version: int


class PersonListOut(BaseModel):
    items: list[PersonOut]
    next_cursor: str | None


class ImportRowOut(BaseModel):
    """One connection of the file. existing = already a contact (same LinkedIn page or email) or
    earlier in the same file; bad = cannot be imported, `reason` says why."""

    line: int
    status: ImportStatus
    name: str
    company: str | None
    title: str | None
    email: str | None
    linkedin_url: str | None
    reason: str | None


class ImportCounts(BaseModel):
    new: int
    existing: int
    bad: int


class ImportPreviewOut(BaseModel):
    """has_contact_columns false: an export without email, company and position (made from
    20 Dec 2026)."""

    rows: list[ImportRowOut]
    counts: ImportCounts
    has_contact_columns: bool


class ImportResultOut(BaseModel):
    created: int
    existing: int
    bad: int
