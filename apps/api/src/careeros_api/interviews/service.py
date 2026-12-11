"""Interview rounds on applications: add, read, list, change, remove, and the upcoming list.

Who the user meets, where, the meeting link and the notes are sealed together with the data key
of the application's owner (platform/crypto.py) and opened only here.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import application_owner, jobs_of, round_added, timeline
from careeros_api.bench.card import build as build_card
from careeros_api.evidence.case_studies import list_case_studies
from careeros_api.evidence.service import list_evidence
from careeros_api.identity import Principal
from careeros_api.interviews import after, ics, prep, repo, vendor_card
from careeros_api.interviews import task_check as task_check_rules
from careeros_api.interviews.schemas import (
    PRIVATE,
    REQUIRED,
    AfterRoundOut,
    InterviewListOut,
    InterviewOut,
    PrepOut,
    QuestionReviewIn,
    RoundClashOut,
    RoundIn,
    RoundListOut,
    RoundOut,
    RoundUpdateIn,
    TaskCheckOut,
)
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    UrlNotAllowedError,
)
from careeros_api.platform.net import check_link
from careeros_api.profile.service import card_facts
from careeros_api.rtr.service import list_rtrs


class RoundNotValidError(AppError):
    """Same body as a request validation error, for rules that need more than one field."""

    status = 422
    code = "validation_failed"
    message = "Some fields are not valid."

    def __init__(self, field: str, msg: str) -> None:
        super().__init__(fields=[{"loc": ["body", field], "msg": msg}])


async def add(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, application_id: UUID, body: RoundIn
) -> tuple[RoundOut, bool]:
    """Returns the round and whether it is new: the same type at the same moment is one round."""
    values = body.model_dump() | {"debrief": None, "checklist": []}
    _check(values)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await application_owner(conn, who.workspace_id, application_id)
        if owner != who.user_id:  # another member's application: as if it were not there
            raise NotFoundError
        dek = await crypto.data_key(conn, kek, owner)
        where = (who.workspace_id, owner, uuid7())
        values |= {
            "id": where[2],
            "workspace_id": who.workspace_id,
            "user_id": owner,
            "application_id": application_id,
            "private_enc": _seal(dek, where, values),
        }
        if await repo.insert(conn, values):
            row = await repo.get(conn, who.workspace_id, who.user_id, where[2])
            created = True
            await round_added(conn, who.workspace_id, application_id, where[2])
        else:
            row = await repo.find_same(conn, who.workspace_id, who.user_id, values)
            created = False
        if row is None:
            raise RuntimeError("round vanished between insert and select")
        made = await _opened(conn, kek, who.workspace_id, row)
        await _add_clashes(conn, who.workspace_id, [made])
        return made, created


async def get(pool: AsyncConnectionPool, kek: Kek, who: Principal, round_id: UUID) -> RoundOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, who.user_id, round_id)
        if row is None:
            raise NotFoundError
        found = await _opened(conn, kek, who.workspace_id, row)
        await _add_clashes(conn, who.workspace_id, [found])
        return found


async def for_application(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, application_id: UUID
) -> RoundListOut:
    """Soonest first."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if await application_owner(conn, who.workspace_id, application_id) != who.user_id:
            raise NotFoundError
        rows = await repo.for_application(conn, who.workspace_id, who.user_id, application_id)
        items = [await _opened(conn, kek, who.workspace_id, r) for r in rows]
        await _add_clashes(conn, who.workspace_id, items)
        return RoundListOut(items=items)


async def change(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    round_id: UUID,
    version: int,
    body: RoundUpdateIn,
) -> RoundOut:
    wanted = body.model_dump(include=body.model_fields_set)
    for name in REQUIRED:
        if name in wanted and wanted[name] is None:
            raise RoundNotValidError(name, "cannot be empty")
    if "checklist" in wanted:
        wanted["checklist"] = list(dict.fromkeys(wanted["checklist"] or []))
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, who.user_id, round_id, for_update=True)
        if row is None:
            raise NotFoundError
        if row["version"] != version:
            raise ConflictError
        current = await _opened(conn, kek, who.workspace_id, row)
        values = current.model_dump() | wanted
        _check(values)
        dek = await crypto.data_key(conn, kek, row["user_id"])
        values["private_enc"] = _seal(dek, (who.workspace_id, row["user_id"], round_id), values)
        try:
            await repo.update(conn, who.workspace_id, who.user_id, values)
        except UniqueViolation:
            raise RoundNotValidError(
                "starts_at", "this application already has this round type at this time"
            ) from None
        changed = await repo.get(conn, who.workspace_id, who.user_id, round_id)
        if changed is None:
            raise RuntimeError("round vanished during its update")
        out = await _opened(conn, kek, who.workspace_id, changed)
        await _add_clashes(conn, who.workspace_id, [out])
        return out


