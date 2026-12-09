import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from careeros_api.applications.router import router as applications_router
from careeros_api.identity.oauth_router import router as oauth_router
from careeros_api.identity.router import router as identity_router
from careeros_api.jobs.router import router as jobs_router
from careeros_api.jobs.saved.router import router as saved_searches_router
from careeros_api.network.router import router as vendors_router
from careeros_api.offers.invoice_router import router as invoices_router
from careeros_api.offers.router import contracts_router, offers_router, reminders_router
from careeros_api.offers.router import router as rates_router
from careeros_api.offers.timesheet_router import router as timesheets_router
from careeros_api.platform import crypto, errors
from careeros_api.platform.db import make_pool
from careeros_api.platform.logs import drop_query_strings
from careeros_api.platform.mail import Mailer, mailer_for
from careeros_api.profile.router import router as profile_router
from careeros_api.rtr.router import router as rtr_router
from careeros_api.settings import Settings, get_settings
from careeros_api.sources.router import router as sources_router
from careeros_api.tailor.router import router as tailor_router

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
    app.include_router(jobs_router)
    app.include_router(saved_searches_router)
    app.include_router(applications_router)
    app.include_router(profile_router)
    app.include_router(tailor_router)
    app.include_router(sources_router)
    app.include_router(rtr_router)
    app.include_router(vendors_router)
    app.include_router(rates_router)
    app.include_router(offers_router)
    app.include_router(contracts_router)
    app.include_router(reminders_router)
    app.include_router(invoices_router)
    app.include_router(timesheets_router)
    return app


app = create_app()
