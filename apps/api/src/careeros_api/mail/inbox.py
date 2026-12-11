"""The job-mail inbox: keep a mail with its signals and its application, suggest what it means,
and let the person confirm or dismiss each suggestion.

A rejection, interview, offer or assessment mail suggests a stage move, and an interview invite
suggests a round. Only when the person turned on "move stages automatically" does a sure, forward
move happen during sync (signals.moves_on_its_own), with a reason and an Undo. Confirming a move
goes through the tracker's change_stage (the person is the actor; the If-Match version as on the
tracker) and the timeline row names the mail it came from. Mail text is untrusted: only a vendor
requirement's text is stored (sealed); any other mail is read again from Gmail when opened, and
it is returned as plain text only.
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import httpx2
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api import mailrules
from careeros_api.applications import (
    application_owner,
    applications_by_id,
    change_stage,
    on_applied,
)
from careeros_api.identity import Principal, account_of
from careeros_api.interviews import RoundIn, add_round
from careeros_api.jobs.requisitions import end_client
from careeros_api.jobs.schemas import TextFact
from careeros_api.jobs.service import pay_out, tax_terms_fact
from careeros_api.mail import drafts, outbox_repo, repo, signals
from careeros_api.mail import gmail as gmail_scopes
from careeros_api.mail.reader import (
    Fetched,
    Gmail,
    GmailBusyError,
    GmailError,
    ReconnectNeededError,
    access_token,
)
from careeros_api.mail.replies import ReplyFacts, reply_draft
from careeros_api.mail.reply_full import full_draft
from careeros_api.mail.repo import Scope
from careeros_api.mail.schemas import (
    DraftRtrHolder,
    InterviewProposalOut,
    MailDraftHint,
    MailDraftOut,
    MailGmailDraftIn,
    MailGmailDraftOut,
    MailMessageDetailOut,
    MailMessageListOut,
    MailMessageOut,
    MailMoveOut,
    MailSuggestionOut,
    MailUnderstoodOut,
)
from careeros_api.mailjobs import MailJob
from careeros_api.mailrules import ITEM_NAMES, InterviewProposal
from careeros_api.platform import crypto, legal_log
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    ConflictError,
    DraftNotAllowedError,
    InvalidVersionError,
    MailGoneError,
    MailNotConnectedError,
    MailNotLinkedError,
    MailPausedError,
    MailScopeMissingError,
    NotFoundError,
    SuggestionDecidedError,
    UpstreamUnavailableError,
)
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.profile import default_preferences
from careeros_api.profile.schemas import Preferences
from careeros_api.rtr import service as rtr_service
from careeros_api.settings import Settings

MAX_LINK_QUESTIONS = 3

# Mail received longer ago than this never moves a stage on its own (it is only suggested).
AUTO_MOVE_MAX_AGE = timedelta(days=7)


@dataclass(frozen=True)
class Kept:
    mail: Fetched
    jobs: list[MailJob]
    signals: signals.Signals


async def keep(conn: AsyncConnection, kek: Kek, who: Scope, kept: Kept) -> UUID | None:
    """Stores the mail linked to its application: the one an earlier mail of the thread is
    linked to, else the one application it matches. Two or more matches link none and ask.
    Returns the new row's id, or None when the mail was kept before."""
    linked = (
        await repo.thread_application(conn, who, kept.mail.thread_id)
        if kept.mail.thread_id
        else None
    )
    by_thread = linked is not None
    maybe: list[UUID] = []
    if linked is None:
        found = signals.matching(await repo.candidates(conn, who), kept.mail.rules)
        linked, maybe = (found[0], []) if len(found) == 1 else (None, found)
    mail_id = await repo.keep(conn, kek, who, kept.mail, kept.jobs, kept.signals, linked)
    if mail_id is None:
        return None
    # Words alone are not sure enough: only a thread already linked may move on its own.
    if linked is not None and not (
        by_thread and await _move_on_its_own(conn, who, mail_id, kept, linked)
    ):
        direction: signals.MailDirection = "sent" if kept.mail.sent else "received"
        sort = (kept.signals.category, direction)
        await _suggest_stage(conn, who, mail_id, sort, linked, kept.signals.vendor_submission)
    for application_id in maybe[:MAX_LINK_QUESTIONS]:
        values = {"id": uuid7(), "mail_id": mail_id, "kind": "link"}
        await repo.add_suggestion(conn, who, values | {"application_id": application_id})
    if kept.signals.interview is not None:
        await _suggest_round(conn, kek, who, mail_id, kept.signals.interview)
    return mail_id