async def mark_reviewed(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, round_id: UUID, body: QuestionReviewIn
) -> RoundOut:
    """Moves a weak question to its next review day. Only when `step` is the review now due, so a
    double click counts once."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, who.user_id, round_id, for_update=True)
        if row is None:
            raise NotFoundError
        out = await _opened(conn, kek, who.workspace_id, row)
        marks = out.debrief.marks if out.debrief else []
        mark = next((m for m in marks if m.weak and m.question == body.question), None)
        if mark is None:
            raise RoundNotValidError("question", "not a question marked weak in this debrief")
        if mark.reviews == body.step:
            mark.reviews += 1
            values = out.model_dump()
            dek = await crypto.data_key(conn, kek, row["user_id"])
            values["private_enc"] = _seal(dek, (who.workspace_id, row["user_id"], round_id), values)
            await repo.update(conn, who.workspace_id, who.user_id, values)
            row = await repo.get(conn, who.workspace_id, who.user_id, round_id)
            if row is None:
                raise RuntimeError("round vanished during its update")
            out = await _opened(conn, kek, who.workspace_id, row)
        await _add_clashes(conn, who.workspace_id, [out])
        return out


async def remove(pool: AsyncConnectionPool, who: Principal, round_id: UUID, version: int) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        result = await repo.delete(conn, who.workspace_id, who.user_id, round_id, version)
    if result == "missing":
        raise NotFoundError
    if result == "stale":
        raise ConflictError


async def interviews(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, upcoming: bool, limit: int
) -> InterviewListOut:
    """Across all applications, each with its job: rounds not ended yet (soonest first), or
    ended ones (latest first)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.by_time(conn, who.workspace_id, who.user_id, upcoming, limit)
        jobs = await jobs_of(conn, who.workspace_id, list({r["application_id"] for r in rows}))
        opened = [await _opened(conn, kek, who.workspace_id, row) for row in rows]
        await _add_clashes(conn, who.workspace_id, opened)
        items = [InterviewOut(**r.model_dump(), job=jobs[r.application_id]) for r in opened]
    return InterviewListOut(items=items)


async def _add_clashes(conn: AsyncConnection, workspace_id: UUID, rounds: list[RoundOut]) -> None:
    """Fills each round's clashes (the person's other rounds whose times overlap it) and too_close
    (other rounds less than 30 minutes from it): one query each for the whole list."""
    ids = [r.id for r in rounds]
    overlap = await repo.clashes(conn, workspace_id, ids)
    near = await repo.too_close(conn, workspace_id, ids)
    jobs = await jobs_of(conn, workspace_id, list({r["application_id"] for r in overlap + near}))

    def of(rows: list[dict[str, Any]], round_id: UUID) -> list[RoundClashOut]:
        return [
            RoundClashOut(
                **{k: v for k, v in r.items() if k != "round_id"}, job=jobs[r["application_id"]]
            )
            for r in rows
            if r["round_id"] == round_id
        ]

    for one in rounds:
        one.clashes = of(overlap, one.id)
        one.too_close = of(near, one.id)


def _check(values: dict[str, Any]) -> None:
    """Rules across fields, for a new round and for a round after a change."""
    if values["ends_at"] is not None and values["ends_at"] <= values["starts_at"]:
        raise RoundNotValidError("ends_at", "must be after starts_at")
    # A result only once the round has started (the old app's rule: no result before attending).
    if values["outcome"] != "pending" and values["starts_at"] > datetime.now(UTC):
        raise RoundNotValidError("outcome", "a result can be saved only after the round starts")
    if values["debrief"] is not None and values["starts_at"] > datetime.now(UTC):
        raise RoundNotValidError("debrief", "a debrief can be saved only after the round starts")
    if values["meeting_link"] is not None:
        try:
            check_link(values["meeting_link"])  # no DNS: the link is only stored and shown
        except UrlNotAllowedError as exc:
            raise UrlNotAllowedError(field="meeting_link", **exc.details) from None


def _seal(dek: bytes, where: tuple[UUID, UUID, UUID], values: dict[str, Any]) -> bytes:
    # default=str writes the promise dates as 2027-01-08.
    private = json.dumps({name: values[name] for name in PRIVATE}, default=str).encode()
    return crypto.seal(dek, private, _ad(*where))


