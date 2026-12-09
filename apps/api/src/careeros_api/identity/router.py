"""Sign-in endpoints. The session lives in an HttpOnly cookie; writes also need the CSRF token."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import service
from careeros_api.identity.schemas import EmailStartIn, EmailVerifyIn, MeOut
from careeros_api.identity.service import Principal
from careeros_api.identity.tokens import csrf_token, csrf_valid
from careeros_api.platform.errors import CsrfFailedError, ErrorOut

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


async def signed_in(request: Request) -> Principal:
    return await service.principal_from_cookie(_pool(request), request.cookies.get(SESSION_COOKIE))


async def signed_in_write(
    request: Request, principal: Annotated[Principal, Depends(signed_in)]
) -> Principal:
    """Cookie writes: the CSRF header must match its cookie and be signed for this session."""
    _refuse_cross_site(request)
    token = request.headers.get("x-csrf-token", "")
    if token != request.cookies.get(CSRF_COOKIE) or not csrf_valid(
        request.app.state.secret, principal.session_hash, token
    ):
        raise CsrfFailedError
    return principal


@router.post("/auth/email/start", operation_id="startEmailSignIn", status_code=202)
async def start_email_sign_in(body: EmailStartIn, request: Request) -> Response:
    """Always 202, so nobody can learn which addresses have an account."""
    _refuse_cross_site(request)
    app = request.app
    await service.send_magic_link(_pool(request), app.state.settings, app.state.mailer, body.email)
    return Response(status_code=202)


@router.post("/auth/email/verify", operation_id="verifyEmailSignIn")
async def verify_email_sign_in(body: EmailVerifyIn, request: Request, response: Response) -> MeOut:
    _refuse_cross_site(request)
    pool = _pool(request)
    new = await service.sign_in_with_link(
        pool, request.app.state.settings, body.token, request.headers.get("user-agent")
    )
    _set_cookie(response, SESSION_COOKIE, new.cookie_value, http_only=True)
    signed = csrf_token(request.app.state.secret, new.principal.session_hash)
    _set_cookie(response, CSRF_COOKIE, signed, http_only=False)
    return await service.get_me(pool, new.principal)


@router.post("/auth/logout", operation_id="signOut", status_code=204)
async def sign_out(
    request: Request, principal: Annotated[Principal, Depends(signed_in_write)]
) -> Response:
    await service.sign_out(_pool(request), principal)
    response = Response(status_code=204)
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=True)
    return response


@router.get("/api/v1/me", operation_id="getMe")
async def get_me(request: Request, principal: Annotated[Principal, Depends(signed_in)]) -> MeOut:
    return await service.get_me(_pool(request), principal)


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
