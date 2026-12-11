"""Mail endpoints: connect Gmail read-only, its status, sync now, disconnect, the job-mail inbox
with its suggestions, reply drafts (to copy, or saved into Gmail Drafts), and the outbox of
automatic simple replies (founders only)."""

import hmac
import logging
from typing import Annotated
from uuid import UUID

import httpx2
import psycopg
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import RedirectResponse
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.identity.google import FLOW_SECONDS, GoogleError, identity_in, swap_code
from careeros_api.mail import gmail, inbox, outbox, service
from careeros_api.mail.schemas import (
    MailConnectOut,
    MailDraftIn,
    MailDraftOut,
    MailGmailDraftIn,
    MailGmailDraftOut,
    MailLinkIn,
    MailMessageDetailOut,
    MailMessageListOut,
    MailMessageOut,
    MailOutboxListOut,
    MailOutboxOut,
    MailPauseIn,
    MailStatusOut,
)
from careeros_api.mail.signals import MailCategory
from careeros_api.platform import limits
from careeros_api.platform.crypto import UnreadableError
from careeros_api.platform.errors import (
    AppError,
    ErrorOut,
    InvalidVersionError,
    MailNotConfiguredError,
    NotAllowedError,
)
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT

logger = logging.getLogger(__name__)

GMAIL_COOKIE = "__Host-gmail"
SETTINGS_PAGE = "/settings"
# What can really go wrong after the code swap; anything else is a bug and is not caught.
KNOWN_FAILURES = (GoogleError, AppError, psycopg.Error, httpx2.HTTPError, UnreadableError)

router = APIRouter(prefix="/api/v1/mail", tags=["mail"], responses={401: {"model": ErrorOut}})


def _pool(request: Request) -> AsyncConnectionPool:
    pool: AsyncConnectionPool = request.app.state.pool
    return pool


@router.post(
    "/connect/google",
    operation_id="connectGmail",
    responses={403: {"model": ErrorOut}, 503: {"model": ErrorOut}},
)
async def connect_gmail(
    request: Request,
    response: Response,
    who: Annotated[Principal, Depends(signed_in_write)],
    drafts: Annotated[
        bool,
        Query(description="Turn Save reply drafts to Gmail on: also ask for gmail.compose"),
    ] = False,
    auto_replies: Annotated[
        bool,
        Query(description="Automatic simple replies (founders only): also ask for gmail.send"),
    ] = False,
) -> MailConnectOut:
    """The Google page that asks to read this person's Gmail (gmail.readonly only, offline,
    PKCE); the web app opens it as a full-page visit. drafts=true also asks for gmail.compose,
    to put reply drafts in the person's Gmail Drafts (never to send). auto_replies=true also asks
    for gmail.send, for automatic simple replies. 403 not_allowed when the person's address is not
    on CAREEROS_GMAIL_ALLOWED_EMAILS (empty = nobody), or for auto_replies not on
    CAREEROS_AUTO_REPLY_ALLOWED_EMAILS; 503 not_configured without a Google client."""
    settings = request.app.state.settings
    if not settings.google_sign_in:
        raise MailNotConfiguredError
    if not await service.may_connect(_pool(request), settings, who):
        raise NotAllowedError
    if auto_replies and not await service.may_auto_reply(_pool(request), settings, who):
        raise NotAllowedError
    flow = gmail.new_flow(who.user_id, drafts, auto_replies)
    response.set_cookie(
        GMAIL_COOKIE,
        gmail.seal(request.app.state.secret, flow),
        max_age=FLOW_SECONDS,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",  # Google's redirect back is a top-level GET from another site.
    )
    return MailConnectOut(authorization_url=gmail.authorize_url(settings, flow))