async def _move_on_its_own(
    conn: AsyncConnection,
    who: Scope,
    mail_id: UUID,
    kept: Kept,
    application_id: UUID,
) -> bool:
    """With "move stages automatically" on and a sender with no warnings: a sure, forward move,
    by the system, on the timeline. False leaves it to a suggestion. A move already waiting for
    the person, or an interview earlier in the thread, makes it unsure: a wrong automatic
    rejection would hide a live job; so does a rejection before the person's warm-up is done."""
    found = kept.signals
    # Any flag holds the move, a weak one too: a weak flag alone still allows a reply draft (the
    # person reads and sends it), but a stage moves by itself only for a clean sender.
    if found.sender_flags or found.mailing or not await repo.auto_move(conn, who.user_id):
        return False
    # Mail read late (a backfill, or after a long stop) only suggests: the stage may have moved on.
    if kept.mail.message.date < datetime.now(UTC) - AUTO_MOVE_MAX_AGE:
        return False
    if found.category == "rejection" and (
        await repo.confirmed_rejections(conn, who) < signals.WARMUP_REJECTIONS
    ):
        return False
    if await repo.unsure(conn, who, application_id, kept.mail.thread_id or "", mail_id):
        return False
    app = (await applications_by_id(conn, who.workspace_id, [application_id])).get(application_id)
    target = (
        signals.moves_on_its_own(app.stage, found.category, found.vendor_submission)
        if app
        else None
    )
    if app is None or target is None:
        return False
    data = {"mail_id": str(mail_id), "category": found.category}
    result = await change_stage(
        conn, who.workspace_id, application_id, app.version, target, data=data, actor="system"
    )
    if result == "changed" and target == "applied":
        await on_applied(conn, who.workspace_id, who.user_id, application_id)
    return result == "changed"


async def _suggest_stage(
    conn: AsyncConnection,
    who: Scope,
    mail_id: UUID,
    sort: tuple[str, signals.MailDirection],
    application_id: UUID,
    vendor_submission: bool = False,
) -> None:
    """sort: the mail's category and direction."""
    current = await repo.application_stage(conn, who.workspace_id, application_id)
    stage = signals.stage_for(*sort, current, vendor_submission)
    if stage is None:
        return
    values = {"id": uuid7(), "mail_id": mail_id, "kind": "stage", "proposed_stage": stage}
    await repo.add_suggestion(conn, who, values | {"application_id": application_id})


async def _suggest_round(
    conn: AsyncConnection, kek: Kek, who: Scope, mail_id: UUID, proposal: InterviewProposal
) -> None:
    dek = await crypto.data_key(conn, kek, who.user_id)
    suggestion_id = uuid7()
    text = json.dumps(
        {
            "starts_at": proposal.starts_at.isoformat(),
            "ends_at": proposal.ends_at.isoformat() if proposal.ends_at else None,
            "time_zone": proposal.time_zone,
            "title": proposal.title,
            "place": proposal.place,
            "meeting_link": proposal.meeting_link,
            "organizer": proposal.organizer,
        }
    )
    sealed = repo.seal(dek, text, who, "mail_suggestions", "round_enc", suggestion_id)
    values = {"id": suggestion_id, "mail_id": mail_id, "kind": "round", "round_enc": sealed}
    await repo.add_suggestion(conn, who, values)


async def messages(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    category: str | None,
    cursor: str | None,
    limit: int,
) -> MailMessageListOut:
    """Newest first; never a body."""
    after = read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.page(conn, _scope(who), category, after, limit + 1)
        items = await _outs(conn, kek, who, rows[:limit])
    last = rows[limit - 1] if len(rows) > limit else None
    return MailMessageListOut(
        items=items,
        next_cursor=write_cursor(last["received_at"], last["id"]) if last else None,
    )


async def message(
    pool: AsyncConnectionPool,
    kek: Kek,
    google: Google,
    who: Principal,
    mail_id: UUID,
) -> MailMessageDetailOut:
    """One mail as plain text; an interview mail whose time is unclear also says why."""
    out, _, mail = await _read(pool, kek, google, who, mail_id)
    unclear = None
    if out.category == "interview":
        proposal, why = mailrules.propose_interview(mail)
        unclear = why[:200] if proposal is None else None
    return MailMessageDetailOut(
        **out.model_dump(),
        body=(body := mailrules.visible_text(mail)),
        interview_unclear=unclear,
        end_client_unknown=out.kind == "vendor_requirement" and end_client(body[:20_000]) is None,
    )


