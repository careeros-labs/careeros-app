"""A vendor's trust level from facts CareerOS already has: the person's RTRs and answered
submissions, sender warnings on mail from the vendor's domain, scam-shield signs on the vendor's
jobs, and the domain's age from public RDAP. Rules only; a warning, never a block."""

from dataclasses import dataclass
from datetime import UTC, date, datetime

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.trust import rdap, repo
from careeros_api.trust.schemas import TrustLevel, TrustReason, TrustSign, VendorTrust

YOUNG_DAYS = 365  # a domain under a year old is a warning
_ORDER = {"warning": 0, "good": 1, "fact": 2}


@dataclass(frozen=True)
class Facts:
    rtrs: int
    submissions: int
    replies: int  # of those submissions, how many got an answer
    scam_posts: int  # the vendor's jobs (by RTR or by mail) with a scam-shield sign
    flagged_mails: int  # mails from the vendor's domain with a sender warning
    domain: str | None
    said_yes: date | None = None  # the day the person answered Yes on the screener card


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _age(days: int) -> str:
    if days < 14:
        return _count(days, "day")
    if days < 60:
        return _count(days // 7, "week")
    if days < 730:
        return _count(days // 30, "month")
    return _count(days // 365, "year")


def _domain_reason(registered: date | None, today: date) -> TrustReason:
    if registered is None:
        return TrustReason(code="domain_age_unknown", sign="fact", text="domain age unknown")
    days = max(0, (today - registered).days)
    if days < YOUNG_DAYS:
        return TrustReason(code="young_domain", sign="warning", text=f"domain {_age(days)} old")
    return TrustReason(code="old_domain", sign="good", text=f"domain {_age(days)} old")


def judge(facts: Facts, registered: date | None, today: date) -> VendorTrust:
    reasons = [_domain_reason(registered, today)]
    if facts.scam_posts:
        text = _count(facts.scam_posts, "scam-shield warning")
        reasons.append(TrustReason(code="scam_signs", sign="warning", text=text))
    if facts.flagged_mails:
        text = f"{_count(facts.flagged_mails, 'mail')} with a sender warning"
        reasons.append(TrustReason(code="sender_warnings", sign="warning", text=text))
    if facts.rtrs:
        text = f"you gave them {_count(facts.rtrs, 'RTR')}"
        reasons.append(TrustReason(code="rtrs", sign="good", text=text))
    if facts.submissions:
        text = f"answered {facts.replies} of {_count(facts.submissions, 'submission')}"
        sign: TrustSign = "good" if facts.replies else "fact"
        reasons.append(TrustReason(code="answers", sign=sign, text=text))
    if facts.said_yes:
        text = f"you said yes on {facts.said_yes.day} {facts.said_yes:%b %Y}"
        reasons.append(TrustReason(code="screener_yes", sign="good", text=text))
    reasons.sort(key=lambda r: _ORDER[r.sign])
    # A warning wins over your own history: a scam sign matters even from a vendor you know.
    level: TrustLevel = "known" if facts.rtrs or facts.replies or facts.said_yes else "unknown"
    if reasons[0].sign == "warning":
        level = "risky"
    return VendorTrust(
        level=level,
        summary=f"Trust: {level} — " + "; ".join(r.text for r in reasons),
        reasons=reasons,
        domain=facts.domain,
        registered_on=registered,
    )


async def vendor_trust(pool: AsyncConnectionPool, who: Principal, vendor_key: str) -> VendorTrust:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = Facts(**await repo.facts(conn, who.workspace_id, vendor_key))
    # No transaction is open while we wait on the registry.
    registered = await rdap.registered_on(found.domain) if found.domain else None
    return judge(found, registered, datetime.now(UTC).date())
