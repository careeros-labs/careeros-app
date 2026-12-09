"""Pay written in the posting text ("Rate: $70/hr C2C", "$115k-$140k"), for boards without a pay
field. Only plain statements count; anything unclear stays unknown, never a guess."""

import re
from decimal import Decimal

from careeros_api.jobs.schemas import Pay

_CURRENCY = r"(?:\$|€|£|(?:USD|EUR|GBP)\s?)"
# At most 7 digits, or groups of three: a hostile run of digits is read in linear time.
_NUMBER = r"(?:\d{1,3}(?:,\d{3}){1,3}|\d{1,7})(?:\.\d{1,2})?"
_END = r"(?!\w|[.,]\d)"
_PAY = re.compile(
    rf"(?P<cur>{_CURRENCY})?(?P<low>{_NUMBER})(?P<low_k>\s?k)?{_END}"
    rf"(?:\s*(?:-|\u2013|\u2014|to)\s*(?P<cur2>{_CURRENCY})?(?P<high>{_NUMBER})(?P<high_k>\s?k)?{_END})?"
    r"(?:\s*(?P<code>USD|EUR|GBP))?"
    r"(?:\s*(?:/\s*|per\s+|an?\s+|)(?P<period>hours?|hourly|hr|h|days?|daily|weeks?|weekly|wk"
    r"|months?|monthly|mo|years?|yearly|yr|annum|annually|annual)\b)?",
    re.IGNORECASE,
)
_PERIODS = {
    "hour": ("hours", "hour", "hourly", "hr", "h"),
    "day": ("days", "day", "daily"),
    "week": ("weeks", "week", "weekly", "wk"),
    "month": ("months", "month", "monthly", "mo"),
    "year": ("years", "year", "yearly", "yr", "annum", "annually", "annual"),
}
_PERIOD_OF = {word: period for period, words in _PERIODS.items() for word in words}
_CODES = {"$": "USD", "€": "EUR", "£": "GBP", "USD": "USD", "EUR": "EUR", "GBP": "GBP"}
# Without a currency sign, a number is pay only right after a pay word: "Rate: 70/hr".
_PAY_WORD_BEFORE = re.compile(r"\b(?:rate|pay|salary|compensation|wage)s?\W{0,3}$", re.I)
_HOURLY_BEFORE = re.compile(r"\bhourly\b|\bper hour\b", re.IGNORECASE)
# The amount is read inside its clause: "$105,000 - $125,000 per year, plus bonus" is the salary
# and "plus bonus" is another clause. Colons stay inside ("Rate: $70/hr").
_SENTENCE_END = re.compile(r"[.!?](?:\s|$)|\n")
_CLAUSE_END = re.compile(r"[,;()+|\[\]]|\s[-\u2013\u2014]\s|\splus\s", re.IGNORECASE)
_PAY_WORDS = re.compile(
    r"\b(?:pay|paid|salary|salaries|compensation|wages?|base|hourly|rate)\b", re.IGNORECASE
)
# Money in the same clause that is not the person's pay. A bill rate is what the client pays
# the vendor; shown as pay it would make a C2C job look better paid than it is.
_NOT_PAY = re.compile(
    r"\b(?:bill(?:ing)?\s+rate|client\s+rate|vendor\s+rate|markup|allowance|budget|relocation"
    r"|per\s+diem|insurance|401\s?\(?k\)?|match|commissions?|spend|revenue|certifications?"
    r"|training|tuition|reimburs\w*|stipend|bonus|equity|equipment|laptop|internet|gym|wellness"
    r"|benefits?|worth|fees?|referral|refer|funding|raised|deposit|gift|signing|ote|million"
    r"|billion|travel)\b",
    re.IGNORECASE,
)
# A clause that is only the amount and how it is paid ("$80/hr C2C.", "Full-time, $135k").
_PLAIN_WORDS = re.compile(
    r"(?:full|part|time|remote|hybrid|onsite|on|site|contract|c2c|corp|to|w|2|w2|1099|or|and"
    r"|only|doe|usd|eur|gbp|outside|inside|ir35|\d[\d,.]*k?)",
    re.IGNORECASE,
)
_HOURLY_BUDGET = re.compile(r"\bbudget\W{0,3}$", re.IGNORECASE)
_YEARLY_FROM = Decimal(20000)  # a figure this big with no period is a yearly salary


def pay_in_text(text: str) -> Pay | None:
    for m in _PAY.finditer(text):
        pay = _read(text, m)
        if pay is not None:
            return pay
    return None


def _read(text: str, m: re.Match[str]) -> Pay | None:
    before = text[max(0, m.start() - 40) : m.start()]
    sign = m["cur"] or m["cur2"] or m["code"]
    if not sign and not (m["period"] and _PAY_WORD_BEFORE.search(before)):
        return None
    clause = _clause(text, m)
    # "Budget: $80-90/hr" in a vendor post is the hourly rate on offer; a "learning budget" is not.
    rate_budget = m["period"] and _HOURLY_BUDGET.search(before)
    if rate_budget:
        clause = clause.replace(rate_budget.group(0), " ")
    if _NOT_PAY.search(clause):
        return None
    rest = clause.replace(m.group(0), " ")
    if not _PAY_WORDS.search(clause) and not all(
        _PLAIN_WORDS.fullmatch(w) for w in re.findall(r"[\w.,]+", rest)
    ):
        return None  # a bare amount among other words: "Refer a friend and get $1,000"
    low = _amount(m["low"], bool(m["low_k"]))
    high = _amount(m["high"], bool(m["high_k"])) if m["high"] else None
    if high is not None and m["high_k"] and not m["low_k"] and low < 1000:
        low *= 1000  # "$115-140k"
    period = _PERIOD_OF.get((m["period"] or "").lower())
    if period is None:
        if _HOURLY_BEFORE.search(before):
            period = "hour"  # "Hourly rate: $62"
        elif max(low, high or low) >= _YEARLY_FROM:
            period = "year"
        else:
            period = "unknown"  # "$140" could be hourly or daily
    currency = _CODES[sign.strip().upper()] if sign else "unknown"
    return Pay(low, high, currency, period, m.group(0).strip())


def _clause(text: str, m: re.Match[str]) -> str:
    """The clause around the match, inside its sentence, at most 120 characters each side."""
    left = _SENTENCE_END.split(text[max(0, m.start() - 120) : m.start()])[-1]
    right = _SENTENCE_END.split(text[m.end() : m.end() + 120])[0]
    return _CLAUSE_END.split(left)[-1] + m.group(0) + _CLAUSE_END.split(right)[0]


def _amount(number: str, thousands: bool) -> Decimal:
    value = Decimal(number.replace(",", ""))
    return value * 1000 if thousands else value
