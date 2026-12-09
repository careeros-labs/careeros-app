from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

API_PREFIX = "/api/v1"


class Health(BaseModel):
    status: str
    version: str


router = APIRouter(prefix=API_PREFIX)


@router.get("/health", operation_id="getHealth", tags=["system"])
def health() -> Health:
    return Health(status="ok", version=app.version)


app = FastAPI(title="CareerOS API", version="0.1.0", openapi_url=f"{API_PREFIX}/openapi.json")
app.include_router(router)
