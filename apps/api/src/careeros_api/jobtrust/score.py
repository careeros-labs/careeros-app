"""The trust score of a job and its sender (0-100) from facts CareerOS already has. Rules only.

One table below says what each input is worth. An input we do not have is shown as "not known"
and adds nothing: unknown is never treated as bad."""

from dataclasses import dataclass
from datetime import datetime

from careeros_api.jobtrust.schemas import TrustScoreCode, TrustScoreInputOut, TrustScoreOut

START = 50
# Points per input (one place; the owner has not set the weights yet).
POSTING_HIGH, POSTING_HIGH_MAX = -25, -50
POSTING_CHECK, POSTING_CHECK_MAX = -5, -15
SENDER_STRONG, SENDER_STRONG_MAX = -20, -40
SENDER_WEAK, SENDER_WEAK_MAX = -8, -16
KNOWN_VENDOR = 15
# Only the Reply-To check is weak: staffing vendors often reply from another address. A code
# this version does not know counts as weak too.
STRONG_SENDER_FLAGS = frozenset(
    {
        "sender_unreadable",
        "name_shows_other_address",
        "free_mail_claims_company",
        "name_domain_mismatch",
        "brand_in_domain",
        "lookalike_domain",
    }
)
NOT_KNOWN = "not known"
NO_SIGN = "no warning sign found (this is not proof)"
NOTE = (
    "Rough estimate: our weights are not set yet. It starts at 50; a warning sign removes points,"
    " only your own history with the vendor adds points, and an input marked not known adds"
    " nothing. Finding no warning sign is not proof. A hint to check, never a verdict."
)


@dataclass(frozen=True)
class Mail:
    arrived_at: datetime
    flags: tuple[str, ...]  # sender-check codes found on this mail


@dataclass(frozen=True)
class Facts:
    posting_levels: list[str] | None  # the posting's warning signs ("high"/"check"); None: unread
    mails: list[Mail]  # the job mail(s) that made this job; empty for a public job
    vendor: tuple[int, int, str] | None  # your RTRs, answers, and the domain that proves it
    h1b_filings: int | None  # the employer's H-1B filings in the newest loaded year
    h1b_source: str | None


def _n(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _unknown(code: TrustScoreCode, label: str, why: str) -> TrustScoreInputOut:
    return TrustScoreInputOut(
        code=code, label=label, known=False, value=NOT_KNOWN, source=why, points=0
    )


def _counts(strong: int, strong_word: str, weak: int, weak_word: str) -> str:
    parts = [_n(n, w) for n, w in ((strong, strong_word), (weak, weak_word)) if n]
    return ", ".join(parts) or NO_SIGN


def _posting(levels: list[str] | None) -> TrustScoreInputOut:
    label = "Warning signs in the posting"
    if levels is None:
        return _unknown("posting_signs", label, "The posting has not been read yet.")
    high, check = levels.count("high"), levels.count("check")
    points = max(POSTING_HIGH_MAX, POSTING_HIGH * high) + max(
        POSTING_CHECK_MAX, POSTING_CHECK * check
    )
    return TrustScoreInputOut(
        code="posting_signs",
        label=label,
        known=True,
        value=_counts(high, "strong sign", check, "sign to check"),
        source="Our rules on the words of the posting.",
        points=points,
    )


def _sender(mails: list[Mail]) -> TrustScoreInputOut:
    label = "Checks on the sender's address"
    if not mails:
        return _unknown(
            "sender_checks",
            label,
            "This job has no mail behind it, so there is no sender to check.",
        )
    flags = {f for m in mails for f in m.flags}
    strong, weak = len(flags & STRONG_SENDER_FLAGS), len(flags - STRONG_SENDER_FLAGS)
    newest = max(m.arrived_at for m in mails)
    when = f"{newest.day} {newest:%b}"
    points = max(SENDER_STRONG_MAX, SENDER_STRONG * strong) + max(
        SENDER_WEAK_MAX, SENDER_WEAK * weak
    )
    mail = (
        "your job mail of " + when
        if len(mails) == 1
        else f"your {len(mails)} job mails, newest {when}"
    )
    return TrustScoreInputOut(
        code="sender_checks",
        label=label,
        known=True,
        value=_counts(strong, "strong sign", weak, "weaker sign"),
        source=f"Our checks on {mail}.",
        points=points,
    )


def _history(vendor: tuple[int, int, str] | None) -> TrustScoreInputOut:
    label = "Your history with the vendor"
    if not vendor or not any(vendor[:2]):
        return _unknown(
            "your_history",
            label,
            "No earlier mail from this vendor's domain in your RTRs and submissions.",
        )
    rtrs, answers, domain = vendor
    return TrustScoreInputOut(
        code="your_history",
        label=label,
        known=True,
        value=(
            f"Matched by mail from {domain} (seen in your earlier submissions): "
            f"{_n(rtrs, 'RTR')} given, {_n(answers, 'answered submission')}"
        ),
        source="Your own RTRs and submissions; the sender's domain must equal one you got mail from"
        " before.",
        points=KNOWN_VENDOR,
    )


def _h1b(filings: int | None, source: str | None) -> TrustScoreInputOut:
    label = "Employer's H-1B filings"
    if not filings or not source:
        # Zero can also mean the employer's name did not match, so it is not a bad sign.
        return _unknown(
            "h1b_filings", label, "No filings found by the employer's name in the loaded years."
        )
    return TrustScoreInputOut(
        code="h1b_filings",
        label=label,
        known=True,
        value=_n(filings, "filing") + " in the newest year",
        source=source,
        points=0,  # about the employer, not about this posting or sender
    )


def score(facts: Facts) -> TrustScoreOut:
    inputs = [
        _posting(facts.posting_levels),
        _sender(facts.mails),
        _unknown(
            "sender_login_checks",
            "SPF, DKIM and DMARC of the sender",
            "Gmail's Authentication-Results header; CareerOS does not keep it yet.",
        ),
        _history(facts.vendor),
        _h1b(facts.h1b_filings, facts.h1b_source),
        _unknown(
            "domain_age",
            "Age of the sender's domain",
            "Needs a public RDAP lookup, which this page does not make.",
        ),
        _unknown("e_verify", "E-Verify listing", "No E-Verify list has been imported yet."),
    ]
    total = None
    if any(i.known for i in inputs):
        total = max(0, min(100, START + sum(i.points for i in inputs)))
    return TrustScoreOut(rough_estimate=total, weights_set=False, note=NOTE, inputs=inputs)
