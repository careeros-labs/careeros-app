"""An alert job's own board page: the JobPosting block (schema.org JSON-LD) that boards put on
job pages for search engines, else the page's visible text. The page is untrusted data: it is
read in linear time, its scripts are never run, and nothing in it is obeyed."""

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from careeros_api.jobs.schemas import SHORT_FIELD, CapturedPostingIn
from careeros_api.jobs.text import MAX_TEXT, drop_style_script, html_to_text, safe_text

_LD_OPEN = re.compile(r"<script\b[^<>]*application/ld\+json[^<>]*>", re.IGNORECASE)
_LD_CLOSE = re.compile(r"</script\s*>", re.IGNORECASE)
_MAX_BLOCKS = 20  # a job page has one or two
_MAX_ITEMS = 50
_MAX_DESCRIPTION = 200_000


def posting_on(page: str) -> CapturedPostingIn | None:
    """The fields of the page's first JobPosting block, or None."""
    pos = 0
    for _ in range(_MAX_BLOCKS):
        start = _LD_OPEN.search(page, pos)
        end = _LD_CLOSE.search(page, start.end()) if start else None
        if not start or not end:
            return None  # with no closing tag left, no later block can be whole either
        posting = _job_posting(page[start.end() : end.start()])
        if posting is not None:
            return posting
        pos = end.end()
    return None


def visible_text(page: str) -> str:
    return safe_text(html_to_text(drop_style_script(page))[:MAX_TEXT])


def _job_posting(block: str) -> CapturedPostingIn | None:
    try:
        data = json.loads(block[:MAX_TEXT])
    except ValueError, RecursionError:
        return None
    items = data if isinstance(data, list) else [data]
    items += [g for item in items if isinstance(item, dict) for g in _list(item.get("@graph"))]
    for item in items[:_MAX_ITEMS]:
        kind = item.get("@type") if isinstance(item, dict) else None
        if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
            return _fields(item)
    return None


def _fields(item: dict[str, Any]) -> CapturedPostingIn:
    employment = [_text(e) for e in _list(item.get("employmentType"))]
    return CapturedPostingIn(
        title=_text(item.get("title") or item.get("name")),
        company=_text(_name(item.get("hiringOrganization"))),
        location=_place(item),
        employment_type=", ".join(e for e in employment if e)[:SHORT_FIELD] or None,
        pay_text=_pay_text(item.get("baseSalary")),
        date_posted=_text(item.get("datePosted")),
        description=_text(item.get("description"), _MAX_DESCRIPTION),
    )


def _place(item: dict[str, Any]) -> str | None:
    places = _list(item.get("jobLocation"))
    address = places[0].get("address") if places and isinstance(places[0], dict) else None
    parts = []
    if isinstance(address, dict):
        keys = ("addressLocality", "addressRegion", "addressCountry")
        parts = [_text(_name(address.get(key))) for key in keys]
    if "TELECOMMUTE" in [_text(t) for t in _list(item.get("jobLocationType"))]:
        parts.insert(0, "Remote")
    return ", ".join(p for p in parts if p)[:SHORT_FIELD] or None


def _pay_text(salary: Any) -> str | None:
    """ "Pay: USD 60 - 70 per hour", in the words the pay-from-text rules read."""
    if not isinstance(salary, dict):
        return None
    value = salary.get("value")
    amount = value if isinstance(value, dict) else {"value": value}
    low = _number(amount.get("minValue", amount.get("value")))
    if low is None:
        return None
    high = _number(amount.get("maxValue"))
    currency = (_text(salary.get("currency")) or "")[:3]
    unit = (_text(amount.get("unitText") or salary.get("unitText")) or "").lower()[:10]
    text = f"Pay: {currency} {low}" + (f" - {high}" if high else "")
    return text + (f" per {unit}" if unit else "")


def _number(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = Decimal(str(value)[:20])
    except InvalidOperation:
        return None
    return f"{number.normalize():f}" if number.is_finite() and number > 0 else None


def _name(value: Any) -> Any:
    return value.get("name") if isinstance(value, dict) else value


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [] if value is None else [value]


def _text(value: Any, limit: int = SHORT_FIELD) -> str | None:
    return value[:limit] if isinstance(value, str) and value.strip() else None
