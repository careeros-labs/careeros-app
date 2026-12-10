from pydantic import BaseModel, Field


class PathCount(BaseModel):
    path: str
    stories: int = Field(description="Your confirmed stories that use this path's words")
    jobs: int = Field(description="Your open tracked jobs that use this path's words")


class Source(BaseModel):
    name: str
    url: str


class CareerPathsOut(BaseModel):
    paths: list[PathCount] = Field(description="Paths with a story first, then by jobs")
    best: str | None = Field(
        description="The first path, only when a story and a job both point there"
    )
    sources: list[Source] = Field(description="National pay and growth data, linked, never fetched")
