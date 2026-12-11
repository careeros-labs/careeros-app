"""The RTR ledger and the double-submission check.

Two RTRs hold the same opening when the vendors differ and they name the same job, or two postings
grouped as one opening: that is refused, a reason cannot skip it. The same end client with a
similar title is only a warning, which a reason can override; the reason is kept. Example: Apex
holds "Python Developer" at Example Bank; Blue Vendor's "Sr. Python Developer" there is warned,
Blue's "Java Developer" is not. Two linked postings that are alike enough (CO-ING-13 likeness: the
same employer or end client, title, place and rate band) are warned too, even with no client typed.

The RTR text, notes and override reason are sealed with the owner's data key and opened only here.
"""

import csv
import io
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs import repo as jobs
from careeros_api.jobs.requisitions import SUGGEST_AT, Opening, norm_company, norm_title, similarity
from careeros_api.mail import repo as mail
from careeros_api.matching.coverage import job_skills
from careeros_api.network import repo as vendors
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    IdempotencyKeyReusedError,
    NotFoundError,
    RtrConflictError,
)
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.platform.spreadsheet import safe_cell
from careeros_api.rtr import repo
from careeros_api.rtr.schemas import (
    RtrCheckIn,
    RtrCheckOut,
    RtrFingerprintFact,
    RtrFingerprintHit,
    RtrIn,
    RtrListOut,
    RtrOut,
    RtrPatch,
)
from careeros_api.trust.vendor import vendor_trust

DEFAULT_DAYS = 90
# The export has no row cap, like the applications export.
_ALL = 1_000_000
CSV_HEADER = (
    "Vendor",
    "Prime vendor",
    "End client",
    "Job title",
    "Rate per hour",
    "Tax term",
    "Signed (UTC)",
    "Expires on",
    "Status",
    "Blanket",
    "RTR text",
    "Notes",
    "Override reason",
)
SEALED = ("rtr_text", "notes", "override_reason")
# Words that change the level, not the role: "Sr. Python Developer" is still a Python Developer.
_LEVEL_WORDS = {
    "sr",
    "senior",
    "jr",
    "junior",
    "lead",
    "principal",
    "staff",
    "i",
    "ii",
    "iii",
    "iv",
}


def _role_words(title: str) -> frozenset[str]:
    return frozenset(norm_title(title).split()) - _LEVEL_WORDS


def similar_titles(a: str, b: str) -> bool:
    """One title's role words all appear in the other: "Data Engineer" ~ "Senior Data Engineer
    AWS". Abbreviations do not match ("Dev" is not "Developer"), so only clear cases warn."""
    x, y = _role_words(a), _role_words(b)
    return bool(x and y) and (x <= y or y <= x)


def same_opening(held: dict[str, Any], want: RtrCheckIn, requisition: UUID | None) -> str | None:
    """'block' for the same job or opening, 'warn' for the same client and a similar title."""
    if held["vendor_key"] == norm_company(want.vendor):
        return None
    if want.job_id is not None and held["job_id"] == want.job_id:
        return "block"
    if requisition is not None and held["requisition_id"] == requisition:
        return "block"
    client = norm_company(want.end_client)
    if client and held["end_client_key"] == client and similar_titles(held["title"], want.title):
        return "warn"
    return None


def alike(held: dict[str, Any], want: RtrCheckIn, seen: dict[UUID, Opening]) -> str | None:
    """'warn' when another vendor's linked posting scores as likely the same opening."""
    if held["vendor_key"] == norm_company(want.vendor) or want.job_id is None:
        return None
    mine, theirs = seen.get(want.job_id), seen.get(held["job_id"])
    if mine is None or theirs is None:
        return None
    score = similarity(mine, theirs)
    return "warn" if score is not None and score >= SUGGEST_AT else None


FINGERPRINT_DAYS = 7
_RATE_BAND = Decimal("1.1")  # vendors mark one client rate up or down by about 10%


def same_rate_band(a: Decimal, b: Decimal) -> bool:
    return min(a, b) > 0 and max(a, b) <= min(a, b) * _RATE_BAND


def top_skills(text: str | None) -> list[str]:
    """The first 3 skills the text names, in the order the text names them (required ones
    first, then nice-to-have); [] when none."""
    text = text or ""
    found = job_skills(text, [])

    def first(skill: dict[str, Any]) -> int:  # shortcut: an alias spelled differently sorts last
        # whole word only: "Java" is not inside "JavaScript"; \b would miss "C++" and "C#"
        hit = re.search(r"(?<!\w)" + re.escape(skill["name"]) + r"(?!\w)", text, re.IGNORECASE)
        return hit.start() if hit else len(text)

    ordered = sorted(found["required"], key=first) + sorted(found["nice_to_have"], key=first)
    return [s["name"] for s in ordered[:3]]


