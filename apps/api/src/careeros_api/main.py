import asyncio
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path, PurePath

import anyio
import httpx2
from fastapi import APIRouter, FastAPI
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from careeros_api.account.router import router as account_router
from careeros_api.activity.router import router as activity_router
from careeros_api.applications.router import router as applications_router
from careeros_api.apply_runs.router import router as apply_runs_router
from careeros_api.assistant import model as assistant_model
from careeros_api.assistant.router import router as assistant_router
from careeros_api.autopilot.router import router as autopilot_router
from careeros_api.autopilot.switches_router import router as switches_router
from careeros_api.availability.router import router as availability_router
from careeros_api.bench.router import router as bench_router
from careeros_api.bridge_work.router import router as bridge_work_router
from careeros_api.calls.router import router as calls_router
from careeros_api.career_paths.router import router as career_paths_router
from careeros_api.channels.router import router as channels_router
from careeros_api.contacts.router import router as contacts_router
from careeros_api.editwatch.router import router as posting_changes_router
from careeros_api.events.router import router as events_router
from careeros_api.evidence.case_studies_router import router as case_studies_router
from careeros_api.evidence.router import router as evidence_router
from careeros_api.export.router import router as export_router
from careeros_api.fill_map.router import router as fill_map_router
from careeros_api.followups.router import router as followups_router
from careeros_api.identity.google import KeyCache
from careeros_api.identity.oauth_router import router as oauth_router
from careeros_api.identity.router import router as identity_router
from careeros_api.insights.router import router as insights_router
from careeros_api.interviews.router import router as interviews_router
from careeros_api.jobs.excludes_router import router as excludes_router
from careeros_api.jobs.router import router as jobs_router
from careeros_api.jobs.saved.router import router as saved_searches_router
from careeros_api.jobtrust.router import router as job_trust_router
from careeros_api.journal.router import router as journal_router
from careeros_api.linkedin.router import router as linkedin_router
from careeros_api.live.router import router as live_router
from careeros_api.live.service import Hub
from careeros_api.mail.router import router as mail_router
from careeros_api.matching.eligibility import rules as eligibility_rules
from careeros_api.memories.router import router as memories_router
from careeros_api.network.router import router as vendors_router
from careeros_api.notifications.router import router as notifications_router
from careeros_api.notifications.router import settings_router as notification_settings_router
from careeros_api.offers.due_router import router as money_due_router
from careeros_api.offers.insurance_router import policies_router, requirements_router
from careeros_api.offers.invoice_router import router as invoices_router
from careeros_api.offers.router import contracts_router, offers_router, reminders_router
from careeros_api.offers.router import router as rates_router
from careeros_api.offers.timesheet_router import router as timesheets_router
from careeros_api.openingorigin.router import router as opening_origin_router
from careeros_api.paste.router import router as paste_router
from careeros_api.plan.router import router as plan_router
from careeros_api.platform import clock, crypto, embed, errors, legal_log
from careeros_api.platform.db import make_pool
from careeros_api.platform.logs import drop_query_strings
from careeros_api.platform.mail import Mailer, mailer_for
from careeros_api.platform.net import make_client
from careeros_api.platform.net.fetch import Resolver, resolve
from careeros_api.profile.router import router as profile_router
from careeros_api.receipts.router import router as receipts_router
from careeros_api.referrals.router import router as referrals_router
from careeros_api.roles.router import router as briefs_router
from careeros_api.roles.router import rubric_router
from careeros_api.rtr.router import router as rtr_router
from careeros_api.rules_check.router import router as rules_check_router
from careeros_api.security_headers import SecurityHeaders
from careeros_api.settings import Settings, get_settings
from careeros_api.signals.router import router as signals_router
from careeros_api.sources.router import admin_router
from careeros_api.sources.router import router as sources_router
from careeros_api.status.clocks import check_rules as check_clocks
from careeros_api.status.money import router as money_clock_router
from careeros_api.status.router import router as status_router
from careeros_api.storycheck.router import router as story_check_router
from careeros_api.support_tickets.router import public_router as barrier_router
from careeros_api.support_tickets.router import router as support_router
from careeros_api.tailor.router import router as tailor_router
from careeros_api.tasks.router import router as tasks_router
from careeros_api.today.router import router as today_router
from careeros_api.trust.router import router as vendor_screen_router
from careeros_api.usage.router import router as usage_router
from careeros_api.watches.router import router as watches_router
from careeros_api.weeks.router import router as weeks_router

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