async def draft(
    pool: AsyncConnectionPool,
    kek: Kek,
    google: Google,
    who: Principal,
    mail_id: UUID,
    interested: bool,
) -> MailDraftOut:
    """A reply the person copies, built from the mail rules and what the person saved; nothing
    is stored or sent. The mail is read again now and the rules decide on that text: raises
    DraftNotAllowedError with the plain reason, and the errors of message()."""
    _, row, mail = await _read(pool, kek, google, who, mail_id)
    _may_draft(row, mail)
    return await _template(pool, kek, who, (row, mail), interested)


def draft_refusal(row: dict[str, Any], mail: mailrules.Message) -> str | None:
    """Why the reply rules refuse any reply to this mail, in plain words; None when they allow
    one. row: the kept mail's row; mail: the mail as read now."""
    allowed, reason = mailrules.may_draft(mail)
    # A vendor mail kept only its address: the flags read at sync saw its full sender. A weak
    # flag alone is only a note and leaves the draft (mailrules/senders.py).
    if allowed and (strong := signals.strong(row["sender_flags"])):
        allowed, reason = False, f"Check the sender first: {signals.warnings(strong)[0]}"
    return None if allowed else reason


def _may_draft(row: dict[str, Any], mail: mailrules.Message) -> None:
    if (reason := draft_refusal(row, mail)) is not None:
        raise DraftNotAllowedError(reason=reason)


async def _template(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    read: tuple[dict[str, Any], mailrules.Message],
    interested: bool,
) -> MailDraftOut:
    """read: the mail's row and the mail as read now."""
    row, mail = read
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        job = await repo.reply_job(conn, _scope(who), row["provider_id"], row["application_id"])
        prefs = Preferences.model_validate(
            await default_preferences(conn, kek, who.workspace_id) or {}
        )
        _, name = await account_of(conn, who.user_id)
        holders = await _rtr_holders(conn, who, job)
    facts = replace(_reply_facts(row, mail, job, prefs, name), interested=interested)
    found = reply_draft(facts)
    hints = [MailDraftHint(field=h.field, text=h.text) for h in found.hints]
    full = (
        await full_draft(pool, kek, who, mail, prefs)
        if interested and facts.kind == "vendor"
        else None
    )
    return MailDraftOut(
        text=found.text, used=found.used, hints=hints, rtr_holders=holders, full=full
    )


async def _rtr_holders(
    conn: AsyncConnection, who: Principal, job: dict[str, Any] | None
) -> list[DraftRtrHolder]:
    """CO-RTR-02: the RTRs already given for the job this mail is about, shown before replying."""
    if job is None:
        return []
    # A vendor mail's job holds the end client it names as its company; for an agency posting the
    # likeness check reads the posting's own "End client:" line, so the company is only a hint.
    found = await rtr_service.holders_for_job(
        conn, who.workspace_id, job["id"], job["title"], job["company"]
    )
    return [
        DraftRtrHolder(
            vendor=r["vendor"],
            end_client=r["end_client"],
            signed_at=r["signed_at"],
            sure=how == "block",
        )
        for r, how in found
    ]


def _reply_facts(
    row: dict[str, Any],
    mail: mailrules.Message,
    job: dict[str, Any] | None,
    prefs: Preferences,
    name: str | None,
) -> ReplyFacts:
    facts: dict[str, Any] = (job or {}).get("facts") or {}
    terms = facts.get("tax_terms", {}).get("value")
    full_time = facts.get("employment_type", {}).get("value") == "full_time"
    category = mailrules.classify(mail).category
    vendor = row["kind"] == "vendor_requirement" or category == "vendor_requirement"
    return ReplyFacts(
        kind="vendor" if vendor else "interview" if category == "interview" else "outreach",
        interested=True,
        mail_text=mailrules.unquoted(mailrules.visible_text(mail)),
        title=job["title"] if job else None,
        end_client=job["company"] if job else None,
        job_states_rate=facts.get("pay", {}).get("value", "unknown") != "unknown",
        job_terms=(*(terms if isinstance(terms, list) else []), *(["full_time"] * full_time)),
        floors=tuple(prefs.rate_floors),
        work_status=prefs.work_status if prefs.work_status_consent else None,
        name=name,
    )