def fingerprint(
    held: dict[str, Any], held_text: str | None, want: RtrCheckIn, now: datetime
) -> RtrFingerprintHit | None:
    """CO-RTR-07: every fact must be known on both sides and match, or there is no hint."""
    client = norm_company(want.end_client)
    days = (now - held["signed_at"]).days
    if (
        held["vendor_key"] == norm_company(want.vendor)
        or not client
        or held["end_client_key"] != client
        or not similar_titles(held["title"], want.title)
        or now - held["signed_at"] > timedelta(days=FINGERPRINT_DAYS)
        or held["rate_per_hour"] is None
        or want.rate_per_hour is None
        or not same_rate_band(held["rate_per_hour"], want.rate_per_hour)
    ):
        return None
    mine, theirs = top_skills(want.rtr_text), top_skills(held_text)
    shared = {s.casefold() for s in mine} & {s.casefold() for s in theirs}
    if len(mine) < 2 or len(theirs) < 2 or len(shared) < 2:
        return None
    return RtrFingerprintHit(
        rtr_id=held["id"],
        vendor=held["vendor"],
        signed_at=held["signed_at"],
        days_apart=days,
        facts=[
            RtrFingerprintFact(
                fact="End client", ours=want.end_client or "", theirs=held["end_client"]
            ),
            RtrFingerprintFact(fact="Job title", ours=want.title, theirs=held["title"]),
            RtrFingerprintFact(
                fact="Rate",
                ours=f"${want.rate_per_hour.normalize():f}/hr",
                theirs=f"${held['rate_per_hour'].normalize():f}/hr",
            ),
            RtrFingerprintFact(fact="Top skills", ours=", ".join(mine), theirs=", ".join(theirs)),
        ],
    )


class NotByAPersonError(RuntimeError):
    """CO-RTR-06: an RTR is made or changed only by the person in the app, never by a task."""


def _by_a_person(who: Principal) -> None:
    # A caller built by a background task carries no session (account/tasks.py, workers).
    if not who.session_hash:
        raise NotByAPersonError("An RTR is only made or changed by the person, in the app.")


class Opener:
    """Opens sealed RTR fields, reading each owner's data key once."""

    def __init__(self, conn: AsyncConnection, kek: Kek) -> None:
        self.conn, self.kek, self.keys = conn, kek, dict[UUID, bytes]()

    async def key(self, owner: UUID) -> bytes:
        if owner not in self.keys:
            self.keys[owner] = await crypto.data_key(self.conn, self.kek, owner)
        return self.keys[owner]

    async def out(self, workspace_id: UUID, row: dict[str, Any]) -> RtrOut:
        dek = await self.key(row["user_id"])
        opened = {
            name: crypto.unseal(dek, sealed, _ad(name, workspace_id, row)).decode()
            if (sealed := row[f"{name}_enc"]) is not None
            else None
            for name in SEALED
        }
        return RtrOut.model_validate(row | opened | {"client_unknown": row["end_client"] is None})


def _ad(name: str, workspace_id: UUID, row: dict[str, Any]) -> bytes:
    return crypto.bound_to("rtr_records", f"{name}_enc", workspace_id, row["user_id"], row["id"])


def _seal(
    dek: bytes, name: str, text: str | None, workspace_id: UUID, row: dict[str, Any]
) -> bytes | None:
    return None if text is None else crypto.seal(dek, text.encode(), _ad(name, workspace_id, row))


async def _holders(
    conn: AsyncConnection, workspace_id: UUID, want: RtrCheckIn
) -> list[tuple[dict[str, Any], str]]:
    requisition = None
    if want.job_id is not None:
        visible, requisition = await repo.job_requisition(conn, want.job_id)
        if not visible:
            raise NotFoundError
    held = await repo.active(conn, workspace_id)
    found = [(r, same_opening(r, want, requisition)) for r in held]
    unsure = {r["job_id"] for r, how in found if how is None and r["job_id"] is not None}
    if want.job_id is not None and unsure - {want.job_id}:
        seen = await jobs.openings(conn, [want.job_id, *unsure])
        found = [(r, how or alike(r, want, seen)) for r, how in found]
    # Blocks first, so the 409 names the RTR that cannot be overridden.
    return sorted([(r, how) for r, how in found if how], key=lambda pair: pair[1] != "block")


async def holders_for_job(
    conn: AsyncConnection,
    workspace_id: UUID,
    job_id: UUID,
    title: str | None,
    end_client: str | None,
) -> list[tuple[dict[str, Any], str]]:
    """Active RTRs given for this job or one that looks the same, as (row, 'block' | 'warn').
    No vendor is named (a mail names a person, not always its company), so none is skipped."""
    want = RtrCheckIn.model_construct(
        vendor="", title=title or "", end_client=end_client, job_id=job_id
    )
    return await _holders(conn, workspace_id, want)