def create_app(
    settings: Settings | None = None,
    mailer: Mailer | None = None,
    google_http: httpx2.AsyncClient | None = None,
    page_http: httpx2.AsyncClient | None = None,
    page_resolver: Resolver = resolve,
) -> FastAPI:
    """google_http: how the API talks to Google; page_http and page_resolver: how it reads a pasted
    job link. Tests pass fakes."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        # Work-status rules: the released files only, each number set by one rule in force.
        check_clocks()
        eligibility_rules()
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
        clock.check_time_zone_data()
        app.state.kek = crypto.load_kek(settings)
        app.state.mailer = mailer or mailer_for(settings)
        app.state.legal_key = legal_log.load_key(settings)
        app.state.google_http = google_http or httpx2.AsyncClient(
            timeout=httpx2.Timeout(10.0), follow_redirects=False
        )
        app.state.page_http = page_http or make_client()
        app.state.page_resolver = page_resolver
        app.state.google_keys = KeyCache()
        app.state.embedder = embed.OnDemand(settings.embed_model_dir)
        app.state.pool = make_pool(settings.database_url)
        # Only tailoring queues work from the API; no connection is made until it does.
        app.state.queue_pool = make_pool(settings.queue_database_url, min_size=0, max_size=2)
        await app.state.pool.open()
        await app.state.queue_pool.open()
        app.state.live = Hub()
        app.state.assistant_model = assistant_model.build(
            settings, app.state.pool, app.state.secret
        )
        listener = asyncio.create_task(app.state.live.listen(settings.database_url))
        try:
            await crypto.check_kek(app.state.pool, app.state.kek)
            with anyio.fail_after(10):
                await app.state.live.listening.wait()
            yield
        finally:
            listener.cancel()
            await asyncio.wait([listener])
            await app.state.queue_pool.close()
            await app.state.pool.close()
            if google_http is None:
                await app.state.google_http.aclose()
            if page_http is None:
                await app.state.page_http.aclose()

    # Outside dev there is no public contract or docs page (/docs and /redoc need openapi_url).
    # `make gen` still works: app.openapi() builds the contract either way.
    app = FastAPI(
        title="CareerOS API",
        version=VERSION,
        openapi_url=f"{API_PREFIX}/openapi.json" if settings.env == "dev" else None,
        lifespan=lifespan,
    )
    errors.install(app)
    legal_log.install(app)
    drop_query_strings()
    app.include_router(router)
    app.include_router(identity_router)
    app.include_router(tasks_router, responses=errors.COUNTED)
    app.include_router(oauth_router)
    app.include_router(jobs_router, responses=errors.COUNTED)
    app.include_router(saved_searches_router)  # 429 per route: it also has the public unsubscribe
    app.include_router(applications_router, responses=errors.COUNTED)
    app.include_router(apply_runs_router, responses=errors.COUNTED)
    app.include_router(interviews_router, responses=errors.COUNTED)
    app.include_router(followups_router, responses=errors.COUNTED)
    app.include_router(availability_router, responses=errors.COUNTED)
    app.include_router(journal_router, responses=errors.COUNTED)
    app.include_router(memories_router, responses=errors.COUNTED)
    app.include_router(profile_router, responses=errors.COUNTED)
    app.include_router(tailor_router, responses=errors.COUNTED)
    app.include_router(usage_router, responses=errors.COUNTED)
    app.include_router(sources_router, responses=errors.COUNTED)
    app.include_router(admin_router, responses=errors.COUNTED)
    app.include_router(insights_router, responses=errors.COUNTED)
    app.include_router(today_router, responses=errors.COUNTED)
    app.include_router(weeks_router, responses=errors.COUNTED)
    app.include_router(notifications_router, responses=errors.COUNTED)
    app.include_router(notification_settings_router, responses=errors.COUNTED)
    app.include_router(activity_router, responses=errors.COUNTED)
    app.include_router(autopilot_router, responses=errors.COUNTED)
    app.include_router(switches_router, responses=errors.COUNTED)
    app.include_router(export_router, responses=errors.COUNTED)
    app.include_router(plan_router, responses=errors.COUNTED)
    app.include_router(contacts_router, responses=errors.COUNTED)
    app.include_router(calls_router, responses=errors.COUNTED)
    app.include_router(referrals_router, responses=errors.COUNTED)
    app.include_router(account_router, responses=errors.COUNTED)
    app.include_router(mail_router, responses=errors.COUNTED)
    app.include_router(rtr_router, responses=errors.COUNTED)
    app.include_router(vendors_router, responses=errors.COUNTED)
    app.include_router(rates_router, responses=errors.COUNTED)
    app.include_router(offers_router, responses=errors.COUNTED)
    app.include_router(contracts_router, responses=errors.COUNTED)
    app.include_router(reminders_router, responses=errors.COUNTED)
    app.include_router(invoices_router, responses=errors.COUNTED)
    app.include_router(timesheets_router, responses=errors.COUNTED)
    app.include_router(watches_router, responses=errors.COUNTED)
    app.include_router(policies_router, responses=errors.COUNTED)
    app.include_router(requirements_router, responses=errors.COUNTED)
    app.include_router(money_due_router, responses=errors.COUNTED)
    app.include_router(paste_router, responses=errors.COUNTED)
    app.include_router(evidence_router, responses=errors.COUNTED)
    app.include_router(case_studies_router, responses=errors.COUNTED)
    app.include_router(rules_check_router, responses=errors.COUNTED)
    app.include_router(status_router, responses=errors.COUNTED)
    app.include_router(money_clock_router, responses=errors.COUNTED)
    app.include_router(receipts_router, responses=errors.COUNTED)
    app.include_router(posting_changes_router, responses=errors.COUNTED)
    app.include_router(story_check_router, responses=errors.COUNTED)
    app.include_router(channels_router, responses=errors.COUNTED)
    app.include_router(bench_router, responses=errors.COUNTED)
    app.include_router(excludes_router, responses=errors.COUNTED)
    app.include_router(events_router, responses=errors.COUNTED)
    app.include_router(briefs_router, responses=errors.COUNTED)
    app.include_router(signals_router, responses=errors.COUNTED)
    app.include_router(rubric_router, responses=errors.COUNTED)
    app.include_router(opening_origin_router, responses=errors.COUNTED)
    app.include_router(job_trust_router, responses=errors.COUNTED)
    app.include_router(vendor_screen_router, responses=errors.COUNTED)
    app.include_router(career_paths_router, responses=errors.COUNTED)
    app.include_router(support_router, responses=errors.COUNTED)
    app.include_router(barrier_router, responses=errors.COUNTED)
    app.include_router(bridge_work_router, responses=errors.COUNTED)
    app.include_router(linkedin_router, responses=errors.COUNTED)
    app.include_router(live_router, responses=errors.COUNTED)
    app.include_router(fill_map_router, responses=errors.COUNTED)
    app.include_router(assistant_router, responses=errors.COUNTED)
    app.add_middleware(SecurityHeaders, env=settings.env, web_dir=settings.web_dir)
    if settings.web_dir is not None:
        mount_web(app, settings.web_dir)
    return app


app = create_app()
