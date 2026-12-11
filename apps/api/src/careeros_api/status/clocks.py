"""Work permit clocks. An end date is stored only with the person's explicit OK, sealed with their
own key; days left, the "file now" window and the 90-day re-confirm are worked out on read from
rules/status_clocks.json. General information, never a decision about anyone's case."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform import crypto, legal_log
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ConsentRequiredError, NotFoundError
from careeros_api.platform.rules_release import NOT_REVIEWED, reviewed
from careeros_api.profile import own_preferences
from careeros_api.status.cpt import cpt_clock
from careeros_api.status.grace import grace, warning_for
from careeros_api.status.rule_changes import last_change
from careeros_api.profile import own_preferences, work_status_trusted_at
from careeros_api.status.grace import grace
from careeros_api.status.rule_changes import last_change, last_change_for
from careeros_api.status.rules_file import RULES_FILE, rules
from careeros_api.status.schemas import (
    CPT_KINDS,
    StatusClock,
    StatusCptIn,
    StatusCptOut,
    StatusDateIn,
    StatusDeadlineOffer,
    StatusKind,
    StatusOut,
    StatusReportingReminder,
    StatusRuleNotice,
    StatusVisaGraceOut,
    UnemploymentIn,
    UnemploymentOut,
)
from careeros_api.status.work_rules import file as work_rules

# CO-USR-03: only an in_force rule sets a number; the others are dated sentences (or the record).
STATES = frozenset({"in_force", "proposed", "final_not_in_force", "court_blocked", "expired"})


def check_rules() -> None:
    """At start-up: the file is the released one and each number has exactly one rule in force,
    so a bad deploy fails before it serves, not on someone's status page."""
    for name in (
        "h1b_grace_days",
        "tn_e3_grace_days",
        "cpt_full_time_limit_months",
        "opt_unemployment_days",
        "stem_unemployment_days",
    ):
        in_force_value(rules()["rules"], name)


def in_force_value(entries: list[dict[str, Any]], name: str) -> Any:
    """The one value an in_force rule sets for `name`; none or two in force is a broken file."""
    values = [r["sets"][name] for r in entries if r["state"] == "in_force" and name in r["sets"]]
    if len(values) != 1:
        raise ValueError(f"{len(values)} rules in force set {name}; exactly one must")
    return values[0]


def not_in_force_notes(entries: list[dict[str, Any]], name: str) -> list[str]:
    """The dated sentences of rules that would change `name` but are not in force; an expired rule
    gives none."""
    return [
        r["note"]
        for r in entries
        if name in r["sets"] and r["state"] not in ("in_force", "expired")
    ]


def rule_notices(entries: list[dict[str, Any]]) -> list[StatusRuleNotice]:
    """One dated card for each rule that is proposed, final but not in force, or court-blocked."""
    return [
        StatusRuleNotice.model_validate({**r, "published": r["date"]})
        for r in entries
        if r["state"] in ("proposed", "final_not_in_force", "court_blocked")
    ]


def deadline_offer(
    counting: list[tuple[str, int]], typical: dict[str, Any]
) -> StatusDeadlineOffer | None:
    """The shortest running clock, when it is shorter than the dated typical search."""
    if not counting:
        return None
    label, days_left = min(counting, key=lambda c: c[1])
    if days_left >= typical["days"]:
        return None
    return StatusDeadlineOffer(
        label=label,
        days_left=days_left,
        typical_days=typical["days"],
        as_of=typical["as_of"],
        source=typical["source"],
        source_url=typical["source_url"],
    )


def reporting_reminders(
    starts: list[date], today: date, rule: dict[str, Any]
) -> list[StatusReportingReminder]:
    """A job that started in the last 30 days or starts in the next 14 has a window of
    rule["days"] days from its start to tell the DSO; one past due stays for the month."""
    out = []
    for start in sorted(starts):
        if not today - timedelta(days=30) <= start <= today + timedelta(days=14):
            continue
        due = start + timedelta(days=rule["days"])
        out.append(
            StatusReportingReminder(
                start_date=start,
                due_on=due,
                days_left=(due - today).days,
                label=rule["label"],
                act=rule["act"],
                source=rule["source"],
                source_url=rule["source_url"],
            )
        )
    return out


async def _job_starts(conn: AsyncConnection, who: Principal) -> list[date]:
    cur = await conn.execute(
        "SELECT start_date FROM contracts WHERE workspace_id = %s AND user_id = %s"
        " AND start_date IS NOT NULL",
        (who.workspace_id, who.user_id),
    )
    return [row[0] for row in await cur.fetchall()]


