"""The legal core waits for a fresh "still true" (CO-ANS-09, extends CO-AUTO-11): a legal answer or
the work status is used by fillers only while the person saved or confirmed it in the last 90 days,
and, for an answer, after the latest change of the work status (a new status can make an older
answer false). Pure rules on saved times; nothing is decrypted or deleted.
"""

from datetime import datetime, timedelta

RECONFIRM_AFTER = timedelta(days=90)
WORK_STATUS = "work_status"
# The book's legal core (CO-ANS-01); EEO answers are voluntary self-ID and do not expire.
CORE = {
    "authorized_to_work": "Are you authorized to work in the US?",
    "sponsorship": "Will you need visa sponsorship now or later?",
    "sponsorship_now": "Do you need visa sponsorship now?",
    "sponsorship_future": "Will you need visa sponsorship later?",
    "us_citizen": "Are you a US citizen?",
    "over_18": "Are you 18 or older?",
    "security_clearance": "Your security clearance",
}
LABELS = {WORK_STATUS: "Your work status", **CORE}


def stale(
    answers: dict[str, datetime],
    status: tuple[datetime, int] | None,
    confirmed_at: datetime | None,
    now: datetime,
) -> list[str]:
    """Keys waiting for "still true", in LABELS order. `answers`: legal answer key -> saved at;
    `status`: the work status's (saved at, version); `confirmed_at`: the last "still true"."""
    floor = now - RECONFIRM_AFTER
    # Only a change counts: the first save of the status (version 1) puts nothing on hold.
    changed = status[0] if status and status[1] > 1 else None
    saved = {k: t for k, t in answers.items() if k in CORE}
    if status:
        saved[WORK_STATUS] = status[0]
    out = []
    for key in LABELS:
        if key not in saved:
            continue
        trusted = max(saved[key], confirmed_at) if confirmed_at else saved[key]
        bar = max(floor, changed) if changed and key != WORK_STATUS else floor
        if trusted < bar:
            out.append(key)
    return out
