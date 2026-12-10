from pydantic import BaseModel, Field

from careeros_api.jobs.schemas import JobCard


class BridgeJob(BaseModel):
    job: JobCard
    why: str = Field(description="One plain line: why this job passed every gate")


class BridgeWorkOut(BaseModel):
    items: list[BridgeJob] = Field(description="Newest first, at most 50")
    work_status_set: bool = Field(
        description="False: nothing shows until the person adds their own work status"
    )
    note: str = Field(description="Based on what the person told us; not legal advice")
