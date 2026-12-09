from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.jobs.schemas import EmploymentType, Level, PostedWithin, TaxTerm, Workplace

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Frequency = Literal["daily", "weekly"]


class SearchFilters(BaseModel):
    """The same filters as GET /jobs/search, so a saved search runs exactly like a typed one."""

    model_config = ConfigDict(extra="forbid")
    q: Annotated[str | None, Field(max_length=200)] = None
    location: Annotated[str | None, Field(max_length=100)] = None
    workplace: Annotated[list[Workplace], Field(max_length=3)] = []
    employment_type: Annotated[list[EmploymentType], Field(max_length=6)] = []
    tax_terms: Annotated[list[TaxTerm], Field(max_length=6)] = []
    level: Annotated[list[Level], Field(max_length=12)] = []
    posted_within: PostedWithin | None = None


class SavedSearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    filters: SearchFilters
    frequency: Frequency = "daily"
    notify: bool = False
    fast_lane: bool = False


class SavedSearchPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    filters: SearchFilters | None = None
    frequency: Frequency | None = None
    notify: bool | None = None
    fast_lane: bool | None = None


class SavedSearchOut(BaseModel):
    id: UUID
    name: str
    filters: SearchFilters
    frequency: Frequency
    notify: bool
    fast_lane: bool
    created_at: datetime
