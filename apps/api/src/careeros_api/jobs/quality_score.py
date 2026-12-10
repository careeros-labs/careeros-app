"""Job quality score 0-100 (CO-ING-06, 3rd pass): rules only, from facts the job card already has,
computed on read so no stored fact or content hash changes. Each part is one plain fact with its
points (0 when good); people see the facts (CO-ING-08), the number is kept for ranking only.
It never hides a job: the search chips do that."""

from datetime import datetime

from careeros_api.jobs.schemas import JobCard, JobQualityOut, QualityPartOut

SHORT_WORDS = 80
_POSTERS = {
    "employer": ("Posted by the employer", 0),
    "staffing_agency": ("Posted by a staffing agency", -5),
    "prime_vendor": ("Posted by a prime vendor", -5),
    "implementation_partner": ("Posted by an implementation partner", -5),
    "consulting": ("Posted by a consulting firm", -5),
}


def opened_at(card: JobCard) -> datetime:
    """A repost gets a new date, so the opening's first sighting wins when it is older."""
    opened = card.posted_at or card.first_seen_at
    if card.requisition is not None:
        opened = min(opened, card.requisition.first_seen_at)
    return opened


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def quality_score(card: JobCard, text: str, now: datetime) -> JobQualityOut:
    parts: list[QualityPartOut] = []

    def part(code: str, points: int, reason: str) -> None:
        parts.append(QualityPartOut(code=code, points=points, reason=reason))  # type: ignore[arg-type]

    days = max(0, (now - opened_at(card)).days)
    part(
        "days_open",
        -20 if days > 60 else -10 if days > 30 else 0,
        "Open today" if days == 0 else f"Open {_count(days, 'day', 'days')}",
    )
    if card.requisition is not None:
        n = card.requisition.repost_count
        reason = "Not reposted" if n == 0 else "Reposted once" if n == 1 else f"Reposted {n} times"
        part("reposts", -15 if n >= 3 else -5 if n else 0, reason)
    codes = [f.code for f in card.quality_flags]
    if "ghost_evergreen" in codes:
        part("always_open", -15, "Says it is always hiring")
    if scams := sum(f.level == "high" for f in card.quality_flags):
        part("scam_signs", -40, _count(scams, "scam sign", "scam signs"))
    checks = sum(f.level == "check" and f.code != "ghost_evergreen" for f in card.quality_flags)
    if checks:
        part("check_signs", -5 * checks, _count(checks, "thing to check", "things to check"))
    paid = card.pay is not None and (card.pay.min or card.pay.max)
    part("pay", 0 if paid else -10, "Pay given" if paid else "No pay given")
    placed = bool(card.locations) or card.workplace is not None
    part("place", 0 if placed else -5, "Place given" if placed else "No place given")
    if card.company is not None and card.company.kind in _POSTERS:
        reason, points = _POSTERS[card.company.kind]
        part("poster", points, reason)
    if card.requisition is not None and (copies := card.requisition.copies) >= 3:
        part("copies", -5, f"{copies} copies of this opening are open")
    words = len(text.split())
    short = words < SHORT_WORDS
    part(
        "description",
        -10 if short else 0,
        f"Short description ({_count(words, 'word', 'words')})" if short else "Full description",
    )
    return JobQualityOut(score=max(0, 100 + sum(p.points for p in parts)), parts=parts)
