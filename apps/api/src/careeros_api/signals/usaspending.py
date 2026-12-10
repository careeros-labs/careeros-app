"""New US federal contract awards for IT services, from usaspending.gov: free, public data, no
key. Each award is a signal that a company may hire soon, never a job. Everything in an answer is
untrusted data: a row that does not fit is skipped, and its text is only ever shown."""

import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from careeros_api.signals.awards import AWARD_HOST, Award
from careeros_api.sources.readers.common import Fetch

API_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
AWARD_PAGE = f"https://{AWARD_HOST}/award/"
# Custom computer programming, computer systems design, and other computer related services.
NAICS = ["541511", "541512", "541519"]
CONTRACTS = ["A", "B", "C", "D"]
WINDOW_DAYS = 7  # a day's read looks back a week, so a late-published award is still caught
PAGE_SIZE = 100  # the most the API gives in one page
MAX_PAGES = 10  # about 150 new awards a week; this is far above that
FIELDS = [
    "Recipient Name",
    "Award Amount",
    "Awarding Agency",
    "Description",
    "Base Obligation Date",
    "generated_internal_id",
]
_KEY = re.compile(r"[A-Za-z0-9_.\-]{1,200}")
_MAX_AMOUNT = Decimal("1e13")  # the table keeps 13 digits before the point


async def read(fetch: Fetch, today: date) -> list[Award]:
    found: list[Award] = []
    for number in range(1, MAX_PAGES + 1):
        awards, more = parse(await fetch("POST", API_URL, request_body(today, number)))
        found += awards
        if not more:
            break
    return found


def request_body(today: date, page: int) -> dict[str, Any]:
    return {
        "subawards": False,
        "filters": {
            "award_type_codes": CONTRACTS,
            "naics_codes": {"require": NAICS},
            "time_period": [
                {
                    "start_date": (today - timedelta(days=WINDOW_DAYS)).isoformat(),
                    "end_date": today.isoformat(),
                    "date_type": "new_awards_only",
                }
            ],
        },
        "fields": FIELDS,
        "sort": "Base Obligation Date",
        "order": "desc",
        "limit": PAGE_SIZE,
        "page": page,
    }


def parse(body: bytes) -> tuple[list[Award], bool]:
    """The awards on one page, and whether another page follows."""
    try:
        data = json.loads(body)
    except ValueError:
        return [], False
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        return [], False
    awards = [a for row in data["results"] if isinstance(row, dict) and (a := _award(row))]
    meta = data.get("page_metadata")
    return awards, isinstance(meta, dict) and meta.get("hasNext") is True


def _award(row: dict[str, Any]) -> Award | None:
    key = row.get("generated_internal_id")
    company = _text(row.get("Recipient Name"))
    try:
        awarded_on = date.fromisoformat(str(row.get("Base Obligation Date")))
    except ValueError:
        return None
    if not isinstance(key, str) or not _KEY.fullmatch(key) or not company:
        return None
    agency = _text(row.get("Awarding Agency")) or "A US federal agency"
    what = _text(row.get("Description")) or "a new IT services contract"
    return Award(
        key=key,
        company=company[:200],
        summary=f"{agency}: {what}"[:500],
        source_url=AWARD_PAGE + key,
        amount_usd=_amount(row.get("Award Amount")),
        awarded_on=awarded_on,
    )


def _text(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _amount(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    # Zero or less is a correction (a de-obligation), not the value of a new award.
    return amount if amount.is_finite() and 0 < amount < _MAX_AMOUNT else None
