"""Sign-in endpoints. The session lives in an HttpOnly cookie; writes also need the CSRF token.

The shared sign-in dependencies below (signed_in, signed_in_write, with_token and the two that mix
them) also refuse anyone who has not yet accepted the current terms (403 acceptance_required), then
count the call against the person's reads or writes per minute (429 rate_limited), so every route
built on them is covered. Only /me, the acceptance itself and sign-out skip both.
"""

import hmac
import logging
from collections.abc import Awaitable, Callable
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import dpop, google, oauth, service
from careeros_api.identity.schemas import (
    AcceptanceIn,
    AuthOptionsOut,
    EmailStartIn,
    EmailVerifyIn,
    MeOut,
    MeUpdateIn,
    OnboardingIn,
    OnboardingOut,
)
from careeros_api.identity.service import Principal
from careeros_api.identity.tokens import csrf_token, csrf_valid
from careeros_api.platform import limits
from careeros_api.platform.errors import (
    RATE_LIMITED,
    CsrfFailedError,
    ErrorOut,
    InsufficientScopeError,
    NotConfiguredError,
    RateLimitedError,
    UnauthenticatedError,
)

SESSION_COOKIE = "__Host-session"
CSRF_COOKIE = "__Host-csrf"
GOOGLE_COOKIE = "__Host-google"

logger = logging.getLogger(__name__)

router = APIRouter(
    tags=["identity"], responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}}
)


def _pool(request: Request) -> AsyncConnectionPool:
    pool: AsyncConnectionPool = request.app.state.pool
    return pool


def _refuse_cross_site(request: Request) -> None:
    site = request.headers.get("sec-fetch-site")
    if site == "cross-site":
        raise CsrfFailedError
    # An older browser sends no Sec-Fetch-Site; its Origin, when sent, must be the web app's own.
    origin = request.headers.get("origin")
    public_url = request.app.state.settings.public_url
    if site is None and origin is not None and origin != web_origin(public_url):
        raise CsrfFailedError


def web_origin(url: str) -> str:
    """The origin as a browser sends it: lower-case, no default port, no path."""
    parts = urlsplit(url)
    scheme, host = parts.scheme.lower(), parts.hostname or ""
    host = f"[{host}]" if ":" in host else host
    default = {"http": 80, "https": 443}.get(scheme)
    port = f":{parts.port}" if parts.port and parts.port != default else ""
    return f"{scheme}://{host}{port}"


async def _session(request: Request) -> Principal:
    """The cookie session, accepted terms or not."""
    return await service.principal_from_cookie(_pool(request), request.cookies.get(SESSION_COOKIE))


async def _session_write(
    request: Request, principal: Annotated[Principal, Depends(_session)]
) -> Principal:
    """Cookie writes: the CSRF header must match its cookie and be signed for this session."""
    _refuse_cross_site(request)
    token = request.headers.get("x-csrf-token", "")
    if token != request.cookies.get(CSRF_COOKIE) or not csrf_valid(
        request.app.state.secret, principal.session_hash, token
    ):
        raise CsrfFailedError
    return principal


async def _accepted(request: Request, principal: Principal) -> Principal:
    settings = request.app.state.settings
    principal = await service.require_acceptance(_pool(request), settings, principal)
    await _count_call(request, principal)
    return principal


async def _count_call(request: Request, principal: Principal) -> None:
    """Counts the call against the person's reads or writes for this minute (429 when over).

    Runs only after sign-in, CSRF and the terms check passed, so a stranger or a forged request
    never uses up someone else's count. Cookie and extension token count as the same person.
    """
    # Once per request, even if a route ever asks for two of the shared dependencies.
    if getattr(request.state, "user_limit_counted", False):
        return
    request.state.user_limit_counted = True
    settings = request.app.state.settings
    if request.method in ("GET", "HEAD"):
        name, limit = "reads:user", settings.limit_reads_per_user
    else:
        name, limit = "writes:user", settings.limit_writes_per_user
    await limits.enforce(request, name, str(principal.user_id), limit, limits.MINUTE)


async def signed_in(request: Request) -> Principal:
    return await _accepted(request, await _session(request))


async def signed_in_write(request: Request) -> Principal:
    return await _accepted(request, await _session_write(request, await _session(request)))


