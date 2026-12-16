"""Profiles, their preferences, contact details and saved answers (stored as versioned facts),
resume uploads, and what the browser extension reads to fill forms.

Resume files and text, the work status, every contact value and every answer are stored sealed
with the owner's data key (platform/crypto.py) and opened only here, when the API needs them.
"""

import dataclasses
import hashlib
import json
import re
from collections.abc import Collection
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid7

import anyio
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal, account_of
from careeros_api.jobs.requisitions import end_client
from careeros_api.platform import crypto, legal_log
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AppError,
    ConflictError,
    ConsentRequiredError,
    NotFoundError,
    TooManySkillsError,
)
from careeros_api.platform.net import site_link
from careeros_api.profile import (
    answers,
    contract_lines,
    how_heard,
    legal_core,
    repo,
    worked_before,
)
from careeros_api.profile.resume_text import file_type, text_lines
from careeros_api.profile.schemas import (
    CHOICE_FIELDS,
    MAX_SKILLS,
    AnswerIn,
    AnswerListOut,
    AnswerOut,
    AnswerSuggestIn,
    AnswerSuggestOut,
    ContactDetails,
    EeoPolicy,
    EngagementConfirmedOut,
    EngagementIn,
    FillSnapshot,
    FormQuestion,
    LegalReconfirmOut,
    MatchItem,
    MatchOut,
    Preferences,
    ProfileOut,
    ResumeEngagementOut,
    ResumeEngagementsOut,
    ResumeLine,
    ResumeLinesOut,
    ResumeOut,
)

PREFIX = "pref."
# Immigration status is sensitive data, so its value is sealed. The
# consent stays readable: a dated yes/no that says nothing about the status, and is the proof of
# the person's OK.
# The H-1B dates are sealed too and are deleted (every version) when the status is not H-1B.
H1B_KEYS = ("pref.h1b_last_work_day", "pref.h1b_i94_end")
DETAIL_KEY = "pref.work_status_detail"
SEALED_KEYS = frozenset(
    {"pref.work_status", DETAIL_KEY, "pref.h1b_last_work_day", "pref.h1b_i94_end"}
)
WORK_STATUS_KEYS = ("pref.work_status", "pref.work_status_consent")
# Contact details are all personal data, so every value is sealed, the phone consent too.
CONTACT = "contact."
PHONE_KEYS = ("contact.phone", "contact.phone_consent")
# The site a link must be on; None = any public http(s) address.
LINK_SITES = {"linkedin_url": "linkedin.com", "github_url": "github.com", "website_url": None}
# A form asks for one expected rate: contractors' C2C rate first, then W2, 1099, full-time.
RATE_ORDER = ("c2c", "w2", "1099", "full_time")
# The answer bank: every value is sealed (answers can hold work status and EEO facts).
ANSWER = "answer."
EEO = "eeo."
MAX_TEXT = 2000
MAX_YEARS = 60


class AnswerNotValidError(AppError):
    """Same body as a request validation error, for rules that depend on the key."""

    status = 422
    code = "validation_failed"
    message = "Some fields are not valid."

    def __init__(self, field: str, msg: str) -> None:
        super().__init__(fields=[{"loc": ["body", field], "msg": msg}])


async def list_profiles(pool: AsyncConnectionPool, who: Principal) -> list[ProfileOut]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return [ProfileOut(**row) for row in await repo.list_profiles(conn, who.workspace_id)]


async def create_profile(pool: AsyncConnectionPool, who: Principal, name: str) -> ProfileOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return ProfileOut(**await repo.create_profile(conn, who.workspace_id, who.user_id, name))


async def rename_profile(
    pool: AsyncConnectionPool, who: Principal, profile_id: UUID, name: str
) -> ProfileOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.rename_profile(conn, who.workspace_id, profile_id, name)
    if row is None:
        raise NotFoundError
    return ProfileOut(**row)


