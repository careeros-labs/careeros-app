import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from careeros_api.applications.router import router as applications_router
from careeros_api.identity.oauth_router import router as oauth_router
from careeros_api.identity.router import router as identity_router
from careeros_api.insights.router import router as insights_router
from careeros_api.interviews.router import router as interviews_router
from careeros_api.jobs.router import router as jobs_router
from careeros_api.jobs.saved.router import router as saved_searches_router
from careeros_api.platform import crypto, errors
from careeros_api.platform.db import make_pool
from careeros_api.platform.logs import drop_query_strings
from careeros_api.platform.mail import Mailer, mailer_for
from careeros_api.profile.router import router as profile_router
from careeros_api.settings import Settings, get_settings
from careeros_api.sources.router import router as sources_router
from careeros_api.tailor.router import router as tailor_router
from careeros_api.today.router import router as today_router

log = logging.getLogger(__name__)
API_PREFIX = "/api/v1"
VERSION = "0.1.0"


class Health(BaseModel):
    status: str
    version: str


router = APIRouter(prefix=API_PREFIX)


@router.get("/health", operation_id="getHealth", tags=["system"])
def health() -> Health:
    return Health(status="ok", version=VERSION)


def create_app(settings: Settings | None = None, mailer: Mailer | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        if settings.secret_key is None and settings.env != "dev":
            raise RuntimeError("CAREEROS_SECRET_KEY must be set outside dev.")
        if settings.secret_key is None:
            log.warning(
                "CAREEROS_SECRET_KEY is not set: a random key is used, so sign-in cookies stop"
                " working at every restart. Set it in apps/api/.env."
            )
        app.state.secret = (
            settings.secret_key.get_secret_value().encode()
            if settings.secret_key
            else secrets.token_bytes(32)
        )
        app.state.kek = crypto.load_kek(settings)
        app.state.mailer = mailer or mailer_for(settings)
        app.state.pool = make_pool(settings.database_url)
        await app.state.pool.open()
        try:
            await crypto.check_kek(app.state.pool, app.state.kek)
            yield
        finally:
            await app.state.pool.close()

    app = FastAPI(
        title="CareerOS API",
        version=VERSION,
        openapi_url=f"{API_PREFIX}/openapi.json",
        lifespan=lifespan,
    )
    errors.install(app)
    drop_query_strings()
    app.include_router(router)
    app.include_router(identity_router)
    app.include_router(oauth_router)
    app.include_router(jobs_router, responses=errors.COUNTED)
    app.include_router(saved_searches_router)  # 429 per route: it also has the public unsubscribe
    app.include_router(applications_router, responses=errors.COUNTED)
    app.include_router(interviews_router, responses=errors.COUNTED)
    app.include_router(profile_router, responses=errors.COUNTED)
    app.include_router(tailor_router, responses=errors.COUNTED)
    app.include_router(sources_router, responses=errors.COUNTED)
    app.include_router(insights_router, responses=errors.COUNTED)
    app.include_router(today_router, responses=errors.COUNTED)
    return app


app = create_app()