def with_token(scope: str) -> Callable[[Request], Awaitable[Principal]]:
    """Token sign-in (the browser extension): a live access token that carries `scope`.

    A key-bound token comes as `Authorization: DPoP <token>` with a `DPoP` proof by its key for
    this method and address (RFC 9449); a plain one as `Authorization: Bearer <token>`, unless the
    server requires DPoP. A bound token sent as Bearer is refused like an unknown one.
    """

    async def token_principal(request: Request) -> Principal:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        scheme, token = scheme.lower(), token.strip()
        # A request never carries both a token and the session cookie.
        if scheme not in ("bearer", "dpop") or not token or SESSION_COOKIE in request.cookies:
            raise UnauthenticatedError(headers={"WWW-Authenticate": "Bearer"})
        name = "DPoP" if scheme == "dpop" else "Bearer"
        algs = f'algs="{" ".join(dpop.ALGS)}"'
        if scheme == "bearer" and request.app.state.settings.oauth_require_dpop:
            raise UnauthenticatedError(headers={"WWW-Authenticate": f"DPoP {algs}"})
        bad_proof = {"WWW-Authenticate": f'DPoP error="invalid_dpop_proof", {algs}'}
        try:
            proof = _resource_proof(request, token) if scheme == "dpop" else None
            found = await oauth.principal_from_token(_pool(request), token, proof)
        except dpop.ProofError as exc:
            raise UnauthenticatedError(headers=bad_proof) from exc
        if found is None:
            challenge = f'{name} error="invalid_token"' + (f", {algs}" if name == "DPoP" else "")
            raise UnauthenticatedError(headers={"WWW-Authenticate": challenge})
        principal, scopes = found
        if scope not in scopes:
            challenge = f'{name} error="insufficient_scope", scope="{scope}"'
            raise InsufficientScopeError(headers={"WWW-Authenticate": challenge})
        return await _accepted(request, principal)

    return token_principal


def _resource_proof(request: Request, token: str) -> dpop.Proof:
    proofs = request.headers.getlist("dpop")
    if len(proofs) != 1:
        raise dpop.ProofError("Send exactly one DPoP header.")
    # The public address, not the one the proxy used to reach us, and the path as sent (still
    # %-escaped): that is what the extension signed. raw_path is optional in ASGI; uvicorn sends it.
    raw: bytes | None = request.scope.get("raw_path")
    try:
        path = raw.decode("ascii") if raw else request.url.path
    except UnicodeDecodeError as exc:
        raise dpop.ProofError("The request path is not ASCII.") from exc
    url = request.app.state.settings.api_url.rstrip("/") + path
    return dpop.check(proofs[0], request.method, url, access_token=token)


def signed_in_or_token(scope: str) -> Callable[[Request], Awaitable[Principal]]:
    """Reads: the cookie session (no CSRF needed to read), or a bearer token with `scope`."""
    by_token = with_token(scope)

    async def either(request: Request) -> Principal:
        if "authorization" in request.headers:
            return await by_token(request)
        return await signed_in(request)

    return either


def signed_in_write_or_token(scope: str) -> Callable[[Request], Awaitable[Principal]]:
    """Cookie + CSRF as before, or a bearer token with `scope` (no cookie, so no CSRF needed)."""
    by_token = with_token(scope)

    async def either(request: Request) -> Principal:
        if "authorization" in request.headers:
            return await by_token(request)
        return await signed_in_write(request)

    return either


@router.post(
    "/auth/email/start",
    operation_id="startEmailSignIn",
    status_code=202,
    responses={429: RATE_LIMITED},
)
async def start_email_sign_in(body: EmailStartIn, request: Request) -> Response:
    """Always 202 for any address, so nobody can learn which addresses have an account (an address
    that asked 3 times this hour gets no more mail, and the same 202). 429 rate_limited with
    Retry-After when this IP address asked too often."""
    _refuse_cross_site(request)
    app = request.app
    limit = app.state.settings.limit_email_start_per_ip
    await limits.enforce(request, "email_start:ip", limits.client_ip(request), limit, limits.MINUTE)
    await service.send_magic_link(_pool(request), app.state.settings, app.state.mailer, body.email)
    return Response(status_code=202)


