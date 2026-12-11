"""Error responses: a stable code the client can switch on, plus a message for people.

Each code is one AppError subclass; one handler turns them all into the same JSON body.
"""

from typing import Any, ClassVar
from uuid import uuid7

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}
    request_id: str


class ErrorOut(BaseModel):
    error: ErrorBody


class AppError(Exception):
    status: ClassVar[int] = 500
    code: ClassVar[str] = "internal"
    message: ClassVar[str] = "Something went wrong on our side."

    def __init__(self, headers: dict[str, str] | None = None, **details: Any) -> None:
        super().__init__(self.code)
        self.headers = headers or {}
        self.details = details


class IdempotencyKeyRequiredError(AppError):
    status = 400
    code = "idempotency_key_required"
    message = "Send an Idempotency-Key header (a UUID) so a repeated click does nothing twice."


class IdempotencyKeyReusedError(AppError):
    status = 422
    code = "idempotency_key_reused"
    message = "This Idempotency-Key was already used for a different request."


class ConsentRequiredError(AppError):
    """details.field names the consent to send as true (work_status_consent, phone_consent)."""

    status = 422
    code = "consent_required"
    message = "Saving your work status or phone number needs your OK first."


class NotBuiltError(AppError):
    """The contract exists so the web app can be built against it; the work behind it does not."""

    status = 501
    code = "not_built"
    message = "This part of CareerOS is not built yet."


class NotFoundError(AppError):
    """Missing, or belongs to another workspace. We never say which."""

    status = 404
    code = "not_found"
    message = "We could not find that."


class UnauthenticatedError(AppError):
    status = 401
    code = "unauthenticated"
    message = "Please sign in."


class InsufficientScopeError(AppError):
    """A bearer token without the scope this endpoint needs (WWW-Authenticate names it)."""

    status = 403
    code = "insufficient_scope"
    message = "This app was not allowed to do that. Connect it again and allow it."


class AcceptanceRequiredError(AppError):
    """The person has not yet confirmed 18+ and accepted the current terms and privacy notice."""

    status = 403
    code = "acceptance_required"
    message = "Please confirm you are 18 or older and accept the terms and privacy notice first."


class StaleNoticeError(AppError):
    """details name the current terms_version and privacy_version."""

    status = 422
    code = "validation_failed"
    message = "The terms or privacy notice changed. Reload the page and read the new version."


class LinkExpiredError(AppError):
    status = 400
    code = "magic_link_used_or_expired"
    message = "This sign-in link was already used or has expired. Ask for a new one."


class ResumeRequiredError(AppError):
    status = 409
    code = "resume_required"
    message = "Upload a resume with text first: jobs are matched to it."


class NotConfiguredError(AppError):
    """This server was started without the settings this feature needs."""

    status = 503
    code = "not_configured"
    message = "This sign-in option is not set up on this server."


class MatchNotConfiguredError(NotConfiguredError):
    message = "Matching jobs to your resume is not set up on this server."


class MailNotConfiguredError(NotConfiguredError):
    message = "Connecting Gmail is not set up on this server."


class NotAllowedError(AppError):
    """Open only to a list of people for now (for example Gmail: the founders)."""

    status = 403
    code = "not_allowed"
    message = "This is not open to your account yet."


class MailNotConnectedError(AppError):
    """The action needs a connected mailbox that Google still accepts."""

    status = 409
    code = "mail_not_connected"
    message = "Connect Gmail first (or connect it again) in Settings."


class MailScopeMissingError(AppError):
    """Drafts to Gmail are off, or Google has not given CareerOS the permission to make drafts."""

    status = 409
    code = "mail_scope_missing"
    message = "Turn on Save reply drafts to Gmail in Settings first."


class MailPausedError(AppError):
    """The person paused mail reading."""

    status = 409
    code = "mail_paused"
    message = "Mail reading is paused. Turn it back on in Settings first."


class CsrfFailedError(AppError):
    status = 403
    code = "csrf_failed"
    message = "This request was blocked for your safety. Reload the page and try again."


