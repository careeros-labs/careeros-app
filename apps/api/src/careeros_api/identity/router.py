"""Sign-in endpoints. The session lives in an HttpOnly cookie; writes also need the CSRF token.

The shared sign-in dependencies below (signed_in, signed_in_write, with_token and the two that mix
them) also refuse anyone who has not yet accepted the current terms (403 acceptance_required), then
count the call against the person's reads or writes per minute (429 rate_limited), so every route
built on them is covered. Only /me, the acceptance itself and sign-out skip both.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import dpop, oauth, service
from careeros_api.identity.schemas import (
    AcceptanceIn,
    EmailStartIn,
    EmailVerifyIn,
    MeOut,
    SignedInOut,
)
from careeros_api.identity.service import Principal
from careeros_api.identity.tokens import csrf_token, csrf_valid
from careeros_api.platform import limits
from careeros_api.platform.errors import (
    RATE_LIMITED,
    CsrfFailedError,
    ErrorOut,
    InsufficientScopeError,
    UnauthenticatedError,
)

SESSION_COOKIE = "__Host-session"
CSRF_COOKIE = "__Host-csrf"

router = APIRouter(
    tags=["identity"], responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}}
)


def _pool(request: Request) -> AsyncConnectionPool:
    pool: AsyncConnectionPool = request.app.state.pool
    return pool


def _refuse_cross_site(request: Request) -> None:
    # shortcut: browsers that send no Sec-Fetch-Site are not checked against an Origin allow-list
    # yet; add that before outside users join.
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise CsrfFailedError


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


@router.post("/auth/logout", operation_id="signOut", status_code=204)
async def sign_out(
    request: Request, principal: Annotated[Principal, Depends(_session_write)]
) -> Response:
    await service.sign_out(_pool(request), principal)
    return _signed_out()


@router.get("/auth/sessions", operation_id="listSessions", responses={429: RATE_LIMITED})
async def list_sessions(
    request: Request, principal: Annotated[Principal, Depends(signed_in)]
) -> SignedInOut:
    """The person's signed-in browsers (the one asking is marked current) and extension sign-ins.
    Web session only; an extension token is refused."""
    return await service.signed_in_devices(_pool(request), request.app.state.settings, principal)


@router.delete(
    "/auth/sessions/{session_id}",
    operation_id="endSession",
    status_code=204,
    responses={404: {"model": ErrorOut}, 429: RATE_LIMITED},
)
async def end_session(
    request: Request,
    session_id: Annotated[str, Path(max_length=64)],
    principal: Annotated[Principal, Depends(signed_in_write)],
) -> Response:
    """Ends one session or extension sign-in (an id from listSessions). 404 not_found when the
    person has no such live one. Ending the current session also clears its cookies."""
    if await service.end_signed_in(_pool(request), principal, session_id):
        return _signed_out()
    return Response(status_code=204)


@router.post(
    "/auth/sessions/revoke-all",
    operation_id="signOutEverywhere",
    status_code=204,
    responses={429: RATE_LIMITED},
)
async def sign_out_everywhere(
    request: Request, principal: Annotated[Principal, Depends(signed_in_write)]
) -> Response:
    """Ends every session, this one too, and every extension sign-in with all its tokens.
    403 reauth_required unless this session signed in within the last 10 minutes."""
    await service.sign_out_everywhere(_pool(request), principal)
    return _signed_out()


def _signed_out() -> Response:
    response = Response(status_code=204)
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=True)
    return response


@router.get("/api/v1/me", operation_id="getMe")
async def get_me(request: Request, principal: Annotated[Principal, Depends(_session)]) -> MeOut:
    return await service.get_me(_pool(request), request.app.state.settings, principal)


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