async def _read(
    pool: AsyncConnectionPool, kek: Kek, google: Google, who: Principal, mail_id: UUID
) -> tuple[MailMessageOut, dict[str, Any], mailrules.Message]:
    """A vendor requirement from its sealed text, any other mail read again from Gmail now and
    never stored. Raises MailNotConnectedError (no mailbox, or Google refused it: then it is
    marked as needing a reconnect), MailPausedError, MailGoneError (no longer in Gmail) or
    UpstreamUnavailableError (Gmail failed or is busy)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        out, row = await _one(conn, kek, who, mail_id)
        if row["body_enc"]:
            dek = await crypto.data_key(conn, kek, who.user_id)
            body = repo.unseal(
                dek, row["body_enc"], _scope(who), "mail_messages", "body_enc", mail_id
            )
            mail = mailrules.Message(row["from_address"], row["subject"], body)
            return out, row, mail
        mailbox = await repo.account(conn, kek, _scope(who))
        if mailbox is None:
            raise MailPausedError if await repo.paused(conn, _scope(who)) else MailNotConnectedError
    return out, row, await _from_gmail(pool, google, who, mailbox.refresh_token, row["provider_id"])


@dataclass(frozen=True)
class Google:
    settings: Settings
    http: httpx2.AsyncClient


async def _no_wait(_: float) -> None:
    raise GmailBusyError  # the person is waiting: say Gmail is busy at once instead of retrying


@asynccontextmanager
async def _gmail_calls(pool: AsyncConnectionPool, who: Principal) -> AsyncIterator[None]:
    """Gmail's failures as the person's errors. No transaction is open during the calls."""
    try:
        yield
    except ReconnectNeededError:
        async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
            run = {"result": "reconnect", "at": datetime.now(UTC).isoformat()}
            await repo.needs_reconnect(conn, _scope(who), run)
        raise MailNotConnectedError from None
    except drafts.ScopeMissingError:
        raise MailScopeMissingError from None
    except GmailBusyError, GmailError, httpx2.HTTPError:
        raise UpstreamUnavailableError from None


async def _from_gmail(
    pool: AsyncConnectionPool, google: Google, who: Principal, token: str, provider_id: str
) -> mailrules.Message:
    async with _gmail_calls(pool, who):
        gmail = Gmail(
            google.http, await access_token(google.settings, google.http, token), _no_wait
        )
        fetched = await gmail.message(provider_id)
    if fetched is None:
        raise MailGoneError
    return fetched.rules


async def save_to_gmail(
    pool: AsyncConnectionPool,
    kek: Kek,
    google: Google,
    who: Principal,
    mail_id: UUID,
    reply: MailGmailDraftIn,
) -> MailGmailDraftOut:
    """The reply as a draft in the person's Gmail, in the mail's thread, to the address the mail
    came from only. Raises MailScopeMissingError when drafts are off or Google has not granted
    them, the errors of draft() (the rules decide again on the mail as it is now), and
    MailGoneError when Gmail no longer has the mail. Never sends; nothing is kept here."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _one(conn, kek, who, mail_id)
        if not await repo.drafts_on(conn, _scope(who), gmail_scopes.COMPOSE):
            raise MailScopeMissingError
        mailbox = await repo.account(conn, kek, _scope(who))
        if mailbox is None:
            raise MailPausedError if await repo.paused(conn, _scope(who)) else MailNotConnectedError
    _, row, mail = await _read(pool, kek, google, who, mail_id)
    _may_draft(row, mail)
    text = reply.text
    if text is not None:
        await _taken_over(pool, who, mail_id)
    if text is None:
        text = (await _template(pool, kek, who, (row, mail), reply.interested)).text
    async with _gmail_calls(pool, who):
        token = await access_token(google.settings, google.http, mailbox.refresh_token)
        gmail = Gmail(google.http, token, _no_wait)
        found = await drafts.original(gmail, row["provider_id"])
        if found is None:
            raise MailGoneError
        thread_id, message_id = found
        raw = drafts.reply(row["from_address"], row["subject"], text, message_id)
        if raw is None:
            raise DraftNotAllowedError(reason="The sender's address cannot be read.")
        draft_id = await drafts.create(gmail, raw, thread_id)
    await legal_log.record(
        "mail.draft_saved",
        "ok",
        actor_id=who.user_id,
        workspace_id=who.workspace_id,
        object_type="mail_message",
        object_id=mail_id,
    )
    return MailGmailDraftOut(draft_id=draft_id, open_url=drafts.DRAFTS_LINK)