@router.get(
    "/callback/google",
    operation_id="finishGmailConnect",
    status_code=302,
    response_class=RedirectResponse,
    responses={
        302: {
            "description": "To /settings?mail=connected (or mail=drafts_on, or"
            " mail=auto_replies_ready) or /settings?mail_error=<code>"
        }
    },
)
async def finish_gmail_connect(
    request: Request,
    code: Annotated[str | None, Query(max_length=2000)] = None,
    state: Annotated[str | None, Query(max_length=200)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    """Google sends the browser here. Connected: the refresh token is stored sealed and the browser
    goes to /settings?mail=connected, or mail=drafts_on when drafts were asked for and granted, or
    mail=auto_replies_ready when the send permission was asked for and granted. Otherwise
    /settings?mail_error= with one of not_configured, unauthenticated, acceptance_required,
    rate_limited, denied, bad_state, wrong_person, google_unavailable, bad_token, scope_missing,
    not_allowed, internal, drafts_not_granted (mail reading stays connected, drafts stay off), or
    send_not_granted (mail reading stays connected, no automatic reply can be turned on)."""
    try:
        done = await _connect(request, code, state, error)
    except GoogleError as exc:
        target = f"{SETTINGS_PAGE}?mail_error={exc.code}"
    except KNOWN_FAILURES as exc:  # a person lands here from Google; a 500 page strands them
        logger.warning("mail.connect_failed", extra={"error": type(exc).__name__})
        target = f"{SETTINGS_PAGE}?mail_error=internal"
    else:
        target = f"{SETTINGS_PAGE}?{done}"
    response = RedirectResponse(target, status_code=302)
    response.delete_cookie(GMAIL_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


async def _connect(request: Request, code: str | None, state: str | None, error: str | None) -> str:
    """The query that says how it went."""
    app = request.app
    settings = app.state.settings
    if not settings.google_sign_in:
        raise GoogleError("not_configured")
    try:
        who = await signed_in(request)
    except AppError as exc:
        raise GoogleError(exc.code) from exc
    if error is not None:
        raise GoogleError("denied")
    flow = gmail.unseal(app.state.secret, request.cookies.get(GMAIL_COOKIE))
    if flow is None or state is None or not hmac.compare_digest(state, flow.state) or not code:
        raise GoogleError("bad_state")
    if flow.user_id != str(who.user_id):
        raise GoogleError("wrong_person")
    http = app.state.google_http
    answer = await swap_code(settings, http, code, flow.verifier, gmail.callback_url(settings))
    try:
        grant = _granted(answer)
        found = await identity_in(settings, http, app.state.google_keys, answer, flow.nonce)
        if found.email not in settings.gmail_allowed_set:
            raise GoogleError("not_allowed")
        if flow.send:
            sends = await service.save_with_send(
                _pool(request), app.state.kek, who, found.email, *grant
            )
            # Without gmail.send the grant still reads mail: it is kept, never revoked.
            return "mail=auto_replies_ready" if sends else "mail_error=send_not_granted"
        if not flow.drafts:
            await service.save(_pool(request), app.state.kek, who, found.email, *grant)
            return "mail=connected"
        on = await service.save_with_drafts(_pool(request), app.state.kek, who, found.email, *grant)
    except KNOWN_FAILURES:
        # Not kept, so not left valid at Google either.
        await _revoke_unused(http, answer, who)
        raise
    # Without gmail.compose the grant still reads mail: it is kept, never revoked.
    return "mail=drafts_on" if on else "mail_error=drafts_not_granted"


async def _revoke_unused(
    http: httpx2.AsyncClient, answer: dict[str, object], who: Principal
) -> None:
    token = answer.get("refresh_token") or answer.get("access_token")
    if isinstance(token, str) and not await gmail.revoke(http, token):
        logger.warning("mail.revoke_failed", extra={"user_id": str(who.user_id)})


def _granted(answer: dict[str, object]) -> tuple[list[str], str]:
    """The scopes Google really granted (gmail.readonly must be one) and the refresh token."""
    scope, refresh_token = answer.get("scope"), answer.get("refresh_token")
    scopes = scope.split() if isinstance(scope, str) else []
    if gmail.READONLY not in scopes:
        raise GoogleError("scope_missing")
    if not isinstance(refresh_token, str) or not refresh_token:
        raise GoogleError("bad_token")
    return scopes, refresh_token


@router.get("/status", operation_id="getMailStatus")
async def get_mail_status(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> MailStatusOut:
    """Whether a mailbox is connected, which one, what Google allowed, and whether this person
    may connect one."""
    return await service.status(_pool(request), request.app.state.settings, who)


@router.delete("", operation_id="disconnectMail", status_code=204)
async def disconnect_mail(
    request: Request,
    who: Annotated[Principal, Depends(signed_in_write)],
    delete_data: Annotated[
        bool,
        Query(
            description="Also delete the job mail CareerOS kept and the jobs that came only from"
            " it; a job with an application stays"
        ),
    ] = False,
) -> Response:
    """Forgets the connection here and asks Google to revoke it; done here even when Google cannot
    be reached. Already disconnected: 204 too."""
    app = request.app
    await service.disconnect(_pool(request), app.state.kek, app.state.google_http, who, delete_data)
    return Response(status_code=204)


@router.post(
    "/sync",
    operation_id="syncMailNow",
    status_code=202,
    responses={409: {"model": ErrorOut}},
)
async def sync_mail_now(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> Response:
    """Read new mail now instead of at the next regular sync; it starts within seconds. Once a
    minute per person (429 rate_limited with Retry-After); 409 mail_not_connected without a
    mailbox, or when it must be connected again; 409 mail_paused while reading is paused."""
    limit = request.app.state.settings.limit_mail_sync_per_user
    await limits.enforce(request, "mail_sync:user", str(who.user_id), limit, limits.MINUTE)
    await service.request_sync(_pool(request), who)
    return Response(status_code=202)


@router.post(
    "/backfill",
    operation_id="readOlderMail",
    status_code=202,
    responses={409: {"model": ErrorOut}},
)
async def read_older_mail(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> Response:
    """Read the whole mail window again (24 months by default, received and sent, no drafts): a
    new listing, then a few hundred mails a run, shown as older_mail in the status. Mail already
    kept is skipped, so pressing it twice adds nothing, and mail this old never moves a stage by
    itself. Same limit and answers as sync (429 rate_limited, 409 mail_not_connected or
    mail_paused)."""
    limit = request.app.state.settings.limit_mail_sync_per_user
    await limits.enforce(request, "mail_backfill:user", str(who.user_id), limit, limits.MINUTE)
    await service.request_sync(_pool(request), who, older=True)
    return Response(status_code=202)


@router.patch(
    "", operation_id="updateMail", responses={403: {"model": ErrorOut}, 409: {"model": ErrorOut}}
)
async def update_mail(
    body: MailPauseIn, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> MailStatusOut:
    """Pause or resume mail reading, say how long kept job mail stays, turn drafts to Gmail,
    automatic simple replies or moving stages by mail on or off (cookie + CSRF). Paused: no
    syncs, no automatic reply is sent, and Sync now answers 409 mail_paused. keep_mail 90_days or
    1_year deletes kept mail that long after CareerOS stored it; until_deleted (the default) never
    deletes it. 409 mail_not_connected without a mailbox; 403 not_allowed for automatic replies
    off the founders list (turning them all off always works)."""
    changes = (
        body.paused,
        body.keep_mail,
        body.drafts_enabled,
        body.auto_reply_types,
        body.auto_reply_hold_minutes,
    )
    if any(v is not None for v in changes):
        await service.update(_pool(request), request.app.state.settings, who, body)
    if body.auto_move is not None:
        await service.set_auto_move(_pool(request), who, body.auto_move)
    return await service.status(_pool(request), request.app.state.settings, who)


INBOX_ERRORS: dict[int | str, dict[str, object]] = {
    403: {"model": ErrorOut},
    404: {"model": ErrorOut},
    429: {"model": ErrorOut},
}


@router.get("/messages", operation_id="listMailMessages", responses=INBOX_ERRORS)
async def list_mail_messages(
    request: Request,
    who: Annotated[Principal, Depends(signed_in)],
    category: MailCategory | None = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> MailMessageListOut:
    """The person's kept job mail, newest first, with each mail's open suggestions; never a
    body. 429 rate_limited with Retry-After when over the per-minute reads."""
    state = request.app.state
    return await inbox.messages(state.pool, state.kek, who, category, cursor, limit)


@router.get(
    "/messages/{mail_id}",
    operation_id="getMailMessage",
    responses={**INBOX_ERRORS, 409: {"model": ErrorOut}, 502: {"model": ErrorOut}},
)
async def get_mail_message(
    mail_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> MailMessageDetailOut:
    """One kept job mail with its text, as plain text. A vendor requirement opens from its
    stored text; any other mail is read again from Gmail now and not stored. An interview mail
    whose time is unclear carries the reason in interview_unclear. 404 not_found when
    it is not this person's, 404 mail_gone when Gmail no longer has it; 409 mail_not_connected
    (no mailbox, or Google refused it) or mail_paused; 502 upstream_unavailable when Gmail
    failed or is busy."""
    state = request.app.state
    google = inbox.Google(state.settings, state.google_http)
    return await inbox.message(state.pool, state.kek, google, who, mail_id)


@router.patch("/messages/{mail_id}", operation_id="updateMailMessage", responses=INBOX_ERRORS)
async def update_mail_message(
    mail_id: UUID,
    body: MailLinkIn,
    request: Request,
    who: Annotated[Principal, Depends(signed_in_write)],
) -> MailMessageOut:
    """Link the mail to one of your own applications, change the link, or remove it with null
    (cookie + CSRF). A linked interview mail's round can then be added. 404 not_found when the
    mail or the application is not yours. Returns the mail as it is now."""
    state = request.app.state
    return await inbox.link(state.pool, state.kek, who, mail_id, body.application_id)


@router.post(
    "/messages/{mail_id}/draft",
    operation_id="draftMailReply",
    responses={**INBOX_ERRORS, 409: {"model": ErrorOut}, 502: {"model": ErrorOut}},
)
async def draft_mail_reply(
    mail_id: UUID,
    body: MailDraftIn,
    request: Request,
    who: Annotated[Principal, Depends(signed_in_write)],
) -> MailDraftOut:
    """A short reply to copy (cookie + CSRF), built by CareerOS from what you saved: a rate only
    from your rate floor for the job's tax term, a work status only when you saved it with your
    OK, and "[please fill: ...]" for anything else. Never sent and not kept. 409
    draft_not_allowed with details.reason when the mail names an ID, tax or bank paper, comes from
    a sender to check, shows a scam sign, or is not recruiter, vendor or interview mail; other
    errors as for getMailMessage."""
    state = request.app.state
    google = inbox.Google(state.settings, state.google_http)
    return await inbox.draft(state.pool, state.kek, google, who, mail_id, body.interested)


@router.post(
    "/messages/{mail_id}/draft/gmail",
    operation_id="saveMailReplyToGmail",
    responses={**INBOX_ERRORS, 409: {"model": ErrorOut}, 502: {"model": ErrorOut}},
)
async def save_mail_reply_to_gmail(
    mail_id: UUID,
    body: MailGmailDraftIn,
    request: Request,
    who: Annotated[Principal, Depends(signed_in_write)],
) -> MailGmailDraftOut:
    """Put the reply into the person's Gmail Drafts folder (cookie + CSRF), as a reply in the
    mail's thread to the address it came from only, plain text, links taken out, no attachments.
    The person opens it in Gmail and sends it; CareerOS never sends and keeps nothing. Needs Save
    reply drafts to Gmail on (409 mail_scope_missing, also when Google refuses the draft). The
    reply rules decide again on the mail as it is now (409 draft_not_allowed with
    details.reason, as for draftMailReply). A daily limit per person (429 rate_limited with
    Retry-After); other errors as for getMailMessage."""
    state = request.app.state
    limit = state.settings.limit_gmail_drafts_per_user
    await limits.enforce(request, "gmail_draft:user", str(who.user_id), limit, limits.DAY)
    google = inbox.Google(state.settings, state.google_http)
    return await inbox.save_to_gmail(state.pool, state.kek, google, who, mail_id, body)


@router.post(
    "/suggestions/{suggestion_id}/confirm",
    operation_id="confirmMailSuggestion",
    responses={**INBOX_ERRORS, 409: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)
async def confirm_mail_suggestion(
    suggestion_id: UUID,
    request: Request,
    who: Annotated[Principal, Depends(signed_in_write)],
    if_match: Annotated[
        str | None,
        Header(
            max_length=20,
            description='For a stage move: the application\'s ETag you loaded, e.g. "3"',
        ),
    ] = None,
) -> MailMessageOut:
    """Do what the suggestion says (cookie + CSRF). stage: moves the application through the
    tracker; needs If-Match (422 without, 409 conflict when the application changed). round: adds
    the interview round to the mail's application (409 mail_not_linked without one). link: links
    the mail to that application. 409 suggestion_decided when it was confirmed or dismissed
    already. Returns the mail as it is now."""
    state = request.app.state
    version = _version(if_match) if if_match is not None else None
    return await inbox.confirm(state.pool, state.kek, who, suggestion_id, version)


@router.post(
    "/suggestions/{suggestion_id}/dismiss",
    operation_id="dismissMailSuggestion",
    responses={**INBOX_ERRORS, 409: {"model": ErrorOut}},
)
async def dismiss_mail_suggestion(
    suggestion_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> MailMessageOut:
    """Say no to the suggestion (cookie + CSRF); nothing else changes."""
    state = request.app.state
    return await inbox.dismiss(state.pool, state.kek, who, suggestion_id)


OUTBOX_ERRORS: dict[int | str, dict[str, object]] = {
    403: {"model": ErrorOut},
    404: {"model": ErrorOut},
    409: {"model": ErrorOut},
}


@router.get("/outbox", operation_id="listMailOutbox", responses=OUTBOX_ERRORS)
async def list_mail_outbox(
    request: Request,
    who: Annotated[Principal, Depends(signed_in)],
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> MailOutboxListOut:
    """The person's automatic replies, newest first: held (with the time they go and Undo), sent,
    undone and refused (with why). 403 not_allowed off the founders list."""
    state = request.app.state
    return await outbox.replies(state.pool, state.kek, state.settings, who, cursor, limit)


@router.post("/outbox/{outbox_id}/undo", operation_id="undoMailReply", responses=OUTBOX_ERRORS)
async def undo_mail_reply(
    outbox_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> MailOutboxOut:
    """Stop a held automatic reply (cookie + CSRF): it is never sent. 409 reply_not_held once it
    was sent, undone or refused; 404 not_found when it is not this person's; 403 not_allowed off
    the founders list."""
    state = request.app.state
    return await outbox.undo(state.pool, state.kek, state.settings, who, outbox_id)


@router.post(
    "/moves/{event_id}/undo",
    operation_id="undoMailMove",
    responses={**INBOX_ERRORS, 409: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)
async def undo_mail_move(
    event_id: UUID,
    request: Request,
    who: Annotated[Principal, Depends(signed_in_write)],
    if_match: Annotated[
        str | None,
        Header(max_length=20, description='The application\'s ETag you loaded, e.g. "3"'),
    ] = None,
) -> MailMessageOut:
    """Undo a stage move a mail made on its own (cookie + CSRF): the application goes back to
    the stage it had. Needs If-Match (422 without, 409 conflict when the application changed);
    404 not_found when the move is not yours, is older than 30 days, or is no longer the
    application's last move. Returns the mail as it is now."""
    state = request.app.state
    version = _version(if_match) if if_match is not None else None
    return await inbox.undo_move(state.pool, state.kek, who, event_id, version)


def _version(if_match: str) -> int:
    """Reads "3", W/"3" or 3."""
    # shortcut: third copy (applications/router.py, interviews/router.py); move all three into
    # platform/ in a refactor PR of its own.
    tag = if_match.strip().removeprefix("W/").strip('"')
    if not (tag.isascii() and tag.isdigit()):
        raise InvalidVersionError
    return int(tag)