async def make_default(pool: AsyncConnectionPool, who: Principal, profile_id: UUID) -> ProfileOut:
    """CO-PROF-04: the profile forms, matching and the extension use from now on."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.make_default(conn, who.workspace_id, who.user_id, profile_id)
    if row is None:
        raise NotFoundError
    return ProfileOut(**row)


async def get_preferences(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID
) -> Preferences:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, PREFIX)
    return Preferences.model_validate(_values(facts, PREFIX))


async def put_preferences(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID, wanted: Preferences
) -> Preferences:
    """Writes a new fact version only for values that changed; history stays complete, except
    that withdrawing the work status deletes every earlier status and consent version."""
    if wanted.work_status is not None and not wanted.work_status_consent:
        raise ConsentRequiredError(field="work_status_consent")
    # "Today" is the UTC date, like the other clocks.
    if wanted.h1b_last_work_day and wanted.h1b_last_work_day > datetime.now(UTC).date():
        raise AnswerNotValidError("h1b_last_work_day", "Last day of work is in the future")
    new_values = wanted.model_dump(mode="json")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        had = await _consent(conn, kek, who.workspace_id, (profile_id, owner), WORK_STATUS_KEYS[1])
        if wanted.work_status is None:
            await repo.forget(conn, who.workspace_id, profile_id, WORK_STATUS_KEYS)
        if wanted.work_status != "other":
            await repo.forget_key(conn, who.workspace_id, profile_id, DETAIL_KEY)
            new_values.pop("work_status_detail")
        # The grace dates belong to H-1B, TN and E-3 only.
        if wanted.work_status != "h1b" and not (
            wanted.work_status == "other" and wanted.work_status_detail
        ):
            for key in H1B_KEYS:
                await repo.forget_key(conn, who.workspace_id, profile_id, key)
                new_values.pop(key.removeprefix(PREFIX))
        await _write_facts(conn, kek, who, (profile_id, owner), PREFIX, new_values, SEALED_KEYS)
    await _log_consent(who, profile_id, "work_status", had, wanted.work_status_consent)
    return Preferences.model_validate(new_values)


async def add_skill(pool: AsyncConnectionPool, kek: Kek, who: Principal, skill: str) -> list[str]:
    """Adds one skill to the default profile's skills ("I have this" on a job); a skill already
    there, in any case, changes nothing. 404 without a profile."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.default_profile(conn, who.workspace_id)
        if found is None:
            raise NotFoundError
        # Two quick clicks: the second waits here, then reads the first one's skills.
        await repo.lock_profile(conn, who.workspace_id, found[0])
        facts = await _open_facts(conn, kek, who.workspace_id, *found, PREFIX + "skills")
        skills: list[str] = _values(facts, PREFIX).get("skills") or []
        if skill.casefold() in {s.casefold() for s in skills}:
            return skills
        if len(skills) >= MAX_SKILLS:
            raise TooManySkillsError
        wanted = [*skills, skill]
        await _write_facts(conn, kek, who, found, PREFIX, {"skills": wanted}, SEALED_KEYS)
    return wanted


async def upload_resume(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, filename: str, body: bytes
) -> tuple[ResumeOut, bool]:
    """Returns the resume and whether it is new; the same file twice is stored once."""
    kind = file_type(body)
    lines = await anyio.to_thread.run_sync(text_lines, body, kind)
    resume_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)
        mark = crypto.file_mac(dek, body)
        found = await repo.find_resume(conn, who.workspace_id, mark, hashlib.sha256(body).digest())
        if found is not None:
            return _resume(found).model_copy(update={"already_uploaded": True}), False
        where = (who.workspace_id, who.user_id, resume_id)
        saved = await repo.add_resume(
            conn,
            {
                "id": resume_id,
                "workspace_id": who.workspace_id,
                "user_id": who.user_id,
                "filename": (filename or "resume")[:200],
                "content_type": kind,
                "size_bytes": len(body),
                "sha256": mark,
                "body_enc": crypto.seal(dek, body, _resume_ad("body", *where)),
                "text_enc": crypto.seal(dek, "\n".join(lines).encode(), _resume_ad("text", *where)),
                "line_count": len(lines),
            },
        )
    return _resume(saved), True


async def list_resumes(pool: AsyncConnectionPool, who: Principal) -> list[ResumeOut]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return [_resume(row) for row in await repo.list_resumes(conn, who.workspace_id)]


async def resume_lines(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, resume_id: UUID
) -> ResumeLinesOut:
    """Numbered lines: the parser and the review screen both point at lines by number."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        lines = await open_resume_lines(conn, kek, who.workspace_id, resume_id)
    if lines is None:
        raise NotFoundError
    return ResumeLinesOut(lines=[ResumeLine(n=n, text=line) for n, line in enumerate(lines, 1)])


async def resume_engagements(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, resume_id: UUID
) -> ResumeEngagementsOut:
    """Drafts of the contractor fields, computed from the lines on each read, each with what the
    person confirmed for that entry; an entry only the person filled in is listed too."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        lines = await open_resume_lines(conn, kek, who.workspace_id, resume_id)
        if lines is None:
            raise NotFoundError
        confirmed = await _confirmed(conn, kek, who, resume_id)
    items = {
        e.line: ResumeEngagementOut.model_validate(dataclasses.asdict(e))
        for e in contract_lines.engagements(lines)
    }
    for line, out in confirmed.items():
        items.setdefault(line, ResumeEngagementOut.model_validate(_EMPTY | {"line": line}))
        items[line].confirmed = out
    return ResumeEngagementsOut(items=[items[line] for line in sorted(items)])


_EMPTY = dict.fromkeys(("employer_of_record", "client", "vendor", "implementation_partner"))
_EMPTY |= {"tax_type": None, "environment_tools": []}


