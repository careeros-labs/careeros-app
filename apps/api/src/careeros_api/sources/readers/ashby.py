# Adapted from Job Hunter sources.py by Achyuth Pothuganti: includeCompensation=true and isListed.
from typing import Any
from urllib.parse import quote

from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.common import (
    Reader,
    as_dict,
    as_text,
    checked,
    iso_time,
    load_json,
    money,
    period_from,
    rows_under,
    text_list,
    web_link,
)


def api_url(slug: str) -> str:
    board = quote(slug, safe="")
    return f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true"


def parse(body: bytes, slug: str) -> list[RawJob]:
    rows = rows_under(load_json(body), "jobs")
    return checked([_job(row) for row in rows if row.get("isListed") is not False])


def _job(row: dict[str, Any]) -> RawJob:
    places = [row.get("location")] + [
        as_dict(place).get("location") for place in row.get("secondaryLocations") or []
    ]
    stated = as_text(row.get("workplaceType"))
    text = as_text(row.get("descriptionPlain")) or html_to_text(as_text(row.get("descriptionHtml")))
    return RawJob(
        source_job_id=as_text(row.get("id")) or "",
        title=as_text(row.get("title")) or "",
        url=web_link(row.get("jobUrl")) or "",
        apply_url=web_link(row.get("applyUrl")),
        text=text[:MAX_TEXT],
        locations=text_list(places),
        # isRemote is a yes/no flag, not words from the posting, so it gives a value but no quote.
        workplace=stated or ("Remote" if row.get("isRemote") is True else None),
        workplace_quote=stated,
        employment=as_text(row.get("employmentType")),
        pay=_pay(row.get("compensation")),
        posted_at=iso_time(row.get("publishedAt")),
        raw=row,
    )


def _pay(compensation: Any) -> Pay | None:
    compensation = as_dict(compensation)
    for part in compensation.get("summaryComponents") or []:
        part = as_dict(part)
        if part.get("compensationType") != "Salary":
            continue
        low, high = money(part.get("minValue")), money(part.get("maxValue"))
        if low is None and high is None:
            continue
        raw = (as_text(compensation.get("compensationTierSummary")) or "")[:200]
        currency = as_text(part.get("currencyCode"))
        return Pay(low, high, currency, period_from(as_text(part.get("interval"))), raw)
    return None


READER = Reader("ashby", "api.ashbyhq.com", api_url, parse)