def rules_may_have_changed(checked: date, today: date) -> bool:
    review_days: int = rules()["review_days"]
    return (today - checked).days > review_days


def needs_confirm(confirmed_at: datetime, now: datetime) -> bool:
    """Not confirmed for 90 days, or saved before a rule last changed state."""
    changed = last_change()
    return confirmed_at <= now - timedelta(days=rules()["confirm_days"]) or (
        changed is not None and confirmed_at.date() < changed
    )


def _ad(who: Principal, row_id: UUID) -> bytes:
    return crypto.bound_to("status_dates", "ends_on_enc", who.workspace_id, who.user_id, row_id)


def _clock(row: dict[str, Any], ends_on: date, today: date, now: datetime) -> StatusClock:
    rule = rules()["clocks"][row["kind"]]
    days_left = (ends_on - today).days
    window = rule["act_from_days"]
    acting = window is not None and 0 <= days_left <= window
    return StatusClock(
        id=row["id"],
        kind=row["kind"],
        label=rule["label"],
        ends_on=ends_on,
        days_left=days_left,
        act=rule["act"] if acting else None,
        warning=warning_for(days_left, rule["warn_at"]),
        source=rule["source"],
        needs_confirm=needs_confirm(row["confirmed_at"], now),
        confirmed_at=row["confirmed_at"],
        version=row["version"],
    )


async def _rows(
    conn: AsyncConnection, who: Principal, kind: StatusKind | None = None
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, kind, ends_on_enc, confirmed_at, version FROM status_dates"
            " WHERE workspace_id = %s AND user_id = %s AND (%s::text IS NULL OR kind = %s)",
            (who.workspace_id, who.user_id, kind, kind),
        )
        return await cur.fetchall()


async def _dates(
    conn: AsyncConnection, kek: Kek, who: Principal, rows: list[dict[str, Any]]
) -> list[tuple[dict[str, Any], date]]:
    if not rows:
        return []
    dek = await crypto.data_key(conn, kek, who.user_id)
    return [
        (
            row,
            date.fromisoformat(
                crypto.unseal(dek, row["ends_on_enc"], _ad(who, row["id"])).decode()
            ),
        )
        for row in rows
    ]


async def _opened(
    conn: AsyncConnection, kek: Kek, who: Principal, rows: list[dict[str, Any]]
) -> list[StatusClock]:
    """The permit end-date clocks; the CPT start and end dates are not clocks of their own."""
    now = datetime.now(UTC)
    out = [
        _clock(row, ends_on, now.date(), now)
        for row, ends_on in await _dates(conn, kek, who, rows)
        if row["kind"] not in CPT_KINDS
    ]
    return sorted(out, key=lambda c: (c.ends_on, c.kind))


async def _cpt(
    conn: AsyncConnection, kek: Kek, who: Principal, rows: list[dict[str, Any]]
) -> StatusCptOut | None:
    saved = {row["kind"]: day for row, day in await _dates(conn, kek, who, rows)}
    if "cpt_start" not in saved:
        return None
    limit = in_force_value(rules()["rules"], "cpt_full_time_limit_months")
    return cpt_clock(
        saved["cpt_start"], saved.get("cpt_end"), datetime.now(UTC).date(), limit, rules()["cpt"]
    )