async def confirm_engagement(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    resume_id: UUID,
    line: int,
    body: EngagementIn,
    version: int | None = None,
) -> ResumeEngagementOut:
    """Stores what the person confirmed for the entry starting at `line`, sealed with their key.
    `version` (from If-Match) must be the stored one; with nothing stored yet it must be None."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        lines = await open_resume_lines(conn, kek, who.workspace_id, resume_id)
        if lines is None or not 1 <= line <= len(lines):
            raise NotFoundError
        found = await repo.engagement_for_update(conn, resume_id, line)
        if version is not None and (found is None or found[1] != version):
            raise ConflictError
        row_id = found[0] if found else uuid7()
        dek = await crypto.data_key(conn, kek, who.user_id)
        fields = json.dumps(body.model_dump(mode="json"), ensure_ascii=False).encode()
        row = {
            "id": row_id,
            "workspace_id": who.workspace_id,
            "user_id": who.user_id,
            "resume_id": resume_id,
            "line": line,
            "fields_enc": crypto.seal(dek, fields, _engagement_ad(who, row_id)),
        }
        saved = await repo.save_engagement(conn, row, replace=found is not None)
    if saved is None:
        raise ConflictError  # the same entry was confirmed at the same moment; try again
    draft = {
        e.line: dataclasses.asdict(e) for e in contract_lines.engagements(lines) if e.line == line
    }.get(line, _EMPTY | {"line": line})
    out = ResumeEngagementOut.model_validate(draft)
    out.confirmed = EngagementConfirmedOut(**body.model_dump(), **saved)
    return out


async def confirmed_clients(
    conn: AsyncConnection, kek: Kek, who: Principal, resume_id: UUID | None
) -> dict[str, str]:
    """The client the person confirmed for each entry of a resume, by the entry's first line as
    written (a job line no tailoring change may touch), for the consultant layout's headings."""
    if resume_id is None:
        return {}
    lines = await open_resume_lines(conn, kek, who.workspace_id, resume_id)
    if not lines:
        return {}
    confirmed = await _confirmed(conn, kek, who, resume_id)
    return {
        lines[line - 1].strip(): out.client
        for line, out in confirmed.items()
        if out.client and line <= len(lines)
    }


# "Present" only as the end of a date range ("Mar 2022 - Present", "2021 to date", "Mar'23 -
# Till Date"), never a word in a name ("Now Corp", "Current Health").
_CURRENT = re.compile(
    r"(?:(?:19|20)\d\d|['\u2019]\d\d)\s*(?:[-\u2013\u2014]|\bto\b|\btill\b|\buntil\b)\s*"
    r"(?:present|current|till date|to date|date|now)\b",
    re.IGNORECASE,
)


