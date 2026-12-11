"""CO-INT-09: the card to have in front of you for a vendor screen: your rate per tax term, work
status, start date, location, and whether a vendor has your right to represent (RTR) for this job.

Built from the person's own saved facts through the submit card's own rules (bench/card.py), so a
private number never shows. Nothing is guessed: what is not saved is listed in `missing`.
"""

from typing import Any, Literal

from careeros_api.applications import ApplicationJobOut
from careeros_api.bench.schemas import BenchCardOut
from careeros_api.interviews.schemas import CardRate, VendorScreenCard
from careeros_api.rtr.schemas import RtrOut

TERMS: tuple[Literal["c2c", "w2", "1099"], ...] = (
    "c2c",
    "w2",
    "1099",
)  # the contract terms a vendor asks about; full time is not one


def money(amount: Any, currency: str, period: str) -> str:
    return f"{amount} {currency} per {period}"


def build(
    card: BenchCardOut, prefs: dict[str, Any], rtrs: list[RtrOut], job: ApplicationJobOut
) -> VendorScreenCard:
    floors = {f["tax_term"]: f for f in prefs.get("rate_floors") or []}
    rates = [
        CardRate(
            tax_term=t,
            text=money(floors[t]["amount"], floors[t]["currency"], floors[t]["period"]),
        )
        for t in TERMS
        if t in floors
    ]
    held = next((r for r in rtrs if r.job_id == job.id and r.status == "active"), None)
    missing = [
        what
        for what, empty in (
            ("your rate per tax term (Profile)", not rates),
            ("your work status (Profile, with your OK)", card.work_status is None),
            ("your start date (answer bank)", card.available_from is None),
            ("your city and state (Profile)", card.location is None),
        )
        if empty
    ]
    return VendorScreenCard(
        rates=rates,
        work_status=card.work_status,
        start_date=card.available_from,
        location=card.location,
        rtr="active" if held else "none",
        rtr_vendor=held.vendor if held else None,
        rtr_expires_on=held.expires_on if held else None,
        missing=missing,
    )
