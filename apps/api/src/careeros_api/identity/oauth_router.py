"""OAuth endpoints for the browser extension, and the consent page the backend renders itself.

Not JSON client operations: the extension reaches them through chrome.identity.launchWebAuthFlow
(the pages) and form-encoded POSTs (token, revoke). They are in the contract because every
endpoint is, and public by design (the route walker lists why).
"""

import re
from datetime import timedelta
from html import escape
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel

from careeros_api.identity import dpop, oauth, service
from careeros_api.identity.router import SESSION_COOKIE
from careeros_api.identity.service import Principal
from careeros_api.identity.tokens import csrf_token, csrf_valid
from careeros_api.platform import limits
from careeros_api.platform.errors import RETRY_AFTER, UnauthenticatedError

router = APIRouter(tags=["oauth"])

FORM = "application/x-www-form-urlencoded"
MAX_FORM = 4096
BEARER = "Bearer"
DPOP = "DPoP"
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
_ORIGIN = re.compile(r"https://[A-Za-z0-9.-]+(:[0-9]+)?")
_STYLE = (
    "body{font:16px/1.5 system-ui,sans-serif;margin:0;padding:16px;color:#1a1a1a;background:#fff}"
    "main{max-width:32rem;margin:2rem auto}"
    "button{font:inherit;padding:.5rem 1.25rem;margin-right:.5rem}"
)


class AuthServerMetadata(BaseModel):
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    revocation_endpoint: str
    response_types_supported: list[str]
    grant_types_supported: list[str]
    code_challenge_methods_supported: list[str]
    token_endpoint_auth_methods_supported: list[str]
    scopes_supported: list[str]
    authorization_response_iss_parameter_supported: bool
    dpop_signing_alg_values_supported: list[str]


class TokenIn(BaseModel):
    """Form fields; which ones are needed depends on grant_type."""

    grant_type: str
    client_id: str
    code: str | None = None
    code_verifier: str | None = None
    redirect_uri: str | None = None
    refresh_token: str | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    refresh_token: str
    scope: str


class OAuthErrorOut(BaseModel):
    error: str
    error_description: str


class RevokeIn(BaseModel):
    token: str
    token_type_hint: str | None = None


class ConsentIn(BaseModel):
    client_id: str
    redirect_uri: str
    response_type: str
    code_challenge: str
    code_challenge_method: str
    scope: str
    state: str
    csrf: str
    decision: str