@router.post("/auth/email/verify", operation_id="verifyEmailSignIn", responses={429: RATE_LIMITED})
async def verify_email_sign_in(body: EmailVerifyIn, request: Request, response: Response) -> MeOut:
    """429 rate_limited with Retry-After when this IP address tried too many links."""
    _refuse_cross_site(request)
    pool = _pool(request)
    settings = request.app.state.settings
    limit = settings.limit_email_verify_per_ip
    await limits.enforce(
        request, "email_verify:ip", limits.client_ip(request), limit, limits.MINUTE
    )
    new = await service.sign_in_with_link(
        pool, settings, body.token, request.headers.get("user-agent")
    )
    _set_cookie(response, SESSION_COOKIE, new.cookie_value, http_only=True)
    signed = csrf_token(request.app.state.secret, new.principal.session_hash)
    _set_cookie(response, CSRF_COOKIE, signed, http_only=False)
    return await service.get_me(pool, settings, new.principal)


@router.get("/api/v1/auth/options", operation_id="getAuthOptions")
async def get_auth_options(request: Request, response: Response) -> AuthOptionsOut:
    """No sign-in needed. google = true when this server has a Google client id and secret, so
    the sign-in page can show the Google button."""
    response.headers["Cache-Control"] = "no-store"
    return AuthOptionsOut(google=request.app.state.settings.google_sign_in)


@router.get(
    "/auth/google/start",
    operation_id="startGoogleSignIn",
    status_code=302,
    response_class=RedirectResponse,
    responses={302: {"description": "To Google's sign-in page"}, 503: {"model": ErrorOut}},
)
async def start_google_sign_in(
    request: Request, next_path: Annotated[str, Query(alias="next", max_length=2000)] = "/"
) -> Response:
    """Sends the browser to Google (scope "openid email" only). `next` is a path on this site to
    open after sign-in; anything else means Today. 503 not_configured when this server has no
    Google client id and secret."""
    settings = request.app.state.settings
    if not settings.google_sign_in:
        raise NotConfiguredError
    flow = google.new_flow(next_path)
    response = RedirectResponse(google.authorize_url(settings, flow), status_code=302)
    response.set_cookie(
        GOOGLE_COOKIE,
        google.seal(request.app.state.secret, flow),
        max_age=google.FLOW_SECONDS,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",  # Google's redirect back is a top-level GET from another site.
    )
    return response