async def current_engagement(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> EngagementConfirmedOut | None:
    """On the person's newest resume, the one confirmed entry whose own first line says it is
    ongoing ("Present", "Current", "Till date"); None when there is none or more than one."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        newest = await repo.newest_resume(conn, who.workspace_id, who.user_id)
        if newest is None:
            return None
        lines = await open_resume_lines(conn, kek, who.workspace_id, newest["id"]) or []
        confirmed = await _confirmed(conn, kek, who, newest["id"])
    ongoing = [
        out
        for line, out in confirmed.items()
        if line <= len(lines) and _CURRENT.search(lines[line - 1])
    ]
    return ongoing[0] if len(ongoing) == 1 else None


async def export_engagements(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> list[dict[str, Any]]:
    """Every confirmed entry, opened, for "Download everything"."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.engagements(conn, who.workspace_id, who.user_id)
        dek = await crypto.data_key(conn, kek, who.user_id) if rows else b""
    return [
        {"resume_id": str(row["resume_id"]), "line": row["line"]}
        | _open_engagement(dek, who, row).model_dump(mode="json")
        for row in rows
    ]


async def _confirmed(
    conn: AsyncConnection, kek: Kek, who: Principal, resume_id: UUID
) -> dict[int, EngagementConfirmedOut]:
    rows = await repo.engagements(conn, who.workspace_id, who.user_id, resume_id)
    if not rows:
        return {}
    dek = await crypto.data_key(conn, kek, who.user_id)
    return {row["line"]: _open_engagement(dek, who, row) for row in rows}


def _open_engagement(dek: bytes, who: Principal, row: dict[str, Any]) -> EngagementConfirmedOut:
    fields = json.loads(crypto.unseal(dek, row["fields_enc"], _engagement_ad(who, row["id"])))
    return EngagementConfirmedOut(
        **fields, version=row["version"], confirmed_at=row["confirmed_at"]
    )


def _engagement_ad(who: Principal, row_id: UUID) -> bytes:
    return crypto.bound_to(
        "resume_engagements", "fields_enc", who.workspace_id, who.user_id, row_id
    )


async def fill_resume(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> tuple[str, str, bytes]:
    """CO-APP-02: the person's own newest resume file (name, type, bytes) for the extension to
    attach to a job form. NotFoundError when they have not uploaded one."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        newest = await repo.newest_resume(conn, who.workspace_id, who.user_id)
        if newest is None:
            raise NotFoundError
        body = newest["body"]
        if newest["body_enc"] is not None:
            dek = await crypto.data_key(conn, kek, who.user_id)
            ad = _resume_ad("body", who.workspace_id, who.user_id, newest["id"])
            body = crypto.unseal(dek, newest["body_enc"], ad)
    return newest["filename"], newest["content_type"], bytes(body)


async def open_resume_lines(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, resume_id: UUID
) -> list[str] | None:
    """The resume's text lines (line n is index n - 1), or None when there is no such resume."""
    found = await repo.resume_text(conn, workspace_id, resume_id)
    if found is None:
        return None
    owner, text, sealed = found
    if sealed is not None:
        dek = await crypto.data_key(conn, kek, owner)
        ad = _resume_ad("text", workspace_id, owner, resume_id)
        text = crypto.unseal(dek, sealed, ad).decode()
    return text.split("\n") if text else []


async def newest_resume_text(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, user_id: UUID
) -> str:
    """The person's own newest resume as plain text; "" without one, or for a scanned one."""
    resume_id = await repo.newest_resume_id(conn, workspace_id, user_id)
    if resume_id is None:
        return ""
    found = await open_resume_lines(conn, kek, workspace_id, resume_id)
    return "\n".join(found or ()).strip()


def _resume(row: dict[str, Any]) -> ResumeOut:
    return ResumeOut(**row, scanned=row["line_count"] == 0)


async def default_preferences(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID
) -> dict[str, Any] | None:
    """The default profile's preferences as JSON, or None when the user has no profile yet."""
    found = await repo.default_profile(conn, workspace_id)
    if found is None:
        return None
    profile_id, owner = found
    prefs = _values(await _open_facts(conn, kek, workspace_id, profile_id, owner, PREFIX), PREFIX)
    return _fresh_status(prefs, await _stale_core(conn, workspace_id, profile_id))


LEGAL_CONFIRMED = "legal.confirmed_at"


async def own_preferences(conn: AsyncConnection, kek: Kek, who: Principal) -> Preferences | None:
    """The person's own default profile's preferences; None when it is someone else's (a
    teammate's immigration facts are never read for you) or there is no profile."""
    found = await repo.default_profile(conn, who.workspace_id)
    if found is None or found[1] != who.user_id:
        return None
    facts = await _open_facts(conn, kek, who.workspace_id, found[0], found[1], PREFIX)
    return Preferences.model_validate(_values(facts, PREFIX))


async def _stale_core(conn: AsyncConnection, workspace_id: UUID, profile_id: UUID) -> list[str]:
    """The legal core keys waiting for "still true" (CO-ANS-09); from saved times only."""
    facts = await repo.current_facts(conn, workspace_id, profile_id, ANSWER)
    status = await repo.current_facts(conn, workspace_id, profile_id, "pref.work_status")
    confirmed = await repo.current_facts(conn, workspace_id, profile_id, LEGAL_CONFIRMED)
    found = status.get("pref.work_status")
    return legal_core.stale(
        {name.removeprefix(ANSWER): fact[4] for name, fact in facts.items()},
        (found[4], found[1]) if found else None,
        confirmed[LEGAL_CONFIRMED][4] if LEGAL_CONFIRMED in confirmed else None,
        datetime.now(UTC),
    )


async def work_status_trusted_at(conn: AsyncConnection, who: Principal) -> datetime | None:
    """When the person last saved or confirmed their work status ("still true"); None when the
    default profile is not theirs or has none."""
    found = await repo.default_profile(conn, who.workspace_id)
    if found is None or found[1] != who.user_id:
        return None
    status = (await repo.current_facts(conn, who.workspace_id, found[0], "pref.work_status")).get(
        "pref.work_status"
    )
    if status is None:
        return None
    confirmed = await repo.current_facts(conn, who.workspace_id, found[0], LEGAL_CONFIRMED)
    return max(status[4], confirmed[LEGAL_CONFIRMED][4]) if confirmed else status[4]


def _fresh_status(prefs: dict[str, Any], stale: list[str]) -> dict[str, Any]:
    """A work status waiting for "still true" is not stated by any filler (CO-ANS-09)."""
    if legal_core.WORK_STATUS in stale:
        return {**prefs, "work_status": None}
    return prefs


async def work_status_waiting(conn: AsyncConnection, workspace_id: UUID) -> bool:
    """The default profile's work status is saved but waits for "still true" (CO-ANS-09)."""
    found = await repo.default_profile(conn, workspace_id)
    return found is not None and legal_core.WORK_STATUS in await _stale_core(
        conn, workspace_id, found[0]
    )


async def legal_reconfirm(conn: AsyncConnection, workspace_id: UUID) -> LegalReconfirmOut | None:
    """For Today: the default profile's legal facts waiting for "still true", or None."""
    found = await repo.default_profile(conn, workspace_id)
    if found is None:
        return None
    stale = await _stale_core(conn, workspace_id, found[0])
    return LegalReconfirmOut(items=[legal_core.LABELS[k] for k in stale]) if stale else None


async def confirm_legal_core(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> LegalReconfirmOut:
    """The person's one tap "still true" for the default profile's legal core: a new dated
    version of legal.confirmed_at (facts are append-only)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.default_profile(conn, who.workspace_id)
        if found is None:
            raise NotFoundError
        now = datetime.now(UTC).isoformat()
        await _write_facts(conn, kek, who, found, "legal.", {"confirmed_at": now}, frozenset())
        stale = await _stale_core(conn, who.workspace_id, found[0])
    return LegalReconfirmOut(items=[legal_core.LABELS[k] for k in stale])


async def default_rate_floors(conn: AsyncConnection, kek: Kek, workspace_id: UUID) -> list[Any]:
    """Only the default profile's rate floors: the one key is opened, never the work status."""
    found = await repo.default_profile(conn, workspace_id)
    if found is None:
        return []
    profile_id, owner = found
    facts = await _open_facts(conn, kek, workspace_id, profile_id, owner, "pref.rate_floors")
    floors: list[Any] = _values(facts, "pref.").get("rate_floors") or []
    return floors


async def get_contact(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID
) -> ContactDetails:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, CONTACT)
    return ContactDetails.model_validate(_values(facts, CONTACT))


async def get_eeo_policy(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID
) -> EeoPolicy:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, EEO)
    return EeoPolicy.model_validate(_values(facts, EEO))


async def put_eeo_policy(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID, wanted: EeoPolicy
) -> EeoPolicy:
    """A choice, not EEO data: kept plain, as a new version only when it changes."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        await _write_facts(
            conn, kek, who, (profile_id, owner), EEO, wanted.model_dump(), frozenset()
        )
    return wanted


async def put_contact(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID, wanted: ContactDetails
) -> ContactDetails:
    """Like preferences: a new sealed version only for values that changed. Removing the phone
    deletes every earlier phone and phone-consent version."""
    if wanted.phone is not None and not wanted.phone_consent:
        raise ConsentRequiredError(field="phone_consent")
    for name, site in LINK_SITES.items():
        link = getattr(wanted, name)
        if link is not None:
            link = site_link(link, name, site)
            wanted = wanted.model_copy(update={name: link})
            if site and link[:7].lower() == "http://":
                # These sites serve only https; a form should never get the http form.
                wanted = wanted.model_copy(update={name: "https://" + link[7:]})
    new_values = wanted.model_dump(mode="json")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        had = await _consent(conn, kek, who.workspace_id, (profile_id, owner), PHONE_KEYS[1])
        if wanted.phone is None:
            await repo.forget(conn, who.workspace_id, profile_id, PHONE_KEYS)
        sealed = frozenset(CONTACT + name for name in new_values)
        await _write_facts(conn, kek, who, (profile_id, owner), CONTACT, new_values, sealed)
    await _log_consent(who, profile_id, "phone", had, wanted.phone_consent)
    return wanted


async def fill_snapshot(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> FillSnapshot:
    """The default profile's contact details and expected rate, and the sign-in email; null when
    unknown. Work status and other preferences are never read here."""
    contact: dict[str, Any] = {}
    floors: list[Any] = []
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        email, account_name = await account_of(conn, who.user_id)
        found = await repo.default_profile(conn, who.workspace_id)
        if found is not None:
            profile_id, owner = found
            where = (conn, kek, who.workspace_id, profile_id, owner)
            contact = _values(await _open_facts(*where, CONTACT), CONTACT)
            # The prefix is the one key, so the sealed work status is never opened here.
            rates = _values(await _open_facts(*where, "pref.rate_floors"), "pref.")
            floors = rates.get("rate_floors") or []
    details = ContactDetails.model_validate(contact)
    by_term = {
        floor.tax_term: floor
        for floor in Preferences.model_validate({"rate_floors": floors}).rate_floors
    }
    first, last = details.first_name, details.last_name
    return FillSnapshot(
        **details.model_dump(exclude={"phone_consent"}),
        full_name=f"{first} {last}" if first and last else account_name or None,
        email=email,
        rate_expectation=next((by_term[t] for t in RATE_ORDER if t in by_term), None),
    )


async def card_facts(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The default profile's preferences, contact details and saved answers, for the bench card
    the person copies themselves (CO-PROF-09). Empty when there is no profile yet."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.default_profile(conn, who.workspace_id)
        if found is None:
            return {}, {}, {}
        profile_id, owner = found
        where = (conn, kek, who.workspace_id, profile_id, owner)
        stale = await _stale_core(conn, who.workspace_id, profile_id)
        prefs = _fresh_status(_values(await _open_facts(*where, PREFIX), PREFIX), stale)
        contact = _values(await _open_facts(*where, CONTACT), CONTACT)
        saved = _values(await _open_facts(*where, ANSWER), ANSWER)
    return prefs, contact, {k: v["answer"] for k, v in saved.items() if k not in stale}


async def list_answers(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID
) -> AnswerListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, ANSWER)
    return AnswerListOut(items=[_answer(key, fact) for key, fact in sorted(facts.items())])


async def put_answer(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID, key: str, body: AnswerIn
) -> AnswerOut:
    """A new sealed version only when the answer or its example changed. Only the person's own
    typed answer is ever stored: nothing here derives one answer from another fact."""
    info = answers.key_info(key)
    if info is None:
        raise AnswerNotValidError("key", "not a question the answer bank keeps")
    kind, legal = info
    _check_answer(kind, body.answer)
    if legal and not body.consent:
        raise ConsentRequiredError(field="consent")
    value = {"answer": body.answer, "question_text_example": body.question_text_example}
    if body.company and key.startswith(answers.LEARNED_PREFIX):
        value["company"] = body.company
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        name = ANSWER + key
        await _write_facts(
            conn, kek, who, (profile_id, owner), ANSWER, {key: value}, frozenset({name})
        )
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, name)
    return _answer(name, facts[name])


async def delete_answer(
    pool: AsyncConnectionPool, who: Principal, profile_id: UUID, key: str
) -> None:
    """Deletes every version, so an old answer cannot come back."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        removed = await repo.forget_key(conn, who.workspace_id, profile_id, ANSWER + key)
    if not removed:
        raise NotFoundError


async def match_answers(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    questions: list[FormQuestion],
    job_id: UUID | None = None,
) -> MatchOut:
    """The default profile's saved answers for a form's questions; never an invented one.
    With the job, "How did you hear" comes from the job's real source (CO-ANS-07)."""
    saved: dict[str, Any] = {}
    learned: dict[str, Any] = {}
    company: str | None = None
    stale: list[str] = []
    source: how_heard.Source | None = None
    policy = EeoPolicy()
    poster: str | None = None
    client: str | None = None
    entries: list[tuple[int, EngagementIn]] = []
    asks_worked = any(answers.classify(q.text) == "worked_here_before" for q in questions)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if job_id is not None:
            source = await _job_source(conn, job_id)
            company = await _job_company(conn, job_id)
            if asks_worked:
                poster, client = await _job_employers(conn, job_id)
                entries = await _confirmed_entries(conn, kek, who) if poster or client else []
        found = await repo.default_profile(conn, who.workspace_id)
        if found is not None:
            profile_id, owner = found
            where = (conn, kek, who.workspace_id, profile_id, owner)
            # CO-ANS-09: a legal answer waiting for "still true" is not used.
            stale = await _stale_core(conn, who.workspace_id, profile_id)
            values = _values(await _open_facts(*where, ANSWER), ANSWER)
            saved = {k: v["answer"] for k, v in values.items() if k not in stale}
            # CO-PROF-10: learned answers are never legal, so never on hold.
            learned = {k: v for k, v in values.items() if k.startswith(answers.LEARNED_PREFIX)}
            policy = EeoPolicy.model_validate(_values(await _open_facts(*where, EEO), EEO))
            years = _values(await _open_facts(*where, "contact.years_experience"), CONTACT)
            if years.get(answers.YEARS_TOTAL) is not None:
                saved[answers.YEARS_TOTAL] = years[answers.YEARS_TOTAL]
    return MatchOut(
        items=[
            how_heard.fill(source, q)
            if source is not None and answers.classify(q.text) == "how_heard"
            else worked_before.worked_before(
                _match(q, saved, stale, policy), q, poster, client, entries
            )
            if answers.classify(q.text) == "worked_here_before"
            else _learned(q, learned, company) or _match(q, saved, stale, policy)
            for q in questions
        ]
    )


async def _job_employers(conn: AsyncConnection, job_id: UUID) -> tuple[str | None, str | None]:
    """(the job's own company, the end client its posting names), as written; (None, None) when
    the job is not one this person can see."""
    cur = await conn.execute(
        "SELECT c.name, left(j.raw_text, 20000) FROM jobs j"
        " LEFT JOIN companies c ON c.id = j.company_id WHERE j.id = %s",
        (job_id,),
    )
    row = await cur.fetchone()
    if row is None:
        return None, None
    return row[0], end_client(row[1])


async def _confirmed_entries(
    conn: AsyncConnection, kek: Kek, who: Principal
) -> list[tuple[int, EngagementIn]]:
    """Every experience entry the person confirmed (CO-PARSE-02), with its line."""
    rows = await repo.engagements(conn, who.workspace_id, who.user_id)
    if not rows:
        return []
    dek = await crypto.data_key(conn, kek, who.user_id)
    return [(row["line"], _open_engagement(dek, who, row)) for row in rows]


async def suggest_answer(
    pool: AsyncConnectionPool, who: Principal, body: AnswerSuggestIn
) -> AnswerSuggestOut:
    """Where "Save this answer?" would save a typed answer (CO-PROF-10); nothing is saved."""
    company = None
    if body.job_id is not None:
        async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
            company = await _job_company(conn, body.job_id)
    key, normalised, legal = answers.suggest(body.question.text, company)
    return AnswerSuggestOut(key=key, normalised=normalised, legal=legal)


async def _job_company(conn: AsyncConnection, job_id: UUID) -> str | None:
    cur = await conn.execute(
        "SELECT c.name FROM jobs j JOIN companies c ON c.id = j.company_id WHERE j.id = %s",
        (job_id,),
    )
    row = await cur.fetchone()
    return row[0] if row else None


def _learned(
    question: FormQuestion, learned: dict[str, Any], company: str | None
) -> MatchItem | None:
    """A learned answer (CO-PROF-10) for exactly this normalised question, with a warning when
    it names the company it was written for or a date that has passed."""
    if not learned or not answers.learnable(question.text, company):
        return None
    key = answers.learned_key(answers.normalise(question.text, company))
    found = learned.get(key)
    if found is None:
        return None
    answer = found["answer"]
    if question.options or question.field_type in CHOICE_FIELDS:
        value = answers.pick(answer, question.options)
    else:
        value = answers.as_text(answer)
    if value is None:
        return None
    warning = _warning(str(answer), found.get("company"), company, datetime.now(UTC).date())
    return MatchItem(
        key=key, status="filled", value=value, legal=False, reason=None, warning=warning
    )


_MONTH_NUMBER = {
    m: n
    for n, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}
_DATED = re.compile(
    r"\b(?P<month>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?P<year>(?:19|20)\d\d)\b"
    r"|\b(?P<iso_year>(?:19|20)\d\d)-(?P<iso_month>\d\d)-\d\d\b",
    re.IGNORECASE,
)


def _warning(answer: str, wrote_for: str | None, company: str | None, today: date) -> str | None:
    other = wrote_for is not None and wrote_for.casefold() != (company or "").casefold()
    if other and wrote_for and wrote_for.casefold() in answer.casefold():
        return f"It names {wrote_for}, the company you wrote it for."
    for m in _DATED.finditer(answer):
        if m["year"]:
            when = (int(m["year"]), _MONTH_NUMBER[m["month"][:3].lower()])
        else:
            when = (int(m["iso_year"]), int(m["iso_month"]))
        if when < (today.year, today.month):
            return f"It names a date that has passed: {m.group(0)}."
    return None


async def _job_source(conn: AsyncConnection, job_id: UUID) -> how_heard.Source | None:
    """Where the person met this job: its first mail (a job site's alert or a vendor's
    requirement); else, for a public job, a job board's feed when the job's company is not the
    board's own (Jobicy lists each job under its employer), or the company's own job board. None
    when unknown, or when the job is not one this person can see."""
    cur = await conn.execute(
        "SELECT j.owner_workspace_id IS NULL, b.id IS NOT NULL"
        " AND j.company_id IS DISTINCT FROM b.company_id, bc.name, s.kind, s.sender_name"
        " FROM jobs j LEFT JOIN boards b ON b.id = j.board_id"
        " LEFT JOIN companies bc ON bc.id = b.company_id"
        " LEFT JOIN LATERAL (SELECT kind, sender_name FROM mail_job_sources"
        " WHERE job_id = j.id ORDER BY arrived_at LIMIT 1) s ON true WHERE j.id = %s",
        (job_id,),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    public, via_board, board_name, kind, sender = row
    if kind == "job_alert":
        return ("job_board", sender)
    if kind == "vendor_requirement":
        return ("vendor_mail", sender)
    if public and via_board:
        return ("job_board", board_name)
    return ("company_site", None) if public else None


def _match(
    question: FormQuestion,
    saved: dict[str, Any],
    stale: Collection[str] = (),
    policy: EeoPolicy | None = None,
) -> MatchItem:
    key = answers.classify(question.text)
    item = MatchItem(
        key=key, status="needs_answer", value=None, legal=answers.is_legal(key), reason=None
    )
    if key is None:
        return item.model_copy(update={"reason": "unknown_question"})
    if key in answers.NEVER:
        return item.model_copy(update={"reason": "never_filled"})
    if key.startswith("eeo_"):
        share = (policy or EeoPolicy()).share_policy
        if share == "ask_me_each_time":
            return item.model_copy(update={"reason": "never_filled", "eeo": "ask"})
        if share == "always_decline":
            decline = answers.decline_option(question.options)
            if decline is None:
                # No decline option, so nothing was declined: the person answers it.
                return item.model_copy(update={"reason": "no_matching_option", "eeo": "ask"})
            return item.model_copy(update={"status": "filled", "value": decline, "eeo": "declined"})
        item = item.model_copy(update={"eeo": "mine"})
    if key not in saved:
        return item.model_copy(
            update={"reason": "no_saved_answer", "needs_reconfirm": key in stale}
        )
    answer = saved[key]
    if question.options or question.field_type in CHOICE_FIELDS:
        value = answers.pick(answer, question.options)
    else:
        value = answers.as_text(answer)
    if value is None:
        return item.model_copy(update={"reason": "no_matching_option"})
    return item.model_copy(update={"status": "filled", "value": value})


def _check_answer(kind: str, answer: Any) -> None:
    if kind == "yes_no" and not isinstance(answer, bool):
        raise AnswerNotValidError("answer", "must be true or false")
    if kind == "number" and (isinstance(answer, bool) or not isinstance(answer, int | float)):
        raise AnswerNotValidError("answer", "must be a number")
    if kind == "number" and not 0 <= answer <= MAX_YEARS:
        raise AnswerNotValidError("answer", f"must be from 0 to {MAX_YEARS}")
    if kind == "text" and not (isinstance(answer, str) and 1 <= len(answer) <= MAX_TEXT):
        raise AnswerNotValidError("answer", f"must be text of 1 to {MAX_TEXT} characters")


def _answer(name: str, fact: tuple[UUID, int, Any, datetime]) -> AnswerOut:
    _, version, value, saved_at = fact
    key = name.removeprefix(ANSWER)
    info = answers.key_info(key)
    if info is None:
        raise RuntimeError(f"stored answer under an unknown key {key}")
    return AnswerOut(
        key=key,
        kind=info[0],
        legal=info[1],
        answer=value["answer"],
        question_text_example=value["question_text_example"],
        source="user",
        version=version,
        updated_at=saved_at,
    )


async def encrypt_existing(pool: AsyncConnectionPool, kek: Kek) -> tuple[int, int]:
    """Seals rows stored in plain before encryption existed; returns (resumes, facts) sealed.
    Safe to run again: sealed rows are skipped. Each person is one transaction."""
    async with pool.connection() as conn:
        owners = await repo.plaintext_owners(conn)
    resumes = facts = 0
    for workspace_id, user_id in owners:
        async with scoped_tx(pool, user_id=user_id, workspace_id=workspace_id) as conn:
            dek = await crypto.data_key(conn, kek, user_id)
            for resume_id, body, text in await repo.plain_resumes(conn, workspace_id, user_id):
                where = (workspace_id, user_id, resume_id)
                sealed = (
                    crypto.seal(dek, body, _resume_ad("body", *where)),
                    crypto.seal(dek, text.encode(), _resume_ad("text", *where)),
                )
                await repo.seal_resume(conn, resume_id, sealed, crypto.file_mac(dek, body))
                resumes += 1
            for key in SEALED_KEYS:
                for fact_id, value in await repo.plain_facts(conn, workspace_id, user_id, key):
                    ad = _fact_ad(workspace_id, user_id, fact_id)
                    await repo.seal_fact(
                        conn, fact_id, crypto.seal(dek, json.dumps(value).encode(), ad)
                    )
                    facts += 1
    return resumes, facts


async def _write_facts(
    conn: AsyncConnection,
    kek: Kek,
    who: Principal,
    profile: tuple[UUID, UUID],
    prefix: str,
    new_values: dict[str, Any],
    sealed_keys: frozenset[str],
) -> None:
    """profile = (id, owner). A new fact version only for values that changed; non-null values
    of `sealed_keys` are stored sealed with the owner's key."""
    profile_id, owner = profile
    current = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, prefix)
    dek = None
    for name, value in new_values.items():
        key = prefix + name
        existing = current.get(key)
        if existing is not None and existing[2] == value:
            continue
        fact_id, stored, sealed = uuid7(), value, None
        if key in sealed_keys and value is not None:
            dek = dek or await crypto.data_key(conn, kek, owner)
            ad = _fact_ad(who.workspace_id, owner, fact_id)
            stored, sealed = None, crypto.seal(dek, json.dumps(value).encode(), ad)
        previous = (existing[0], existing[1]) if existing else None
        await repo.add_fact_version(
            conn,
            (who.workspace_id, profile_id, who.user_id),
            (fact_id, key, stored, sealed),
            previous,
        )


async def _consent(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, profile: tuple[UUID, UUID], key: str
) -> bool:
    """The stored yes/no of one consent key. The key is the whole prefix, so the sensitive value
    next to it is never opened here."""
    found = (await _open_facts(conn, kek, workspace_id, *profile, key)).get(key)
    return bool(found and found[2])


async def _log_consent(who: Principal, profile_id: UUID, kind: str, had: bool, now: bool) -> None:
    """Only a change is a legal event: the OK given, or taken back."""
    if had != now:
        await legal_log.record(
            "consent.given" if now else "consent.withdrawn",
            "ok",
            actor_id=who.user_id,
            workspace_id=who.workspace_id,
            object_type=kind,
            object_id=profile_id,
        )


def _values(facts: dict[str, tuple[UUID, int, Any, datetime]], prefix: str) -> dict[str, Any]:
    return {key.removeprefix(prefix): fact[2] for key, fact in facts.items()}


async def _open_facts(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, profile_id: UUID, owner: UUID, prefix: str
) -> dict[str, tuple[UUID, int, Any, datetime]]:
    """key → (fact id, version, value, saved at) with sealed values opened; the key is read only
    if needed."""
    dek = None
    opened = {}
    found = await repo.current_facts(conn, workspace_id, profile_id, prefix)
    for key, (fact_id, version, value, sealed, saved_at) in found.items():
        if sealed is not None:
            dek = dek or await crypto.data_key(conn, kek, owner)
            plain = crypto.unseal(dek, sealed, _fact_ad(workspace_id, owner, fact_id))
            value = json.loads(plain)
        opened[key] = (fact_id, version, value, saved_at)
    return opened


def _fact_ad(workspace_id: UUID, owner: UUID, fact_id: UUID) -> bytes:
    return crypto.bound_to("profile_facts", "value", workspace_id, owner, fact_id)


def _resume_ad(column: str, workspace_id: UUID, owner: UUID, resume_id: UUID) -> bytes:
    return crypto.bound_to("resumes", column, workspace_id, owner, resume_id)