class ApplicationHasHistoryError(AppError):
    status = 409
    code = "application_has_history"
    message = (
        "This job has history now (a step, a note, an interview or mail), so it stays in"
        " Applications. Move it to Withdrawn instead."
    )


class ConflictError(AppError):
    """Someone changed it after you loaded it (If-Match version is old)."""

    status = 409
    code = "conflict"
    message = "This changed in another tab or device. Reload to see the latest."


class AlertCapReachedError(AppError):
    status = 409
    code = "alert_cap_reached"
    message = "You have 20 alerts. Pause one first."


class ViewCapReachedError(AppError):
    status = 409
    code = "view_cap_reached"
    message = "You have 30 saved views. Delete one first."


class FastLaneTakenError(AppError):
    status = 409
    code = "fast_lane_taken"
    message = "Another saved search is your Fast lane. Turn that one off first."


class RtrConflictError(AppError):
    """details: rtr_id, vendor, end_client, signed_at of the RTR that already holds the opening, and
    can_override: false when it is the same job or opening (a reason never skips that)."""

    status = 409
    code = "rtr_conflict"
    message = (
        "Another vendor holds your RTR for this opening, or for one that looks the same. "
        "A second submission can get you rejected."
    )


class UndoWindowPassedError(AppError):
    status = 409
    code = "undo_window_passed"
    message = "The time to undo this has passed."


class WatchCapReachedError(AppError):
    status = 422
    code = "validation_failed"
    message = "You watch 50 names. Remove one first."


class TooManySkillsError(AppError):
    status = 422
    code = "validation_failed"
    message = "Your profile has 100 skills. Remove one first."


class InvalidVersionError(AppError):
    status = 422
    code = "validation_failed"
    message = 'The If-Match header must be the version you loaded, for example "3".'


class InvalidCursorError(AppError):
    status = 422
    code = "validation_failed"
    message = "This page link is not valid any more. Start the list again."


class UnknownBoardError(AppError):
    status = 422
    code = "validation_failed"
    message = (
        "CareerOS cannot read that link yet. Use a public Greenhouse, Lever, Ashby, Workday,"
        " Workable, Recruitee or SmartRecruiters board link."
    )


class BoardPausedError(AppError):
    status = 409
    code = "board_paused"
    message = "This board is paused. Resume it first."


class NothingToCaptureError(AppError):
    status = 422
    code = "validation_failed"
    message = "Send the job's title or its text."


class UrlNotAllowedError(AppError):
    status = 422
    code = "url_not_allowed"
    message = "We can't open that link. Check that it is a normal public web address."


class PayloadTooLargeError(AppError):
    status = 413
    code = "payload_too_large"
    message = "That is too large."


class UpstreamTimeoutError(AppError):
    status = 504
    code = "upstream_timeout"
    message = "The other site took too long to answer."


class RateLimitedError(AppError):
    """The Retry-After header gives the seconds until the window ends."""

    status = 429
    code = "rate_limited"
    message = "Too many requests. Please wait a little and try again."


class UsageLimitReachedError(AppError):
    """A daily or monthly count limit is used up; details.resets_at says when it starts again."""

    status = 429
    code = "usage_limit_reached"
    message = "You have used your limit for this. Settings shows when it starts again."


class AiNotAllowedForJobError(AppError):
    """This job's board does not allow its text in AI tools (Remote OK: the owner's rule)."""

    status = 409
    code = "ai_not_allowed_for_job"
    message = "This job's board does not allow its text in AI tools. Apply to it yourself."


class AiPausedError(AppError):
    """The person paused AI; nothing calls the AI until they turn it back on."""

    status = 409
    code = "ai_paused"
    message = "AI is paused. Turn it back on in Settings first."


class AiNotConfiguredError(NotConfiguredError):
    message = "This is not switched on on the server yet (it needs an AI key)."


RETRY_AFTER = {
    "Retry-After": {"description": "Seconds to wait first", "schema": {"type": "integer"}}
}
RATE_LIMITED: dict[str, Any] = {
    "model": ErrorOut,
    "description": "Too many requests (rate_limited)",
    "headers": RETRY_AFTER,
}
# For signed-in routes: each call counts toward the person's reads or writes for the minute.
COUNTED: dict[int | str, dict[str, Any]] = {429: RATE_LIMITED}


