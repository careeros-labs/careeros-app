import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from careeros_api.applications.router import router as applications_router
from careeros_api.identity.router import router as identity_router
from careeros_api.jobs.router import router as jobs_router
from careeros_api.jobs.saved.router import router as saved_searches_router
from careeros_api.platform import errors
from careeros_api.platform.db import make_pool
from careeros_api.platform.mail import FileMailer, Mailer, SmtpMailer
from careeros_api.profile.router import router as profile_router
from careeros_api.settings import Settings, get_settings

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
        app.state.mailer = mailer or _mailer(settings)
        app.state.pool = make_pool(settings.database_url)
        await app.state.pool.open()
        try:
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
    app.include_router(router)
    app.include_router(identity_router)
    app.include_router(jobs_router)
    app.include_router(saved_searches_router)
    app.include_router(applications_router)
    app.include_router(profile_router)
    return app


def _mailer(settings: Settings) -> Mailer:
    """A real SMTP mailer, or in dev only, files in .outbox/ so links never land in logs."""
    if settings.smtp_host and settings.smtp_user and settings.smtp_password:
        return SmtpMailer(
            host=settings.smtp_host,
            port=settings.smtp_port,
            user=settings.smtp_user,
            password=settings.smtp_password.get_secret_value(),
            sender=settings.mail_from,
        )
    if settings.env == "dev":
        return FileMailer(Path(".outbox"))
    raise RuntimeError("Set CAREEROS_SMTP_HOST, _USER and _PASSWORD outside dev.")


app = create_app()
