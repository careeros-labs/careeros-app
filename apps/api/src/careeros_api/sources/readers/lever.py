from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.common import (
    Reader,
    as_dict,
    as_text,
    checked,
    load_json,
    money,
    period_from,
    rows_under,
    text_list,
    web_link,
)

_LATEST_MILLIS = 10**13  # year 2286; anything bigger is a broken value


def api_url(slug: str) -> str:
    return f"https://api.lever.co/v0/postings/{quote(slug, safe='')}?mode=json"


def parse(body: bytes, slug: str) -> list[RawJob]:
    return checked([_job(row) for row in rows_under(load_json(body), None)])


def _job(row: dict[str, Any]) -> RawJob:
    categories = as_dict(row.get("categories"))
    workplace = as_text(row.get("workplaceType"))
    return RawJob(
        source_job_id=as_text(row.get("id")) or "",
        title=as_text(row.get("text")) or "",
        url=web_link(row.get("hostedUrl")) or "",
        apply_url=web_link(row.get("applyUrl")),
        text=_text(row),
        locations=text_list(categories.get("allLocations") or categories.get("location")),
        workplace=workplace,
        workplace_quote=workplace,
        employment=as_text(categories.get("commitment")),
        pay=_pay(row.get("salaryRange")),
        posted_at=_from_millis(row.get("createdAt")),
        raw=row,
    )


def _text(row: dict[str, Any]) -> str:
    """Description, then every list (requirements, duties), then the closing part, all kept."""
    parts = [as_text(row.get("descriptionPlain")) or html_to_text(as_text(row.get("description")))]
    for block in row.get("lists") or []:
        block = as_dict(block)
        heading, items = as_text(block.get("text")) or "", as_text(block.get("content")) or ""
        parts.append(html_to_text(f"<h3>{heading}</h3>{items}"))
    parts.append(as_text(row.get("additionalPlain")) or "")
    return "\n\n".join(part.strip() for part in parts if part and part.strip())[:MAX_TEXT]


def _pay(salary: Any) -> Pay | None:
    salary = as_dict(salary)
    low, high = money(salary.get("min")), money(salary.get("max"))
    if low is None and high is None:
        return None
    interval = as_text(salary.get("interval")) or ""
    currency = as_text(salary.get("currency"))
    raw = " ".join(f"{low or ''}-{high or ''} {currency or ''} {interval}".split())
    return Pay(low, high, currency, period_from(interval), raw)


def _from_millis(value: Any) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not 0 < value < _LATEST_MILLIS:
        return None
    return datetime.fromtimestamp(value / 1000, UTC)


READER = Reader("lever", "api.lever.co", api_url, parse)