def _form_body(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    return {"requestBody": {"required": True, "content": {FORM: {"schema": schema}}}}


def _pool(request: Request) -> AsyncConnectionPool:
    pool: AsyncConnectionPool = request.app.state.pool
    return pool


def _issuer(request: Request) -> str:
    url: str = request.app.state.settings.api_url
    return url.rstrip("/")


@router.get("/.well-known/oauth-authorization-server", operation_id="getOAuthServerMetadata")
async def server_metadata(request: Request) -> AuthServerMetadata:
    """RFC 8414 metadata, so the extension finds the endpoints."""
    issuer = _issuer(request)
    return AuthServerMetadata(
        issuer=issuer,
        authorization_endpoint=f"{issuer}/oauth/authorize",
        token_endpoint=f"{issuer}/oauth/token",
        revocation_endpoint=f"{issuer}/oauth/revoke",
        response_types_supported=["code"],
        grant_types_supported=["authorization_code", "refresh_token"],
        code_challenge_methods_supported=["S256"],
        token_endpoint_auth_methods_supported=["none"],
        scopes_supported=list(oauth.SCOPES),
        authorization_response_iss_parameter_supported=True,
        dpop_signing_alg_values_supported=dpop.ALGS,
    )


@router.get(
    "/oauth/authorize",
    operation_id="showOAuthConsent",
    response_class=HTMLResponse,
    responses={302: {"description": "Back to the extension with an error"}},
)
async def show_consent(request: Request) -> Response:
    """The consent page (HTML). Query: response_type=code, client_id, redirect_uri, scope, state,
    code_challenge, code_challenge_method=S256. Needs the web app's session cookie."""
    try:
        params = oauth.single(list(request.query_params.multi_items()))
    except oauth.OAuthError:
        return _page("Sign-in refused", "<p>The sign-in request is not valid.</p>", status=400)
    return await _authorize(request, params, answered=False)


@router.post(
    "/oauth/authorize",
    operation_id="answerOAuthConsent",
    response_class=HTMLResponse,
    responses={302: {"description": "Back to the extension with a code or an error"}},
    openapi_extra=_form_body(ConsentIn),
)
async def answer_consent(request: Request) -> Response:
    """Allow or Deny from the consent page (form post with its CSRF token)."""
    # Only our own page may post this form; Sec-Fetch-Site is sent by every current browser.
    if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        return _blocked()
    try:
        params = oauth.single(await _form(request))
    except oauth.OAuthError:
        return _page("Sign-in refused", "<p>The sign-in request is not valid.</p>", status=400)
    return await _authorize(request, params, answered=True)


async def _authorize(request: Request, params: dict[str, str], *, answered: bool) -> Response:
    settings = request.app.state.settings
    try:
        redirect_uri = oauth.check_client(params, settings.extension_redirect_set)
    except oauth.ShowOnPageError as exc:
        return _page("Sign-in refused", f"<p>{escape(str(exc))}</p>", status=400)
    try:
        principal = await service.principal_from_cookie(
            _pool(request), request.cookies.get(SESSION_COOKIE)
        )
    except UnauthenticatedError:
        return _sign_in_page(settings.public_url)
    if answered and not csrf_valid(
        request.app.state.secret, principal.session_hash, params.get("csrf", "")
    ):
        return _blocked()
    try:
        auth = oauth.check_request(params, redirect_uri)
    except oauth.OAuthError as exc:
        back = {"error": exc.error, "error_description": exc.description}
        state = params.get("state", "")
        if state and len(state) <= oauth.MAX_STATE:
            back["state"] = state
        return _back(request, redirect_uri, back)
    if not answered:
        return await _consent_page(request, principal, auth)
    if params.get("decision") != "allow":
        return _back(request, redirect_uri, {"error": "access_denied", "state": auth.state})
    code = await oauth.create_code(_pool(request), principal, auth)
    return _back(request, redirect_uri, {"code": code, "state": auth.state})


@router.post(
    "/oauth/token",
    operation_id="getOAuthToken",
    response_model=TokenOut,
    responses={
        400: {"model": OAuthErrorOut},
        429: {
            "model": OAuthErrorOut,
            "description": "Too many requests: error slow_down",
            "headers": RETRY_AFTER,
        },
    },
    openapi_extra=_form_body(TokenIn),
)
async def get_token(request: Request) -> Response:
    """RFC 6749 token endpoint: grant_type authorization_code (with code_verifier) or
    refresh_token (each use gives a new refresh token; an old one used again ends the sign-in).
    DPoP (RFC 9449): a `DPoP` proof header (ES256) on the code swap binds the sign-in to that key
    and the answer's token_type is DPoP; each refresh then needs a fresh proof by the same key.
    400 invalid_dpop_proof for a bad or reused proof, or none when the server requires DPoP.
    429 with error slow_down and Retry-After when this IP address asked too often. There is no
    limit shared by all callers: the extension is one public client for everyone, so a shared
    count would let one attacker block every person's token refresh."""
    settings = request.app.state.settings
    ip = limits.client_ip(request)
    if wait := await limits.over_limit(
        request, "oauth_token:ip", ip, settings.limit_oauth_token_per_ip, limits.MINUTE
    ):
        return _slow_down(wait)
    try:
        params = oauth.single(await _form(request))
        if params.get("client_id") != oauth.CLIENT_ID:
            raise oauth.OAuthError("invalid_client", "Unknown client_id.")
        proof = _token_proof(request)
        max_age = timedelta(days=settings.oauth_grant_max_age_days)
        tokens = await _grant(_pool(request), params, proof, max_age)
    except oauth.OAuthError as exc:
        body = OAuthErrorOut(error=exc.error, error_description=exc.description)
        return JSONResponse(body.model_dump(), status_code=400, headers=NO_STORE)
    out = TokenOut(
        access_token=tokens.access,
        token_type=DPOP if tokens.jkt else BEARER,
        expires_in=int(oauth.ACCESS_TTL.total_seconds()),
        refresh_token=tokens.refresh,
        scope=" ".join(tokens.scopes),
    )
    return JSONResponse(out.model_dump(), headers=NO_STORE)


def _slow_down(wait: int) -> Response:
    # slow_down is the token endpoint's registered "wait, then try again" error (RFC 8628).
    body = OAuthErrorOut(
        error="slow_down", error_description="Too many requests. Wait, then retry."
    )
    headers = {**NO_STORE, "Retry-After": str(wait)}
    return JSONResponse(body.model_dump(), status_code=429, headers=headers)


def _token_proof(request: Request) -> dpop.Proof | None:
    proofs = request.headers.getlist("dpop")
    if len(proofs) > 1:
        raise oauth.OAuthError("invalid_dpop_proof", "Send one DPoP header.")
    if not proofs:
        if request.app.state.settings.oauth_require_dpop:
            raise oauth.OAuthError("invalid_dpop_proof", "Send a DPoP proof (ES256).")
        return None
    try:
        return dpop.check(proofs[0], "POST", f"{_issuer(request)}/oauth/token")
    except dpop.ProofError as exc:
        raise oauth.OAuthError("invalid_dpop_proof", str(exc)) from exc


async def _grant(
    pool: AsyncConnectionPool,
    params: dict[str, str],
    proof: dpop.Proof | None,
    max_age: timedelta,
) -> oauth.Tokens:
    grant_type = params.get("grant_type")
    if grant_type == "authorization_code":
        code, verifier = params.get("code"), params.get("code_verifier")
        redirect_uri = params.get("redirect_uri")
        if not (code and verifier and redirect_uri):
            raise oauth.OAuthError("invalid_request", "Send code, code_verifier and redirect_uri.")
        return await oauth.exchange_code(pool, code, verifier, redirect_uri, proof)
    if grant_type == "refresh_token":
        refresh_token = params.get("refresh_token")
        if not refresh_token:
            raise oauth.OAuthError("invalid_request", "Send refresh_token.")
        # shortcut: a refresh keeps the granted scopes; narrowing them (RFC 6749 section 6) is
        # refused until a client needs it.
        if "scope" in params:
            raise oauth.OAuthError("invalid_scope", "The scope cannot change on refresh.")
        return await oauth.refresh(pool, refresh_token, max_age, proof)
    if grant_type is None:
        raise oauth.OAuthError("invalid_request", "Send grant_type.")
    raise oauth.OAuthError("unsupported_grant_type", "Use authorization_code or refresh_token.")


@router.post("/oauth/revoke", operation_id="revokeOAuthToken", openapi_extra=_form_body(RevokeIn))
async def revoke_token(request: Request) -> Response:
    """RFC 7009. Revoking either token ends the whole sign-in. Always 200, so the answer never
    tells whether a token was real."""
    try:
        params = oauth.single(await _form(request))
    except oauth.OAuthError:
        return Response(status_code=200, headers=NO_STORE)
    await oauth.revoke(_pool(request), params.get("token", ""))
    return Response(status_code=200, headers=NO_STORE)


async def _form(request: Request) -> list[tuple[str, str]]:
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != FORM:
        raise oauth.OAuthError("invalid_request", "Send the parameters form-encoded.")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_FORM:
            raise oauth.OAuthError("invalid_request", "The request is too large.")
    try:
        return parse_qsl(body.decode(), keep_blank_values=True, max_num_fields=20)
    except ValueError as exc:
        raise oauth.OAuthError("invalid_request", "The form could not be read.") from exc


def _back(request: Request, redirect_uri: str, values: dict[str, str]) -> Response:
    """To the extension, with the issuer so it can check who answered (RFC 9207)."""
    target = oauth.redirect_to(redirect_uri, {**values, "iss": _issuer(request)})
    return RedirectResponse(target, status_code=302, headers=NO_STORE)


async def _consent_page(request: Request, who: Principal, auth: oauth.AuthRequest) -> Response:
    me = await service.get_me(_pool(request), request.app.state.settings, who)
    fields = {
        "client_id": oauth.CLIENT_ID,
        "redirect_uri": auth.redirect_uri,
        "response_type": "code",
        "code_challenge": auth.code_challenge,
        "code_challenge_method": "S256",
        "scope": " ".join(auth.scopes),
        "state": auth.state,
        "csrf": csrf_token(request.app.state.secret, who.session_hash),
    }
    hidden = "".join(
        f'<input type="hidden" name="{escape(k)}" value="{escape(v)}">' for k, v in fields.items()
    )
    can = "".join(f"<li>{escape(oauth.SCOPES[s])}</li>" for s in auth.scopes)
    host = urlsplit(auth.redirect_uri).hostname or ""
    body = (
        f"<p>Signed in as <b>{escape(me.email)}</b>.</p>"
        f"<p>The CareerOS browser extension asks to:</p><ul>{can}</ul>"
        f"<p>Afterwards you go back to <b>{escape(host)}</b>.</p>"
        "<p>You can disconnect it at any time by signing out in the extension.</p>"
        f'<form method="post" action="/oauth/authorize">{hidden}'
        '<button name="decision" value="allow">Allow</button>'
        '<button name="decision" value="deny">Deny</button></form>'
    )
    # Chrome applies form-action to the redirect after the post, so the extension's own
    # (configured, exactly matched) origin must be allowed too.
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(auth.redirect_uri))
    return _page(
        "Connect the CareerOS extension?",
        body,
        form_to=origin if _ORIGIN.fullmatch(origin) else "",
    )


def _sign_in_page(public_url: str) -> Response:
    link = escape(f"{public_url.rstrip('/')}/sign-in")
    body = (
        "<p>Sign in to CareerOS in this browser first.</p>"
        f'<p><a href="{link}">Sign in to CareerOS</a></p>'
        "<p>Then connect the extension again.</p>"
    )
    return _page("Please sign in", body)


def _blocked() -> Response:
    body = "<p>This request was blocked for your safety. Start again from the extension.</p>"
    return _page("Request blocked", body, status=403)


def _page(title: str, body: str, *, status: int = 200, form_to: str = "") -> Response:
    """A plain page with no JavaScript. `body` must already be escaped."""
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{_STYLE}</style></head>"
        f"<body><main><h1>{escape(title)}</h1>{body}</main></body></html>"
    )
    form_action = f"'self' {form_to}".strip()
    csp = (
        "default-src 'none'; style-src 'unsafe-inline'; "
        f"form-action {form_action}; frame-ancestors 'none'; base-uri 'none'"
    )
    headers = {
        "Content-Security-Policy": csp,
        "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        **NO_STORE,
    }
    return HTMLResponse(html, status_code=status, headers=headers)
