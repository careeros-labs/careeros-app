"""Job quality score 0-100 (CO-ING-06, 3rd pass): rules only, from facts the job card already has,
computed on read so no stored fact or content hash changes. Each part is one plain fact with its
points (0 when good); people see the facts (CO-ING-08), the number is kept for ranking only.
It never hides a job: the search chips do that."""

from datetime import datetime

from careeros_api.jobs.schemas import JobCard, JobQualityOut, QualityPartOut

# The weights, read by these rules and by the search's SQL copy of them (jobs/repo.py).
OLD_DAYS, OLD = 30, -10
VERY_OLD_DAYS, VERY_OLD = 60, -20
REPOSTED, REPOSTED_OFTEN_TIMES, REPOSTED_OFTEN = -5, 3, -15
ALWAYS_OPEN = -15
SCAM_SIGNS = -40  # any number of high flags
CHECK_SIGN = -5  # each
NO_PAY = -10
NO_PLACE = -5
MIDDLE_POSTER = -5
MANY_COPIES, COPIES = 3, -5
SHORT_WORDS, SHORT = 80, -10
_POSTERS = {
    "employer": ("Posted by the employer", 0),
    "staffing_agency": ("Posted by a staffing agency", MIDDLE_POSTER),
    "prime_vendor": ("Posted by a prime vendor", MIDDLE_POSTER),
    "implementation_partner": ("Posted by an implementation partner", MIDDLE_POSTER),
    "consulting": ("Posted by a consulting firm", MIDDLE_POSTER),
}
MIDDLE_KINDS = [kind for kind, (_, points) in _POSTERS.items() if points]


def opened_at(card: JobCard) -> datetime:
    """A repost gets a new date, so the opening's first sighting wins when it is older."""
    opened = card.posted_at or card.first_seen_at
    if card.requisition is not None:
        opened = min(opened, card.requisition.first_seen_at)
    return opened


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def quality_score(card: JobCard, words: int, now: datetime) -> JobQualityOut:
    """words: the description's word count (jobs.description_words)."""
    parts: list[QualityPartOut] = []

    def part(code: str, points: int, reason: str) -> None:
        parts.append(QualityPartOut(code=code, points=points, reason=reason))  # type: ignore[arg-type]

    days = max(0, (now - opened_at(card)).days)
    part(
        "days_open",
        VERY_OLD if days > VERY_OLD_DAYS else OLD if days > OLD_DAYS else 0,
        "Open today" if days == 0 else f"Open {_count(days, 'day', 'days')}",
    )
    if card.requisition is not None:
        n = card.requisition.repost_count
        reason = "Not reposted" if n == 0 else "Reposted once" if n == 1 else f"Reposted {n} times"
        points = REPOSTED_OFTEN if n >= REPOSTED_OFTEN_TIMES else REPOSTED if n else 0
        part("reposts", points, reason)
    codes = [f.code for f in card.quality_flags]
    if "ghost_evergreen" in codes:
        part("always_open", ALWAYS_OPEN, "Says it is always hiring")
    if scams := sum(f.level == "high" for f in card.quality_flags):
        part("scam_signs", SCAM_SIGNS, _count(scams, "scam sign", "scam signs"))
    checks = sum(f.level == "check" and f.code != "ghost_evergreen" for f in card.quality_flags)
    if checks:
        part(
            "check_signs", CHECK_SIGN * checks, _count(checks, "thing to check", "things to check")
        )
    paid = card.pay is not None and (card.pay.min or card.pay.max)
    part("pay", 0 if paid else NO_PAY, "Pay given" if paid else "No pay given")
    placed = bool(card.locations) or card.workplace is not None
    part("place", 0 if placed else NO_PLACE, "Place given" if placed else "No place given")
    if card.company is not None and card.company.kind in _POSTERS:
        reason, points = _POSTERS[card.company.kind]
        part("poster", points, reason)
    if card.requisition is not None and (copies := card.requisition.copies) >= MANY_COPIES:
        part("copies", COPIES, f"{copies} copies of this opening are open")
    short = words < SHORT_WORDS
    part(
        "description",
        SHORT if short else 0,
        f"Short description ({_count(words, 'word', 'words')})" if short else "Full description",
    )
    return JobQualityOut(score=max(0, 100 + sum(p.points for p in parts)), parts=parts)