@router.get(
    "/auth/google/callback",
    operation_id="finishGoogleSignIn",
    status_code=302,
    response_class=RedirectResponse,
    responses={302: {"description": "To `next`, or to /sign-in?error=<code>"}},
)
async def finish_google_sign_in(
    request: Request,
    code: Annotated[str | None, Query(max_length=2000)] = None,
    state: Annotated[str | None, Query(max_length=200)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    """Google sends the browser here. Signed in: the session and CSRF cookies are set and the
    browser goes to `next`. Otherwise it goes to /sign-in?error= with one of denied, bad_state,
    bad_token, not_allowed, account_conflict (the account is deleted or already linked to
    another Google account), rate_limited, google_unavailable, not_configured."""
    flow = google.unseal(request.app.state.secret, request.cookies.get(GOOGLE_COOKIE))
    try:
        new = await _google_session(request, flow, code, state, error)
    except google.GoogleError as exc:
        response = RedirectResponse(f"/sign-in?error={exc.code}", status_code=302)
    else:
        response = RedirectResponse(flow.next if flow else "/", status_code=302)
        _set_cookie(response, SESSION_COOKIE, new.cookie_value, http_only=True)
        signed = csrf_token(request.app.state.secret, new.principal.session_hash)
        _set_cookie(response, CSRF_COOKIE, signed, http_only=False)
    response.delete_cookie(GOOGLE_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


async def _google_session(
    request: Request,
    flow: google.Flow | None,
    code: str | None,
    state: str | None,
    error: str | None,
) -> service.NewSession:
    settings = request.app.state.settings
    if not settings.google_sign_in:
        raise google.GoogleError("not_configured")
    limit = settings.limit_google_callback_per_ip
    try:
        await limits.enforce(
            request, "google_callback:ip", limits.client_ip(request), limit, limits.MINUTE
        )
    except RateLimitedError as exc:
        raise google.GoogleError("rate_limited") from exc
    if error is not None:
        raise google.GoogleError("denied")
    if flow is None or state is None or not hmac.compare_digest(state, flow.state) or not code:
        raise google.GoogleError("bad_state")
    app = request.app
    found = await google.sign_in_identity(
        settings, app.state.google_http, app.state.google_keys, flow, code
    )
    return await service.sign_in_with_google(
        _pool(request), settings, found.subject, found.email, request.headers.get("user-agent")
    )


@router.post("/auth/logout", operation_id="signOut", status_code=204)
async def sign_out(
    request: Request, principal: Annotated[Principal, Depends(_session_write)]
) -> Response:
    await service.sign_out(_pool(request), principal)
    response = Response(status_code=204)
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=True)
    return response


@router.get("/api/v1/me", operation_id="getMe")
async def get_me(
    request: Request, response: Response, principal: Annotated[Principal, Depends(_session)]
) -> MeOut:
    """Also gives a fresh CSRF cookie when the one sent is missing or no longer valid (for
    example after the server key changed), so writes work again without a new sign-in."""
    secret = request.app.state.secret
    sent = request.cookies.get(CSRF_COOKIE, "")
    if not csrf_valid(secret, principal.session_hash, sent):
        _set_cookie(
            response, CSRF_COOKIE, csrf_token(secret, principal.session_hash), http_only=False
        )
    return await service.get_me(_pool(request), request.app.state.settings, principal)


@router.patch("/api/v1/me", operation_id="updateMe", responses={429: RATE_LIMITED})
async def update_me(
    body: MeUpdateIn, request: Request, principal: Annotated[Principal, Depends(signed_in_write)]
) -> MeOut:
    """Saves what is sent, keeps what is left out: the time zone (an IANA name such as
    "America/Chicago"; null clears it), and the locale and currency (CO-FND-13). 422
    validation_failed for an empty body, a made-up zone such as "UTC+5" or "CST", a locale or
    currency the app cannot format yet, or a null locale or currency."""
    settings = request.app.state.settings
    return await service.update_me(_pool(request), settings, principal, body)


@router.get("/api/v1/onboarding", operation_id="getOnboarding", responses={429: RATE_LIMITED})
async def get_onboarding(
    request: Request, principal: Annotated[Principal, Depends(signed_in)]
) -> OnboardingOut:
    """CO-UX-02: the welcome steps this person has done, so the welcome resumes where they left."""
    return await service.onboarding(_pool(request), principal)


@router.patch("/api/v1/onboarding", operation_id="updateOnboarding", responses={429: RATE_LIMITED})
async def update_onboarding(
    body: OnboardingIn, request: Request, principal: Annotated[Principal, Depends(signed_in_write)]
) -> OnboardingOut:
    """Adds steps to the done list; a step stays done. 422 validation_failed for an empty list or a
    step name the welcome does not have. Finishing the last step (matches) the first time saves the
    contract starter pack of searches from the person's titles and places."""
    pool = _pool(request)
    first_finish = (
        "matches" in body.done
        and "matches" not in (await service.onboarding(pool, principal)).steps_done
    )
    done = await service.onboarding(pool, principal, body.done)
    if first_finish:
        # Imported here: the saved searches import this package for Principal.
        from careeros_api.jobs.saved import starter

        try:
            await starter.save_starter_pack(pool, request.app.state.kek, principal)
        except Exception:  # the welcome is already saved: a missing pack must not fail it
            logger.exception("starter pack not saved")
    return done


@router.post("/api/v1/me/acceptance", operation_id="acceptTerms", status_code=204)
async def accept_terms(
    body: AcceptanceIn,
    request: Request,
    principal: Annotated[Principal, Depends(_session_write)],
) -> Response:
    """Sign-up answers: 18 or older, and the current terms and privacy notice versions.

    422 validation_failed when is_18_or_older is not true, or when a version is not the current
    one (details then name the current terms_version and privacy_version).
    """
    await service.accept_terms(
        _pool(request),
        request.app.state.settings,
        principal,
        body.terms_version,
        body.privacy_version,
    )
    return Response(status_code=204)


def _set_cookie(response: Response, name: str, value: str, *, http_only: bool) -> None:
    response.set_cookie(
        name,
        value,
        max_age=int(service.ABSOLUTE.total_seconds()),
        path="/",
        secure=True,
        httponly=http_only,
        samesite="lax",
    )
