"""Channel shares: how the person splits their effort, and a suggestion from measured answers.

Ported from careeros insights/allocation.py. A channel is worked out from the job, never stored on
the application. The suggestion only moves share between channels with enough applications, in
proportion to their smoothed answer rate; nothing changes until the person approves it.
"""

import json
from functools import cache
from pathlib import Path
from typing import Any, Literal, get_args

Channel = Literal["direct_employer", "staffing_vendor", "vendor_mail", "referral", "other"]
CHANNELS: tuple[Channel, ...] = get_args(Channel)
LABELS: dict[str, str] = {
    "direct_employer": "Direct employer",
    "staffing_vendor": "Staffing vendor",
    "vendor_mail": "Vendor email",
    "referral": "Referral",
    "other": "Other",
}
_STAFFING = ("staffing_agency", "prime_vendor", "implementation_partner", "consulting")
RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "channel_shares.json"


@cache
def rules() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RULES_FILE.read_text())
    return data


def channel_of(*, vendor_mail: bool, poster_kind: str | None) -> Channel:
    """A vendor's email first, then who posted the job. Referral comes with the referral link."""
    if vendor_mail:
        return "vendor_mail"
    if poster_kind in _STAFFING:
        return "staffing_vendor"
    return "direct_employer" if poster_kind == "employer" else "other"


def _round(shares: dict[str, float], total: int) -> dict[str, int]:
    """Whole percents that add up to total (largest remainder)."""
    floor = {k: int(v) for k, v in shares.items()}
    left = total - sum(floor.values())
    for k in sorted(shares, key=lambda k: shares[k] - floor[k], reverse=True)[:left]:
        floor[k] += 1
    return floor


def suggest(
    now: dict[str, int], counts: dict[str, tuple[int, int]]
) -> tuple[dict[str, int] | None, list[str]]:
    """(new split, why lines), or (None, [reason]) when fewer than two channels have enough
    applications. counts: channel -> (applications, answered)."""
    cfg = rules()
    judged = {k: v for k, v in counts.items() if v[0] >= cfg["min_sample"]}
    if len(judged) < 2:
        return None, [
            f"Too few applications to compare channels (each needs {cfg['min_sample']}"
            f" in the last {cfg['window_days']} days)."
        ]
    pool = sum(now[k] for k in judged)
    rate = {k: (a + 1) / (n + 2) for k, (n, a) in judged.items()}  # 0 of 5 is not "never"
    # Unlike the old app, the floor holds after scaling: floored channels get exactly the floor
    # and the rest is shared again among the others. When the pool is too small for every judged
    # channel to keep the floor, there is no floor: the pool is shared by rate alone.
    fixed: dict[str, float] = {}
    floor = cfg["floor"] if pool >= cfg["floor"] * len(judged) else 0
    while True:
        free = {k: r for k, r in rate.items() if k not in fixed}
        left = pool - sum(fixed.values())
        share = {k: left * r / sum(free.values()) for k, r in free.items()}
        low = [k for k, v in share.items() if v < floor]
        if not low or len(low) == len(free):
            break
        fixed.update((k, float(floor)) for k in low)
    new = dict(now) | _round(fixed | share, pool)
    why = [
        f"{LABELS[k]}: {a} answer{'' if a == 1 else 's'} from {n} applications"
        for k, (n, a) in judged.items()
    ]
    return (new if new != now else None), why
