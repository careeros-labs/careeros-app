"""Signal -> outcome log: for each signal a job showed (fit label, sponsorship in the posting, who
posted it), what followed the applications the person sent: a reply, an interview, an offer. Read
only; the insights small-number rule decides when a share means anything."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.followups.repo import REPLY_EVENT, REPLY_STAGES
from careeros_api.identity import Principal
from careeros_api.insights.schemas import SignalGroup, SignalName, SignalOutcomesOut, SignalRow
from careeros_api.insights.service import rate_of
from careeros_api.jobs.repo import get_job
from careeros_api.jobs.service import job_card
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import default_preferences

INTERVIEW = ["interview", "offer", "negotiating", "accepted"]
OFFER = ["offer", "negotiating", "accepted"]
NOT_SENT = ["saved", "withdrawn"]
NOTE = (
    "Fit is scored with your profile as it is now, not as it was when you applied. Under 5"
    " applications a group says only how many; under 30 there is no percent."
)
WORDS: dict[str, dict[str, str]] = {
    "fit": {
        "excellent": "Excellent fit",
        "good": "Good fit",
        "fair": "Fair fit",
        "low": "Low fit",
        "none": "No profile to score",
    },
    "sponsorship": {
        "offered": "Sponsorship offered",
        "not_offered": "No sponsorship",
        "unclear": "The posting says both",
        "unknown": "The posting does not say",
    },
    "poster": {
        "employer": "The employer",
        "staffing_agency": "A staffing agency",
        "prime_vendor": "A prime vendor",
        "implementation_partner": "An implementation partner",
        "consulting": "A consulting firm",
        "unknown": "Not known",
    },
}
TITLES: dict[SignalName, str] = {
    "fit": "Fit",
    "sponsorship": "Sponsorship in the posting",
    "poster": "Who posted it",
}
_SENT = """
SELECT a.job_id,
  (a.stage = ANY(%(reply)s) OR t.replied) AS replied,
  (a.stage = ANY(%(interview)s) OR t.interviewed) AS interviewed,
  (a.stage = ANY(%(offer)s) OR t.offered) AS offered
FROM applications a
JOIN LATERAL (
  SELECT least(a.applied_at, min(e.at) FILTER (WHERE e.to_stage <> ALL(%(not_sent)s))) AS sent,
    coalesce(bool_or({reply_event}), false) AS replied,
    coalesce(bool_or(e.to_stage = ANY(%(interview)s)), false) AS interviewed,
    coalesce(bool_or(e.to_stage = ANY(%(offer)s)), false) AS offered
  FROM application_events e
  WHERE e.workspace_id = a.workspace_id AND e.application_id = a.id
) t ON true
WHERE a.workspace_id = %(ws)s AND t.sent >= %(since)s
""".replace("{reply_event}", REPLY_EVENT)


def _signals(row: dict[str, Any], prefs: dict[str, Any] | None) -> dict[str, str]:
    card = job_card(row, None, prefs)
    sponsorship = (row["facts"].get("sponsorship") or {}).get("value")
    return {
        "fit": card.fit.label if card.fit else "none",
        "sponsorship": sponsorship if sponsorship in WORDS["sponsorship"] else "unknown",
        "poster": card.company.kind if card.company else "unknown",
    }


async def signal_outcomes(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, days: int
) -> SignalOutcomesOut:
    since = datetime.now(UTC) - timedelta(days=days)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        prefs = await default_preferences(conn, kek, who.workspace_id)
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                _SENT,
                {
                    "ws": who.workspace_id,
                    "since": since,
                    "reply": list(REPLY_STAGES),
                    "interview": INTERVIEW,
                    "offer": OFFER,
                    "not_sent": NOT_SENT,
                },
            )
            sent = await cur.fetchall()
        # shortcut: one job read per application; a person sends a few hundred at most.
        jobs = {row["job_id"]: await get_job(conn, row["job_id"]) for row in sent}
    tally: dict[str, dict[str, list[int]]] = {s: defaultdict(lambda: [0, 0, 0, 0]) for s in TITLES}
    for row in sent:
        job = jobs.get(row["job_id"])
        if job is None:
            continue
        for signal, value in _signals(job, prefs).items():
            counts = tally[signal][value]
            counts[0] += 1
            counts[1] += bool(row["replied"])
            counts[2] += bool(row["interviewed"])
            counts[3] += bool(row["offered"])
    mature = False  # a window ending today is never final
    return SignalOutcomesOut(
        days=days,
        applications=len(sent),
        signals=[
            SignalRow(
                signal=signal,
                title=TITLES[signal],
                groups=[
                    SignalGroup(
                        value=value,
                        label=WORDS[signal].get(value, value),
                        sent=n,
                        reply=rate_of(r, n, mature=mature),
                        interview=rate_of(i, n, mature=mature),
                        offer=rate_of(o, n, mature=mature),
                    )
                    for value, (n, r, i, o) in sorted(
                        tally[signal].items(), key=lambda kv: (-kv[1][0], kv[0])
                    )
                ],
            )
            for signal in TITLES
        ],
        note=NOTE,
    )
