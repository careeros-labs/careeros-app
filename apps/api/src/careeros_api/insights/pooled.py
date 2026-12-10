"""Pooled numbers (CO-PRIV-05, CO-MET-05): every number built from other people's data goes through
here, so no single person can be seen in it. The rules are the book's P2-P8 (careeros-architecture
research/notes/parts/metrics.md Q2): at least 10 distinct people, at most 5 rows each, small groups
borrow from their parent group, medians come with a range, shown people counts get Laplace noise
that stays fixed for the week, and some cells are never pooled. Only numbers come out, never a
person key. The caller leaves out people who turned sharing off (P9)."""

import hmac
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

MIN_PEOPLE = 10  # P2: distinct people, not rows
PER_PERSON = 5  # P3: each person's newest rows only
SHRINK_BELOW, PRIOR = 20, 20  # P4: rate = (x + PRIOR * parent) / (n + PRIOR) when n < 20
EPSILON, ROUND_TO = 1.0, 5  # P6: Laplace noise, scale 1 / epsilon, rounded to 5
NOISE_BOUND = 37  # 53 random bits: the noise is at most ln(2 ** 53) = 36.7 from zero
Z = 1.96  # 95%
# P8: never pooled, whatever the count.
NEVER_POOL = frozenset({"mail_body", "vendor_rate"})
# Fail closed: a cell may group only by these. Work status (CO-PRIV-06) and person traits such as
# age or gender are never on it.
DIMENSIONS = frozenset(
    {"metric", "company", "ats", "source", "board", "title", "skill", "city", "state", "country"}
    | {"workplace", "employment", "tax_term"}
)


class NeverPoolError(ValueError):
    """The cell is on the never-pool list (P8)."""


@dataclass(frozen=True)
class Row:
    person: str  # opaque key, only used to count people and cap their rows
    at: datetime
    value: float


@dataclass(frozen=True)
class Pooled:
    value: float
    low: float | None
    high: float | None
    people: int  # noised and rounded (P6), never the true count
    estimated: bool  # borrowed from the parent group (P4)


def release_of(now: datetime) -> str:
    """P7: pooled numbers change once a week, so one new row cannot be seen arriving."""
    year, week, _ = now.isocalendar()
    return f"{year}-W{week:02d}"


def noise(secret: bytes, cell: str, release: str, people: int) -> float:
    """Laplace noise drawn from a keyed hash: the same cell, week and count always get the same
    noise, so asking many times cannot average it away."""
    key = hmac.new(secret, b"pooled-noise", "sha256").digest()
    digest = hmac.new(key, f"{cell}\n{release}\n{people}".encode(), "sha256").digest()
    u = ((int.from_bytes(digest[:8]) >> 11) + 0.5) / 2**53 - 0.5  # in (-0.5, 0.5)
    return -math.copysign(1 / EPSILON, u) * math.log(1 - 2 * abs(u))


def capped(rows: list[Row]) -> list[Row]:
    """P3: each person adds only their newest PER_PERSON rows."""
    by_person: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        by_person[row.person].append(row)
    return [r for rs in by_person.values() for r in sorted(rs, key=lambda r: r.at)[-PER_PERSON:]]


def _check(cell: str) -> None:
    keys = [p.split("=", 1)[0] for p in cell.split(";")]
    parts = dict(p.split("=", 1) for p in cell.split(";") if "=" in p)
    if (
        len(parts) != len(keys)  # a part without "=" or a key given twice
        or not parts.keys() <= DIMENSIONS
        or "metric" not in parts
        or parts["metric"] in NEVER_POOL
    ):
        raise NeverPoolError(cell)


def pooled_count(cell: str, rows: list[Row], *, secret: bytes, release: str) -> int | None:
    """How many people, noised and rounded to 5; None below MIN_PEOPLE."""
    _check(cell)
    people = len({r.person for r in rows})
    if people < MIN_PEOPLE:
        return None
    shown = math.floor((people + noise(secret, cell, release, people)) / ROUND_TO + 0.5)
    return max(MIN_PEOPLE, shown * ROUND_TO)


def _wilson(x: float, n: float) -> tuple[float, float]:
    p, z2 = x / n, Z * Z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = Z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def pooled_rate(
    cell: str, rows: list[Row], *, parent: float, secret: bytes, release: str
) -> Pooled | None:
    """A share of rows with value 1 (for example "got a reply"). Under SHRINK_BELOW rows it borrows
    PRIOR rows' worth from the parent group's rate, and says it is estimated."""
    people = pooled_count(cell, rows, secret=secret, release=release)
    if people is None:
        return None
    kept = capped(rows)
    x, n = sum(r.value for r in kept), len(kept)
    estimated = n < SHRINK_BELOW
    if estimated:
        x, n = x + PRIOR * parent, n + PRIOR
    low, high = _wilson(x, n)
    return Pooled(value=x / n, low=low, high=high, people=people, estimated=estimated)


def _order_range(n: int) -> int | None:
    """P5: the 95% range of a median is the k-th to (n-k+1)-th sorted value, k the largest with
    P(Binomial(n, 1/2) <= k-1) <= 2.5%; None when n is too small for one."""
    below, k = 0, None
    for j in range(n):
        below += math.comb(n, j)
        if below / 2**n > 0.025:
            break
        k = j + 1
    return k


def pooled_median(cell: str, rows: list[Row], *, secret: bytes, release: str) -> Pooled | None:
    people = pooled_count(cell, rows, secret=secret, release=release)
    if people is None:
        return None
    values = sorted(r.value for r in capped(rows))
    k = _order_range(len(values))
    return Pooled(
        value=statistics.median(values),
        low=values[k - 1] if k else None,
        high=values[-k] if k else None,
        people=people,
        estimated=False,
    )
