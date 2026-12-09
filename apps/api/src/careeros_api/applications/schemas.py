from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

# The job's workplace values; jobs imports this module, so it cannot import them back.
JobWorkplace = Literal["remote", "hybrid", "onsite"]
ApplicationStage = Literal[
    "saved",
    "applied",
    "submitted_by_vendor",
    "screening",
    "assessment",
    "interview",
    "offer",
    "negotiating",
    "accepted",
    "rejected",
    "withdrawn",
    "ghosted",
]


class ApplicationCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID


class ApplicationUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: ApplicationStage


class ApplicationJobOut(BaseModel):
    id: UUID
    title: str
    company_name: str | None
    workplace: JobWorkplace | None


class ApplicationOut(BaseModel):
    id: UUID
    stage: ApplicationStage
    stage_changed_at: datetime
    applied_at: datetime | None
    created_at: datetime
    version: int
    tags: list[str]
    archived_at: datetime | None
    job: ApplicationJobOut


class ApplicationListOut(BaseModel):
    items: list[ApplicationOut]
    next_cursor: str | None


class MyApplication(BaseModel):
    """What a job card shows when the user already saved or applied to the job."""

    id: UUID
    stage: ApplicationStage


MAX_TAGS = 20
MAX_BULK = 100
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
ListSort = Literal["changed_desc", "changed_asc"]


@dataclass(frozen=True)
class ListFilters:
    stages: tuple[str, ...] = ()
    tag: str | None = None
    archived: bool = False
    sort: ListSort = "changed_desc"


BulkAction = Literal["set_stage", "add_tag", "remove_tag", "archive", "unarchive"]


class BulkItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    version: int = Field(ge=1, description="The version you loaded; an older one gives conflict")


class BulkUpdateIn(BaseModel):
    """One action on up to 100 applications. set_stage needs `stage`; add_tag and remove_tag
    need `tag`; archive and unarchive need neither."""

    model_config = ConfigDict(extra="forbid")
    action: BulkAction
    stage: ApplicationStage | None = None
    tag: Tag | None = None
    items: list[BulkItem] = Field(min_length=1, max_length=MAX_BULK)

    @model_validator(mode="after")
    def _needs_its_value(self) -> Self:
        if (self.action == "set_stage") != (self.stage is not None):
            raise ValueError("set_stage, and only set_stage, takes a stage")
        if (self.action in ("add_tag", "remove_tag")) != (self.tag is not None):
            raise ValueError("add_tag and remove_tag, and only they, take a tag")
        return self


class BulkResult(BaseModel):
    """changed; unchanged (it already was so); conflict (your version is old: reload);
    not_found; too_many_tags (it has 20 tags already). `application` is the row after a change
    or when unchanged, else null."""

    id: UUID
    outcome: Literal["changed", "unchanged", "conflict", "not_found", "too_many_tags"]
    application: ApplicationOut | None


class BulkUpdateOut(BaseModel):
    results: list[BulkResult]


class ViewSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tab: Literal["active", "closed", "interviews"] = "active"
    layout: Literal["table", "board"] = "table"
    tag: Tag | None = None
    archived: bool = False
    sort: ListSort = "changed_desc"
    columns: list[Literal["company", "stage", "changed", "interviews", "tags"]] = Field(
        default=["company", "stage", "changed", "interviews", "tags"], max_length=5
    )


class ApplicationViewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    settings: ViewSettings


class ApplicationViewOut(BaseModel):
    id: UUID
    name: str
    settings: ViewSettings
    updated_at: datetime
