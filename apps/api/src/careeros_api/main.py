from pathlib import Path, PurePath

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from careeros_api.security_headers import SecurityHeaders
from careeros_api.settings import get_settings

API_PREFIX = "/api/v1"


class Health(BaseModel):
    status: str
    version: str


router = APIRouter(prefix=API_PREFIX)


@router.get("/health", operation_id="getHealth", tags=["system"])
def health() -> Health:
    return Health(status="ok", version=app.version)


class WebApp(StaticFiles):
    """The built single-page web app. A page path it does not know gets index.html, so the
    browser router can show it; API paths and missing files stay a real 404."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            asked = PurePath(path)
            is_page = asked.parts[:1] not in (("api",), ("auth",)) and "." not in asked.name
            if exc.status_code != 404 or not is_page:
                raise
            return await super().get_response("index.html", scope)


def mount_web(app: FastAPI, web_dir: Path) -> None:
    # Mount after every API route, so the routes always win.
    app.mount("/", WebApp(directory=web_dir, html=True), name="web")


settings = get_settings()
# Outside dev there is no public contract or docs page (/docs and /redoc need openapi_url).
# `make gen` still works: app.openapi() builds the contract either way.
app = FastAPI(
    title="CareerOS API",
    version="0.1.0",
    openapi_url=f"{API_PREFIX}/openapi.json" if settings.env == "dev" else None,
)
app.include_router(router)
app.add_middleware(SecurityHeaders, env=settings.env, web_dir=settings.web_dir)
if settings.web_dir is not None:
    mount_web(app, settings.web_dir)