async def _taken_over(pool: AsyncConnectionPool, who: Principal, mail_id: UUID) -> None:
    """The person wrote their own reply: an automatic reply still held for this mail never goes."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        stopped = await outbox_repo.stop_for_mail(conn, _scope(who), mail_id, "refused", "edited")
    if stopped is not None:
        await legal_log.record(
            "mail.auto_reply_refused",
            "denied",
            actor_id=who.user_id,
            workspace_id=who.workspace_id,
            object_type="mail_outbox",
            object_id=stopped,
        )


async def confirm(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, suggestion_id: UUID, version: int | None
) -> MailMessageOut:
    """stage: moves the application (version = the If-Match of the application, as on the
    tracker). link: links the mail. round: adds the round to the mail's application through the
    interviews service; the suggestion counts as confirmed only once the round is there."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await _open_suggestion(conn, who, suggestion_id)
        if found["kind"] != "round":
            await _apply(conn, who, found, version)
            await repo.decide(conn, _scope(who), suggestion_id, "confirmed")
            return (await _one(conn, kek, who, found["mail_id"]))[0]
        mail = await repo.one(conn, _scope(who), found["mail_id"])
        if mail is None or mail["application_id"] is None:
            raise MailNotLinkedError
        form = _round_form(await _proposal(conn, kek, who, found))
    # Its own transaction; the same round twice is one round, so a retry adds nothing.
    await add_round(pool, kek, who, mail["application_id"], form)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.decide(conn, _scope(who), suggestion_id, "confirmed")
        return (await _one(conn, kek, who, found["mail_id"]))[0]


async def _apply(
    conn: AsyncConnection, who: Principal, found: dict[str, Any], version: int | None
) -> None:
    if found["kind"] == "stage":
        await _move(conn, who, found, version)
        return
    mail_id, application_id = found["mail_id"], found["application_id"]
    await repo.link(conn, _scope(who), mail_id, application_id)
    mail = await repo.one(conn, _scope(who), mail_id)
    if mail is not None:
        sort = (mail["category"], mail["direction"])
        await _suggest_stage(conn, _scope(who), mail_id, sort, application_id)


async def link(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    mail_id: UUID,
    application_id: UUID | None,
) -> MailMessageOut:
    """The person's own pick: links the mail to one of their own applications (as a confirmed
    link question does, with the move it may suggest), or unlinks it with None. Another person's
    application is NotFoundError, as is a mail that is not theirs."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        mail = await repo.one(conn, _scope(who), mail_id)
        if mail is None:
            raise NotFoundError
        # Same rule as the matcher: only the mail owner's own applications, never a member's.
        if application_id is not None and (
            await application_owner(conn, who.workspace_id, application_id) != who.user_id
        ):
            raise NotFoundError
        await repo.link(conn, _scope(who), mail_id, application_id)
        if application_id is not None:
            sort = (mail["category"], mail["direction"])
            await _suggest_stage(conn, _scope(who), mail_id, sort, application_id)
        return (await _one(conn, kek, who, mail_id))[0]


async def dismiss(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, suggestion_id: UUID
) -> MailMessageOut:
    """Changes nothing but the suggestion."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await _open_suggestion(conn, who, suggestion_id)
        await repo.decide(conn, _scope(who), suggestion_id, "dismissed")
        return (await _one(conn, kek, who, found["mail_id"]))[0]


async def _open_suggestion(
    conn: AsyncConnection, who: Principal, suggestion_id: UUID
) -> dict[str, Any]:
    found = await repo.suggestion(conn, _scope(who), suggestion_id)
    if found is None:
        raise NotFoundError
    if found["status"] != "proposed":
        raise SuggestionDecidedError
    return found


async def _move(
    conn: AsyncConnection, who: Principal, found: dict[str, Any], version: int | None
) -> None:
    if version is None:
        raise InvalidVersionError
    result = await change_stage(
        conn,
        who.workspace_id,
        found["application_id"],
        version,
        found["proposed_stage"],
        data={"mail_id": str(found["mail_id"])},
    )
    if result == "missing":
        raise NotFoundError
    if result == "stale":
        raise ConflictError


