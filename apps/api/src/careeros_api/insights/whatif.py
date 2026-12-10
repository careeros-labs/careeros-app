"""What-if: how many more of the week's jobs would be strong matches if one saved preference
changed. Ported from careeros insights/whatif.py. It scores a copy of the default profile's
preferences with the same fit and Today rules, and never saves; changing a preference stays the
person's own step in their profile.
"""

import copy
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, get_args

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.insights.schemas import WhatIfChange, WhatIfKey, WhatIfOut
from careeros_api.jobs.repo import fresh_jobs
from careeros_api.jobs.schemas import EmploymentType, TaxTerm
from careeros_api.jobs.service import job_card
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import default_preferences
from careeros_api.today.service import CANDIDATES, strong_matches

# A week, not Today's one day: one day of jobs is too few to show what a change would bring.
WINDOW = timedelta(days=7)
EXAMPLES = 3
LOWER_PAY = Decimal("0.9")

Prefs = dict[str, Any]
Change = tuple[WhatIfKey, str, Callable[[Prefs], None]]


def _hybrid(p: Prefs) -> None:
    p["workplace"] = "remote_preferred"


def _any_type(p: Prefs) -> None:
    # Every type, not none: an empty list scores as "set the type you want", never a match.
    p["employment_types"] = list(get_args(EmploymentType))


def _any_tax(p: Prefs) -> None:
    p["tax_terms"] = list(get_args(TaxTerm))


def _any_level(p: Prefs) -> None:
    p["level_floor"] = p["level_ceiling"] = None


def _lower_pay(p: Prefs) -> None:
    for floor in p["rate_floors"]:
        floor["amount"] = str((Decimal(str(floor["amount"])) * LOWER_PAY).quantize(Decimal("0.01")))


def changes(prefs: Prefs) -> list[Change]:
    """(key, words, change) for each change that would loosen something the person set."""
    every_type, every_tax = set(get_args(EmploymentType)), set(get_args(TaxTerm))
    out: list[Change] = []
    if prefs.get("workplace") == "remote_only":
        out.append(
            ("hybrid", "If hybrid and onsite jobs were allowed, remote still first", _hybrid)
        )
    if prefs.get("employment_types") and set(prefs["employment_types"]) != every_type:
        out.append(("any_job_type", "If any job type were fine", _any_type))
    if prefs.get("tax_terms") and set(prefs["tax_terms"]) != every_tax:
        out.append(("any_tax_term", "If any tax term were fine", _any_tax))
    if prefs.get("level_floor") or prefs.get("level_ceiling"):
        out.append(("any_level", "If any level were fine", _any_level))
    if prefs.get("rate_floors"):
        out.append(("lower_pay", "If your lowest pay were 10% lower", _lower_pay))
    return out


async def what_if(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> WhatIfOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        prefs = await default_preferences(conn, kek, who.workspace_id)
        if prefs is None:
            return WhatIfOut(days=WINDOW.days, matches=0, changes=[])
        words = [word for title in prefs.get("titles") or [] for word in title.split()]
        since = datetime.now(UTC) - WINDOW
        rows = await fresh_jobs(conn, who.workspace_id, since, words, CANDIDATES)

    def strong(p: Prefs) -> list[Any]:
        return strong_matches([job_card(row, None, p) for row in rows])

    base = strong(prefs)
    have = {card.id for card in base}
    out = []
    for key, words_, change in changes(prefs):
        other = copy.deepcopy(prefs)
        change(other)
        extra = [card for card in strong(other) if card.id not in have]
        out.append(
            WhatIfChange(
                key=key,
                text=words_,
                more=len(extra),
                examples=[card.title for card in extra[:EXAMPLES]],
            )
        )
    return WhatIfOut(days=WINDOW.days, matches=len(base), changes=out)