async def _opened(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, row: dict[str, Any]
) -> RoundOut:
    # shortcut: one data-key read per row; fine for a page of rounds, cache it if lists grow.
    dek = await crypto.data_key(conn, kek, row["user_id"])
    ad = _ad(workspace_id, row["user_id"], row["id"])
    private = json.loads(crypto.unseal(dek, row["private_enc"], ad))
    return RoundOut(**{k: v for k, v in row.items() if k in RoundOut.model_fields}, **private)


def _ad(workspace_id: UUID, owner: UUID, round_id: UUID) -> bytes:
    return crypto.bound_to("interview_rounds", "private_enc", workspace_id, owner, round_id)


async def prep_plan(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, round_id: UUID, minutes: prep.Minutes
) -> PrepOut:
    """Hidden while the round is on (no end = one hour), so nobody uses it as live help.
    Otherwise filled from the person's own records (G3), cut to the time they have."""
    found = await get(pool, kek, who, round_id)
    now = datetime.now(UTC)
    end = found.ends_at or found.starts_at + timedelta(hours=1)
    if found.starts_at <= now < end:
        return PrepOut(minutes=minutes, hidden=True, steps=[], ask_them=[])
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT j.title || ' ' || j.raw_text FROM applications a JOIN jobs j ON j.id = a.job_id"
            " WHERE a.workspace_id = %s AND a.id = %s",
            (who.workspace_id, found.application_id),
        )
        job = await cur.fetchone()
    bank = await list_evidence(pool, kek, who)
    skills = prep.job_skills(minutes, job[0] if job else "", bank.proof)
    studies = (await list_case_studies(pool, kek, who)).items
    stories = prep.stories_for(minutes, skills, studies, {i.id: i for i in bank.items})
    events = (await timeline(pool, kek, who, found.application_id)).items
    notes = [found.notes] if found.notes else []
    notes += [e.note for e in events if e.type == "note" and e.note]
    unproven = [s.skill for s in skills if s.level != "proven"]
    steps, ask_them = prep.plan(minutes, found.round_type, unproven)
    # CO-INT-05: the person's own debriefs, opened here in their own request, never cached.
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.others_of_owner(conn, who.workspace_id, who.user_id, round_id)
        earlier = [await _opened(conn, kek, who.workspace_id, r) for r in rows]
        apps = list({found.application_id, *(r.application_id for r in earlier)})
        jobs = await jobs_of(conn, who.workspace_id, apps)
    here = jobs.get(found.application_id)
    asked = prep.asked_before(here.company_name if here else None, earlier, jobs)
    vendor = None
    if found.round_type in ("vendor_screen", "prime_screen") and here is not None:
        prefs, contact, answers = await card_facts(pool, kek, who)
        card = build_card(prefs, contact, answers, bank.proof, studies)
        rtrs = (await list_rtrs(pool, kek, who, "active", None, None, None, 100)).items
        vendor = vendor_card.build(card, prefs, rtrs, here)
    return PrepOut(
        minutes=minutes,
        hidden=False,
        steps=steps,
        ask_them=ask_them,
        skills=skills,
        stories=stories,
        say_for=prep.SAY[minutes],
        notes=notes[: prep.NOTES[minutes]],
        asked_before=asked,
        star=prep.star_stories(skills, {i.id: i for i in bank.items}),
        likely_questions=prep.likely_questions(skills, asked),
        vendor_card=vendor,
    )


async def task_check(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, round_id: UUID, text: str
) -> TaskCheckOut:
    """404 for a round that is not yours; the text is read and dropped, never stored."""
    await get(pool, kek, who, round_id)
    return task_check_rules.check(text)


async def after_round(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, round_id: UUID
) -> AfterRoundOut:
    """The thank-you and follow-up drafts that are due now: text to edit, never sent."""
    found = await get(pool, kek, who, round_id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        job = (await jobs_of(conn, who.workspace_id, [found.application_id]))[found.application_id]
    made = {n.kind: after.draft(found, job, n) for n in after.nudges(found, datetime.now(UTC))}
    return AfterRoundOut(**made)


async def calendar_file(pool: AsyncConnectionPool, kek: Kek, who: Principal, round_id: UUID) -> str:
    found = await get(pool, kek, who, round_id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        job = (await jobs_of(conn, who.workspace_id, [found.application_id]))[found.application_id]
    return ics.calendar_file(found, job)