async def undo_move(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, event_id: UUID, version: int | None
) -> MailMessageOut:
    """Puts the application back where it was before a move by mail; the person is the actor
    and nothing is sent anywhere. The mail suggests nothing more."""
    if version is None:
        raise InvalidVersionError
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.move(conn, _scope(who), event_id)
        if found is None:
            raise NotFoundError
        result = await change_stage(
            conn,
            who.workspace_id,
            found["application_id"],
            version,
            found["from_stage"],
            data={"mail_id": str(found["mail_id"]), "undo_of": str(event_id)},
        )
        if result == "stale":
            raise ConflictError
        return (await _one(conn, kek, who, found["mail_id"]))[0]


def _round_form(proposal: InterviewProposalOut) -> RoundIn:
    return RoundIn(
        round_type="other",
        format="video" if proposal.meeting_link else None,
        starts_at=proposal.starts_at,
        ends_at=proposal.ends_at,
        other_tz=proposal.time_zone,
        with_whom=(proposal.organizer or "")[:200] or None,
        location=(proposal.place or "")[:200] or None,
        meeting_link=proposal.meeting_link,
        notes=proposal.title,
    )


async def _proposal(
    conn: AsyncConnection, kek: Kek, who: Principal, row: dict[str, Any]
) -> InterviewProposalOut:
    dek = await crypto.data_key(conn, kek, who.user_id)
    text = repo.unseal(
        dek, row["round_enc"], _scope(who), "mail_suggestions", "round_enc", row["id"]
    )
    return InterviewProposalOut.model_validate_json(text)


async def _one(
    conn: AsyncConnection, kek: Kek, who: Principal, mail_id: UUID
) -> tuple[MailMessageOut, dict[str, Any]]:
    row = await repo.one(conn, _scope(who), mail_id)
    if row is None:
        raise NotFoundError
    return (await _outs(conn, kek, who, [row]))[0], row


async def _outs(
    conn: AsyncConnection, kek: Kek, who: Principal, rows: list[dict[str, Any]]
) -> list[MailMessageOut]:
    found = await repo.open_suggestions(conn, _scope(who), [r["id"] for r in rows])
    moved = {m["mail_id"]: m for m in await repo.moves(conn, _scope(who), [r["id"] for r in rows])}
    wanted = {r["application_id"] for r in [*rows, *found] if r["application_id"]}
    apps = await applications_by_id(conn, who.workspace_id, list(wanted))
    by_mail: dict[UUID, list[MailSuggestionOut]] = {}
    for s in found:
        by_mail.setdefault(s["mail_id"], []).append(
            MailSuggestionOut(
                id=s["id"],
                kind=s["kind"],
                application=apps.get(s["application_id"]) if s["application_id"] else None,
                proposed_stage=s["proposed_stage"],
                interview=await _proposal(conn, kek, who, s) if s["round_enc"] else None,
            )
        )
    return [
        MailMessageOut(
            id=r["id"],
            received_at=r["received_at"],
            direction=r["direction"],
            last_contact_at=r["last_contact_at"],
            from_address=r["from_address"],
            subject=r["subject"],
            category=r["category"],
            reason=r["reason"],
            kind=r["kind"],
            sender_warnings=signals.warnings(r["sender_flags"]),
            document_mention=ITEM_NAMES.get(r["document_item"] or ""),
            application=apps.get(r["application_id"]) if r["application_id"] else None,
            suggestions=by_mail.get(r["id"], []),
            moved=MailMoveOut.model_validate(moved[r["id"]]) if r["id"] in moved else None,
            understood=_understood(r["vendor_facts"]),
        )
        for r in rows
    ]


def _understood(facts: dict[str, Any] | None) -> MailUnderstoodOut | None:
    if not facts:
        return None
    client = facts.get("company_as_given")
    end_client = (
        TextFact(value=client.get("value"), quote=client.get("quote"))
        if isinstance(client, dict) and client.get("value")
        else None
    )
    return MailUnderstoodOut(
        tax_terms=tax_terms_fact(facts.get("tax_terms")),
        pay=pay_out(facts.get("pay")),
        end_client=end_client,
    )


def _scope(who: Principal) -> Scope:
    return Scope(who.workspace_id, who.user_id)