async def check(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, want: RtrCheckIn
) -> RtrCheckOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        holders = await _holders(conn, who.workspace_id, want)
        opener = Opener(conn, kek)
        conflicts = [await opener.out(who.workspace_id, r) for r, _ in holders]
        avoided, reason = await vendors.avoided(conn, who.workspace_id, norm_company(want.vendor))
        hints = await _same_job_hints(conn, opener, who.workspace_id, want)
    return RtrCheckOut(
        conflicts=conflicts,
        client_unknown=want.end_client is None,
        blocked=any(how == "block" for _, how in holders),
        vendor_avoided=avoided,
        avoid_reason=reason,
        vendor_trust=await vendor_trust(pool, who, norm_company(want.vendor)),
        same_job_hints=hints,
    )


async def _same_job_hints(
    conn: AsyncConnection, opener: Opener, workspace_id: UUID, want: RtrCheckIn
) -> list[RtrFingerprintHit]:
    now = datetime.now(UTC)
    hits = []
    for row in await repo.active(conn, workspace_id):
        if row["rate_per_hour"] is None or now - row["signed_at"] > timedelta(
            days=FINGERPRINT_DAYS
        ):
            continue  # unknown or too old: never a match, so its sealed text stays closed
        text = (await opener.out(workspace_id, row)).rtr_text
        if hit := fingerprint(row, text, want, now):
            hits.append(hit)
    return hits


async def create_rtr(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, want: RtrIn, key: UUID
) -> RtrOut:
    _by_a_person(who)
    signed_at = want.signed_at or datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        opener = Opener(conn, kek)
        dek = await opener.key(who.user_id)
        mac = crypto.file_mac(dek, want.model_dump_json().encode())
        await repo.lock_workspace(conn, who.workspace_id)
        if (earlier := await repo.by_key(conn, who.workspace_id, key)) is not None:
            if earlier["request_mac"] != mac:
                raise IdempotencyKeyReusedError
            return await opener.out(who.workspace_id, earlier)
        if want.mail_message_id is not None and not await _own_mail(
            conn, who, want.mail_message_id
        ):
            raise NotFoundError
        holders = await _holders(conn, who.workspace_id, want)
        if holders and (holders[0][1] == "block" or want.override_reason is None):
            first, how = holders[0]
            raise RtrConflictError(
                rtr_id=str(first["id"]),
                vendor=first["vendor"],
                end_client=first["end_client"],
                signed_at=first["signed_at"].isoformat(),
                can_override=how != "block",
            )
        row: dict[str, Any] = {"id": uuid7(), "user_id": who.user_id}
        sealed = {
            f"{name}_enc": _seal(dek, name, getattr(want, name), who.workspace_id, row)
            for name in SEALED
        }
        await repo.insert(
            conn,
            want.model_dump(exclude={"signed_at", "expires_on", *SEALED})
            | row
            | sealed
            | {
                "workspace_id": who.workspace_id,
                "idempotency_key": key,
                "request_mac": mac,
                "vendor_key": norm_company(want.vendor),
                "end_client_key": norm_company(want.end_client),
                "signed_at": signed_at,
                "expires_on": want.expires_on or (signed_at.date() + timedelta(DEFAULT_DAYS)),
            },
        )
        await vendors.ensure(
            conn,
            who.workspace_id,
            who.user_id,
            {"name": want.vendor, "vendor_key": norm_company(want.vendor)},
        )
        saved = await repo.get(conn, who.workspace_id, row["id"])
        if saved is None:
            raise RuntimeError("rtr vanished after insert")
        return await opener.out(who.workspace_id, saved)


async def _own_mail(conn: AsyncConnection, who: Principal, mail_id: UUID) -> bool:
    return await mail.one(conn, mail.Scope(who.workspace_id, who.user_id), mail_id) is not None


async def list_rtrs(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    status: str | None,
    vendor: str | None,
    end_client: str | None,
    cursor: str | None,
    limit: int,
) -> RtrListOut:
    after = read_cursor(cursor) if cursor else None
    vendor_key = norm_company(vendor) if vendor is not None else None
    client_key = norm_company(end_client) if end_client is not None else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_page(
            conn, who.workspace_id, status, vendor_key, client_key, after, limit + 1
        )
        opener = Opener(conn, kek)
        items = [await opener.out(who.workspace_id, r) for r in rows[:limit]]
    last = rows[limit - 1] if len(rows) > limit else None
    return RtrListOut(
        items=items,
        next_cursor=write_cursor(last["signed_at"], last["id"]) if last else None,
    )


async def get_rtr(pool: AsyncConnectionPool, kek: Kek, who: Principal, rtr_id: UUID) -> RtrOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, rtr_id)
        if row is None:
            raise NotFoundError
        return await Opener(conn, kek).out(who.workspace_id, row)