async def status(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> StatusOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _rows(conn, who)
        clocks = await _opened(conn, kek, who, rows)
        cpt = await _cpt(conn, kek, who, rows)
        unemployment = await _unemployment(conn, kek, who, {c.kind: c.ends_on for c in clocks})
        prefs = await own_preferences(conn, kek, who)
        lawyer_checked = await reviewed(conn, RULES_FILE.name)
        trusted_at = await work_status_trusted_at(conn, who)
        rule = rules()["reporting"]
        starts = (
            await _job_starts(conn, who)
            if prefs and prefs.work_status in rule["applies_to"]
            else []
        )
    h1b = None
    if prefs and prefs.work_status == "h1b" and prefs.h1b_last_work_day:
        rule = rules()["h1b_grace"]
        days = in_force_value(rules()["rules"], "h1b_grace_days")
        h1b = grace(prefs.h1b_last_work_day, prefs.h1b_i94_end, datetime.now(UTC).date(), days)
        if h1b:
            source = " ".join(
                [rule["source"], *not_in_force_notes(rules()["rules"], "h1b_grace_days")]
            )
            h1b = h1b.model_copy(update={"note": rule["note"], "source": source})
    visa = None
    if prefs and prefs.work_status == "other" and prefs.work_status_detail in ("tn", "e3"):
        visa = _visa_grace(prefs.work_status_detail, prefs.h1b_last_work_day, prefs.h1b_i94_end)
    changed = last_change_for(prefs.work_status if prefs else None)
    ask_again = bool(trusted_at and changed and trusted_at.date() < changed)
    checked = date.fromisoformat(rules()["checked"])
    running = [(c.label, c.days_left) for c in clocks if c.days_left >= 0]
    if unemployment:
        running.append(("Days without a job on OPT", unemployment.days_left))
    if h1b and not h1b.ended:
        running.append(("H-1B grace period", h1b.days_left))
    if visa and not visa.ended:
        running.append((f"{visa.kind.upper()} grace period", visa.days_left))
    return StatusOut(
        clocks=clocks,
        checked=checked,
        rules_may_have_changed=rules_may_have_changed(checked, datetime.now(UTC).date()),
        note=rules()["note"] if lawyer_checked else f"{rules()['note']} {NOT_REVIEWED}",
        unemployment=unemployment,
        rule_notices=rule_notices(rules()["rules"] + work_rules()["rules"]),
        reporting=reporting_reminders(starts, datetime.now(UTC).date(), rule),
        deadline_offer=deadline_offer(running, rules()["typical_search"]),
        h1b_grace=h1b,
        visa_grace=visa,
        cpt=cpt,
        work_status_needs_confirm=ask_again,
        work_status_rule_changed_on=changed if ask_again else None,
    )


def _visa_grace(
    kind: Literal["tn", "e3"], last: date | None, i94_end: date | None
) -> StatusVisaGraceOut | None:
    """The TN / E-3 grace clock; reuses the H-1B date math with the days the TN / E-3 rule sets."""
    rule = rules()["tn_e3_grace"]
    days = in_force_value(rules()["rules"], "tn_e3_grace_days")
    found = grace(last, i94_end, datetime.now(UTC).date(), days) if last else None
    if found is None:
        return None
    # A proposal to end the grace period covers TN and E-3 too; its dated sentence rides along.
    notes = not_in_force_notes(rules()["rules"], "h1b_grace_days")
    return StatusVisaGraceOut(
        **found.model_dump(exclude={"note", "source"}),
        note=rule["note"],
        source=" ".join([rule["source"], *notes]),
        kind=kind,
        warning=warning_for(found.days_left, rule["warn_at"]) if not found.ended else None,
        source_url=rule["source_url"],
    )


async def _upsert(
    conn: AsyncConnection, kek: Kek, who: Principal, kind: str, ends_on: date
) -> UUID:
    cur = await conn.execute(
        "SELECT id FROM status_dates WHERE workspace_id = %s AND user_id = %s AND kind = %s"
        " FOR UPDATE",
        (who.workspace_id, who.user_id, kind),
    )
    found = await cur.fetchone()
    row_id = found[0] if found else uuid7()
    dek = await crypto.data_key(conn, kek, who.user_id)
    sealed = crypto.seal(dek, ends_on.isoformat().encode(), _ad(who, row_id))
    if found:
        await conn.execute(
            "UPDATE status_dates SET ends_on_enc = %s, confirmed_at = now(),"
            " version = version + 1 WHERE workspace_id = %s AND id = %s",
            (sealed, who.workspace_id, row_id),
        )
    else:
        await conn.execute(
            "INSERT INTO status_dates (id, workspace_id, user_id, kind, ends_on_enc)"
            " VALUES (%s, %s, %s, %s, %s)",
            (row_id, who.workspace_id, who.user_id, kind, sealed),
        )
    return row_id


async def put(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, kind: StatusKind, body: StatusDateIn
) -> StatusClock:
    """Saving again replaces the date and counts as confirming it."""
    if not body.consent:
        raise ConsentRequiredError(field="consent")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        had_any = bool(await _rows(conn, who))
        row_id = await _upsert(conn, kek, who, kind, body.ends_on)
        clock = (await _opened(conn, kek, who, await _rows(conn, who, kind)))[0]
    if not had_any:
        await _log(who, "consent.given", row_id)
    return clock


async def put_cpt(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, body: StatusCptIn
) -> StatusCptOut:
    """The CPT start (and end, or none = still going); saving again replaces both."""
    if not body.consent:
        raise ConsentRequiredError(field="consent")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        had_any = bool(await _rows(conn, who))
        row_id = await _upsert(conn, kek, who, "cpt_start", body.cpt_start)
        if body.cpt_end is not None:
            await _upsert(conn, kek, who, "cpt_end", body.cpt_end)
        else:
            await conn.execute(
                "DELETE FROM status_dates WHERE workspace_id = %s AND user_id = %s"
                " AND kind = 'cpt_end'",
                (who.workspace_id, who.user_id),
            )
        out = await _cpt(conn, kek, who, await _rows(conn, who))
    if out is None:
        raise RuntimeError("the CPT start date vanished inside its own transaction")
    if not had_any:
        await _log(who, "consent.given", row_id)
    return out


async def delete_cpt(pool: AsyncConnectionPool, who: Principal) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM status_dates WHERE workspace_id = %s AND user_id = %s"
            " AND kind IN ('cpt_start', 'cpt_end') RETURNING id",
            (who.workspace_id, who.user_id),
        )
        gone = await cur.fetchall()
        left = await _rows(conn, who)
    if not gone:
        raise NotFoundError
    if not left:
        await _log(who, "consent.withdrawn", gone[0][0])


