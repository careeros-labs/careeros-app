"""L6 bridge work: short paid work while the person looks for the main job.

Ported from careeros web/pages/career_tools.py (bridge_ok, R-421). A job shows only when every gate
passes, and unknown never passes: the posting names a short-term type (contract, contract-to-hire,
temporary, part-time, or C2C / 1099 pay), it has no warning sign, it is a work type, workplace,
place and pay the person chose (from the job card's own fit parts), and their own work status
clearly fits it (eligibility "match"; "check" is not enough). Rules only; nothing is fetched.
"""

import re
from typing import Any

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import MyApplication, my_applications
from careeros_api.bridge_work.schemas import BridgeJob, BridgeWorkOut
from careeros_api.identity import Principal
from careeros_api.jobs import repo
from careeros_api.jobs.schemas import JobCard
from careeros_api.jobs.service import job_card
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import default_preferences, work_status_waiting

SHORT_TERM = {
    "contract": "Contract",
    "contract_to_hire": "Contract-to-hire",
    "temporary": "Temporary",
    "part_time": "Part-time",
}
CONTRACT_PAY = {"c2c": "C2C", "corp_to_corp_ok": "C2C", "1099": "1099"}
SAME_PAY = {"w2_only": "w2", "corp_to_corp_ok": "c2c"}
MAX_ITEMS = 50
# shortcut: fit is scored in Python, so only the newest 500 short-term jobs are checked; store a
# fit per profile at ingest when people need more.
CANDIDATES = 500
NOTE = (
    "Based on the work status you gave and the posting's own words. General information, not"
    " legal advice: check with your DSO or an immigration attorney."
)


def check(card: JobCard, prefs: dict[str, Any] | None) -> tuple[bool, str]:
    """(True, why it passed) or (False, the first gate it failed), in plain words."""
    kinds = [SHORT_TERM[t] for t in card.employment_type.value or [] if t in SHORT_TERM]
    kinds += [CONTRACT_PAY[t] for t in card.tax_terms.value or [] if t in CONTRACT_PAY]
    if not kinds:
        return False, "The posting does not say it is contract, temporary or part-time work."
    if card.quality_flags:
        return False, f"Warning sign: {card.quality_flags[0].reason}"
    prefs = prefs or {}
    parts = {r.fact: r for r in card.fit.reasons} if card.fit else {}
    if _other(prefs.get("employment_types"), card.employment_type.value) or _other(
        _pay_terms(prefs.get("tax_terms")), _pay_terms(card.tax_terms.value)
    ):
        return False, "Not a work type you chose."
    if prefs.get("workplace") == "remote_only" and card.workplace != "remote":
        return False, "You chose remote only, and this job is not clearly remote."
    places = [_words(p) for p in prefs.get("places") or []]
    near = any(_has(_words(where), p) for p in places if p for where in card.locations)
    if places and card.workplace != "remote" and not near:
        return False, "Not in a place you chose."
    if "pay" in parts and parts["pay"].status == "miss":
        return False, parts["pay"].text
    if card.open_to_you and card.open_to_you.state == "not_open":  # a not_open card has no fit
        return False, card.open_to_you.reason
    if not prefs.get("work_status") or "eligibility" not in parts:
        return False, "Set your work status first; CareerOS does not guess it."
    if parts["eligibility"].status != "match":
        return False, parts["eligibility"].text
    where = f", {card.workplace}" if card.workplace else ""
    return True, f"{', '.join(dict.fromkeys(kinds))}{where}. {parts['eligibility'].text}"


def _words(place: str) -> list[str]:
    """Whole words, any capitals: "NY" is a word of "New York, NY", never a part of "Sunnyvale"."""
    return re.findall(r"\w+", place.casefold())


def _has(where: list[str], place: list[str]) -> bool:
    """The place's words, in a row. shortcut: no short forms ("LA" is not "Los Angeles"); add a
    table of them if people ask."""
    n = len(place)
    return any(where[i : i + n] == place for i in range(len(where) - n + 1))


def _other(wanted: Any, stated: Any) -> bool:
    """Both known and nothing in common. Not chosen or not stated decides nothing here."""
    return bool(wanted) and bool(stated) and not set(wanted) & set(stated)


def _pay_terms(terms: Any) -> list[str]:
    """W2-only is still W2 and C2C-OK is still C2C: a person who chose W2 keeps W2-only jobs."""
    return [SAME_PAY.get(t, t) for t in terms or [] if t not in ("no_c2c", "no_w2")]


def pick(
    rows: list[dict[str, Any]], mine: dict[Any, MyApplication], prefs: dict[str, Any]
) -> list[BridgeJob]:
    found = []
    for row in rows:
        card = job_card(row, mine.get(row["id"]), prefs)
        ok, why = check(card, prefs)
        if ok:
            found.append(BridgeJob(job=card, why=why))
            if len(found) == MAX_ITEMS:
                break
    return found


async def bridge_work(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> BridgeWorkOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        prefs = await default_preferences(conn, kek, who.workspace_id)
        if not prefs or not prefs.get("work_status"):
            if await work_status_waiting(conn, who.workspace_id):
                return BridgeWorkOut(
                    items=[], work_status_set=True, legal_reconfirm_due=True, note=NOTE
                )
            return BridgeWorkOut(items=[], work_status_set=False, note=NOTE)
        rows = await repo.short_term_jobs(
            conn, who.workspace_id, list(SHORT_TERM), list(CONTRACT_PAY), CANDIDATES
        )
        mine = await my_applications(conn, who.workspace_id, [row["id"] for row in rows])
    # Pure CPU: off the event loop, so other requests keep moving.
    items = await anyio.to_thread.run_sync(pick, rows, mine, prefs)
    return BridgeWorkOut(items=items, work_status_set=True, note=NOTE)