async def update_rtr(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, rtr_id: UUID, change: RtrPatch
) -> RtrOut:
    _by_a_person(who)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, rtr_id)
        if row is None:
            raise NotFoundError
        opener = Opener(conn, kek)
        notes = _seal(
            await opener.key(row["user_id"]), "notes", change.notes, who.workspace_id, row
        )
        await repo.update(conn, who.workspace_id, rtr_id, change.status == "withdrawn", notes)
        row = await repo.get(conn, who.workspace_id, rtr_id)
        if row is None:
            raise NotFoundError
        return await opener.out(who.workspace_id, row)


def _indented(value: str | None, empty: str) -> list[str]:
    """Every user line is indented so none can look like a header line of the proof file."""
    if value and value.strip():
        return ["  " + line for line in value.splitlines()]
    return [f"  {empty}"]


async def _mail_section(
    conn: AsyncConnection, opener: Opener, who: Principal, mail_id: UUID | None
) -> list[str]:
    """The linked vendor mail as text lines, or the line saying none is attached. Mail text is
    data: it is only written into the file, indented, never run or rendered."""
    row = (
        await mail.one(conn, mail.Scope(who.workspace_id, who.user_id), mail_id)
        if mail_id
        else None
    )
    if row is None:
        return ["Vendor email: No vendor email is attached to this RTR."]
    body = None
    if row["body_enc"]:
        dek = await opener.key(who.user_id)
        body = mail.unseal(
            dek,
            row["body_enc"],
            mail.Scope(who.workspace_id, who.user_id),
            "mail_messages",
            "body_enc",
            row["id"],
        )

    def one(value: object) -> str:
        return " ".join(str(value).split())

    return [
        "Vendor email:",
        f"  From: {one(row['from_address'])}",
        f"  Received: {row['received_at'].astimezone(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
        f"  Subject: {one(row['subject'])}",
        "  Body:",
        # one step deeper than "Body:" so a body line "Received: x" cannot look like a header
        *["  " + x for x in _indented(body, "(CareerOS kept no body for this mail)")],
    ]


async def proof_text(pool: AsyncConnectionPool, kek: Kek, who: Principal, rtr_id: UUID) -> str:
    """One RTR as a plain-text file for the user's own records. Stored data only, no mail text."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, rtr_id)
        if row is None:
            raise NotFoundError
        opener = Opener(conn, kek)
        rtr = await opener.out(who.workspace_id, row)
        email = await _mail_section(conn, opener, who, rtr.mail_message_id)

    def utc(moment: datetime) -> str:
        return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")

    def one(value: str | None) -> str:
        return " ".join(value.split()) if value else ""

    lines = [
        "CareerOS copy of your own records; times are UTC; CareerOS cannot sign or notarise this.",
        "",
        f"RTR id: {rtr.id}",
        f"Vendor: {one(rtr.vendor)}",
        f"Prime vendor: {one(rtr.prime_vendor) or '-'}",
        f"End client: {one(rtr.end_client) or 'not named by the vendor'}",
        f"Job title: {one(rtr.title)}",
        f"Rate per hour: {rtr.rate_per_hour if rtr.rate_per_hour is not None else '-'}",
        f"Tax term: {rtr.tax_term.upper() if rtr.tax_term else '-'}",
        f"Blanket (any job at this client): {'Yes' if rtr.blanket else 'No'}",
        f"Signed: {utc(rtr.signed_at)}",
        f"Logged in CareerOS: {utc(rtr.created_at)}",
        f"Expires on: {rtr.expires_on.isoformat()}",
        f"Status: {rtr.status.capitalize()}",
        "",
        "RTR text:",
        *_indented(rtr.rtr_text, "(none saved)"),
        "",
        "Your notes:",
        *_indented(rtr.notes, "(none)"),
        "",
        *email,
        "",
    ]
    return "\n".join(lines)


async def export_csv(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> str:
    """Every RTR of the workspace, opened, as CSV text for Excel: a BOM first, CRLF line ends."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_page(conn, who.workspace_id, None, None, None, None, _ALL)
        opener = Opener(conn, kek)
        rtrs = [await opener.out(who.workspace_id, r) for r in rows]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for rtr in rtrs:
        writer.writerow(
            safe_cell(value)
            for value in (
                rtr.vendor,
                rtr.prime_vendor,
                rtr.end_client,
                rtr.title,
                str(rtr.rate_per_hour) if rtr.rate_per_hour is not None else None,
                rtr.tax_term.upper() if rtr.tax_term else None,
                rtr.signed_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M"),
                rtr.expires_on.isoformat(),
                rtr.status.capitalize(),
                "Yes" if rtr.blanket else "No",
                rtr.rtr_text,
                rtr.notes,
                rtr.override_reason,
            )
        )
    return "\ufeff" + out.getvalue()