async def delete(pool: AsyncConnectionPool, who: Principal, kind: StatusKind | None) -> None:
    """One kind, or every date (kind None): deleting all takes the OK back."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM status_dates WHERE workspace_id = %s AND user_id = %s"
            " AND (%s::text IS NULL OR kind = %s) RETURNING id",
            (who.workspace_id, who.user_id, kind, kind),
        )
        gone = await cur.fetchall()
        if kind is None:
            counter = await conn.execute(
                "DELETE FROM status_unemployment WHERE workspace_id = %s AND user_id = %s"
                " RETURNING id",
                (who.workspace_id, who.user_id),
            )
            gone += await counter.fetchall()
        left = await _rows(conn, who)
    if kind is not None and not gone:
        raise NotFoundError
    if gone and not left:
        await _log(who, "consent.withdrawn", gone[0][0])


async def _log(who: Principal, action: str, row_id: UUID) -> None:
    await legal_log.record(
        action,
        "ok",
        actor_id=who.user_id,
        workspace_id=who.workspace_id,
        object_type="status_dates",
        object_id=row_id,
    )


def days_without_work(
    opt_start: date,
    today: date,
    worked: list[tuple[date, date]],
    sevis: tuple[int, date] | None = None,
) -> int:
    """Days on OPT without a job, counting the start day as day 1 (book: day 90 of an OPT that
    starts 1 Jun 2027 is 29 Aug 2027). A count the person typed from their DSO (days, as of a
    date) wins: only the days after it are added. Overlapping work counts once."""
    first = opt_start if sevis is None else max(opt_start, sevis[1] + timedelta(days=1))
    base = 0 if sevis is None else sevis[0]
    if today < first:
        return base
    # Worked periods cut to the counted window, sorted and merged, so overlaps count once.
    covered = 0
    last_end: date | None = None
    for start, end in sorted((max(s, first), min(e, today)) for s, e in worked):
        if start > end:
            continue
        if last_end is not None and start <= last_end:
            start = last_end + timedelta(days=1)
        if start <= end:
            covered += (end - start).days + 1
        last_end = end if last_end is None else max(last_end, end)
    return base + (today - first).days + 1 - covered


def _unemployment_ad(who: Principal, column: str, row_id: UUID) -> bytes:
    return crypto.bound_to("status_unemployment", column, who.workspace_id, who.user_id, row_id)


async def _worked(
    conn: AsyncConnection, who: Principal, dates: dict[str, date], today: date
) -> list[tuple[date, date]]:
    """The person's contracts in Money as worked days. On STEM OPT, C2C and 1099 work is not a
    job (book: idea/people.md), so those count only up to the OPT end date."""
    rule = rules()["unemployment"]
    stem_from = dates.get("opt_end") if "stem_opt_end" in dates else None
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT start_date, end_date, status, rate_history -> -1 ->> 'tax_term' AS tax_term"
            " FROM contracts WHERE workspace_id = %s AND user_id = %s AND start_date IS NOT NULL",
            (who.workspace_id, who.user_id),
        )
        rows = await cur.fetchall()
    worked = []
    for row in rows:
        # A contract that became a full-time job is still work after its planned end.
        end = today if row["status"] == "converted" or not row["end_date"] else row["end_date"]
        if stem_from is not None and row["tax_term"] in rule["not_work_on_stem"]:
            end = min(end, stem_from)
        if end >= row["start_date"]:
            worked.append((row["start_date"], min(end, today)))
    return worked


def _warning(used: int, limit: int) -> str | None:
    if used >= limit:
        return f"Over {limit} days without a job by this count. Talk to your DSO now."
    if any(used >= limit - before for before in rules()["unemployment"]["warn_before"]):
        return f"Day {used} of {limit} without a job. Talk to your DSO now."
    return None


async def _unemployment(
    conn: AsyncConnection, kek: Kek, who: Principal, dates: dict[str, date]
) -> UnemploymentOut | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, opt_start_enc, sevis_enc, confirmed_at, version FROM status_unemployment"
            " WHERE workspace_id = %s AND user_id = %s",
            (who.workspace_id, who.user_id),
        )
        row = await cur.fetchone()
    if row is None:
        return None
    dek = await crypto.data_key(conn, kek, who.user_id)
    ad = _unemployment_ad(who, "opt_start_enc", row["id"])
    opt_start = date.fromisoformat(crypto.unseal(dek, row["opt_start_enc"], ad).decode())
    sevis = None
    if row["sevis_enc"] is not None:
        ad = _unemployment_ad(who, "sevis_enc", row["id"])
        typed = json.loads(crypto.unseal(dek, row["sevis_enc"], ad))
        sevis = (int(typed["days"]), date.fromisoformat(typed["as_of"]))
    now = datetime.now(UTC)
    rule = rules()["unemployment"]
    name = "stem_unemployment_days" if "stem_opt_end" in dates else "opt_unemployment_days"
    limit = in_force_value(rules()["rules"], name)
    used = days_without_work(
        opt_start, now.date(), await _worked(conn, who, dates, now.date()), sevis
    )
    return UnemploymentOut(
        id=row["id"],
        opt_start=opt_start,
        days_used=used,
        limit=limit,
        days_left=max(0, limit - used),
        from_sevis=sevis is not None,
        sevis_days=sevis[0] if sevis else None,
        sevis_as_of=sevis[1] if sevis else None,
        warning=_warning(used, limit),
        note=rule["note"],
        source=rule["source"],
        needs_confirm=needs_confirm(row["confirmed_at"], now),
        confirmed_at=row["confirmed_at"],
        version=row["version"],
    )


async def put_unemployment(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, body: UnemploymentIn
) -> UnemploymentOut:
    """Store or replace the OPT start date and the DSO count; saving again confirms them."""
    if not body.consent:
        raise ConsentRequiredError(field="consent")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT id FROM status_unemployment WHERE workspace_id = %s AND user_id = %s"
            " FOR UPDATE",
            (who.workspace_id, who.user_id),
        )
        found = await cur.fetchone()
        row_id = found[0] if found else uuid7()
        dek = await crypto.data_key(conn, kek, who.user_id)
        start = crypto.seal(
            dek, body.opt_start.isoformat().encode(), _unemployment_ad(who, "opt_start_enc", row_id)
        )
        sevis = None
        if body.sevis_days is not None and body.sevis_as_of is not None:
            typed = {"days": body.sevis_days, "as_of": body.sevis_as_of.isoformat()}
            sevis = crypto.seal(
                dek, json.dumps(typed).encode(), _unemployment_ad(who, "sevis_enc", row_id)
            )
        if found:
            await conn.execute(
                "UPDATE status_unemployment SET opt_start_enc = %s, sevis_enc = %s,"
                " confirmed_at = now(), version = version + 1"
                " WHERE workspace_id = %s AND id = %s",
                (start, sevis, who.workspace_id, row_id),
            )
        else:
            await conn.execute(
                "INSERT INTO status_unemployment (id, workspace_id, user_id, opt_start_enc,"
                " sevis_enc) VALUES (%s, %s, %s, %s, %s)",
                (row_id, who.workspace_id, who.user_id, start, sevis),
            )
        opened = await _opened(conn, kek, who, await _rows(conn, who))
        dates: dict[str, date] = {c.kind: c.ends_on for c in opened}
        out = await _unemployment(conn, kek, who, dates)
    if out is None:
        raise RuntimeError("the OPT counter row vanished inside its own transaction")
    if not found:
        await _log(who, "consent.given", row_id)
    return out


async def delete_unemployment(pool: AsyncConnectionPool, who: Principal) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM status_unemployment WHERE workspace_id = %s AND user_id = %s RETURNING id",
            (who.workspace_id, who.user_id),
        )
        gone = await cur.fetchone()
    if gone is None:
        raise NotFoundError
    await _log(who, "consent.withdrawn", gone[0])