class UnsupportedMediaTypeError(AppError):
    status = 415
    code = "unsupported_media_type"
    message = "We can't read that kind of file."


def request_id_of(request: Request) -> str:
    """One id per request, shared by its error body and its legal-log rows."""
    found = getattr(request.state, "request_id", None)
    if not isinstance(found, str):
        found = request.state.request_id = f"req_{uuid7().hex}"
    return found


def error_response(
    status: int,
    code: str,
    message: str,
    details: dict[str, Any],
    headers: dict[str, str] | None = None,
    request_id: str | None = None,
) -> JSONResponse:
    body = ErrorBody(
        code=code, message=message, details=details, request_id=request_id or f"req_{uuid7().hex}"
    )
    return JSONResponse(ErrorOut(error=body).model_dump(), status_code=status, headers=headers)


def install(app: FastAPI) -> None:
    async def on_app_error(request: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, AppError):
            raise exc
        return error_response(
            exc.status, exc.code, exc.message, exc.details, exc.headers, request_id_of(request)
        )

    async def on_validation(request: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, RequestValidationError):
            raise exc
        fields = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return error_response(
            422,
            "validation_failed",
            "Some fields are not valid.",
            {"fields": fields},
            request_id=request_id_of(request),
        )

    app.add_exception_handler(AppError, on_app_error)
    app.add_exception_handler(RequestValidationError, on_validation)


class MailNotLinkedError(AppError):
    """The suggestion needs the mail to be linked to an application first."""

    status = 409
    code = "mail_not_linked"
    message = "Link this mail to an application first."


class SuggestionDecidedError(AppError):
    """The suggestion was confirmed or dismissed already (another tab, a double click)."""

    status = 409
    code = "suggestion_decided"
    message = "This suggestion was already confirmed or dismissed. Reload to see the latest."


class MailGoneError(AppError):
    """The mail is no longer in the person's Gmail (deleted there)."""

    status = 404
    code = "mail_gone"
    message = "This mail is no longer in your Gmail."


class DraftNotAllowedError(AppError):
    """details.reason says why in plain words (for example: it mentions the person's passport)."""

    status = 409
    code = "draft_not_allowed"
    message = "CareerOS offers no reply draft for this mail; answer it yourself."


class LevelAboveCeilingError(AppError):
    """The task's ceiling is fixed in code; details.ceiling says how high it may go."""

    status = 422
    code = "level_above_ceiling"
    message = "This task cannot go that high. Pick a lower level."


class LevelNeedsEvidenceError(AppError):
    """CO-AUTO-03: higher levels need clean runs plus one tap; details.allowed is the top."""

    status = 422
    code = "level_needs_evidence"
    message = "This task needs a record of clean runs before it can go higher."


class UpstreamUnavailableError(AppError):
    """The other service (for example Gmail) failed or asked us to slow down."""

    status = 502
    code = "upstream_unavailable"
    message = "Gmail did not answer. Try again in a minute."


class MailSendScopeMissingError(MailScopeMissingError):
    """Automatic replies need Google's send permission (gmail.send) first."""

    message = "Allow CareerOS to send replies in Google first (Settings, Mail)."


class ReplyNotHeldError(AppError):
    """The automatic reply is no longer waiting: it was sent, undone or refused already."""

    status = 409
    code = "reply_not_held"
    message = "This reply is no longer waiting, so it cannot be undone. Reload to see it."


class UnknownTimeZoneError(AppError):
    """The zone is a real name, but the database cannot use it (its list differs a little)."""

    status = 422
    code = "validation_failed"
    message = "CareerOS cannot use this time zone. Pick another one."


class PageNotReadableError(AppError):
    """A link alone gave no job: not a job page, blocked, behind a sign-in, or gone."""

    status = 422
    code = "page_not_readable"
    message = "We could not read that page. Paste the job text instead."
