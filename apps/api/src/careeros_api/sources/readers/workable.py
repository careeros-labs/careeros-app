# Adapted from Job Hunter sources.py by Achyuth Pothuganti: the widget API with details=true.
"""Workable accounts: one GET returns every open job with its text."""

from typing import Any
from urllib.parse import quote

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import html_to_text
from careeros_api.sources.readers.common import (
    Reader,
    as_text,
    checked,
    iso_time,
    link_on,
    load_json,
    rows_under,
    text_list,
)

HOST = "apply.workable.com"
NOT_ACCOUNTS = frozenset({"j", "api"})  # apply.workable.com/j/<code> is one job, not a company


def api_url(slug: str) -> str:
    return f"https://{HOST}/api/v1/widget/accounts/{quote(slug, safe='')}?details=true"


def parse(body: bytes, slug: str) -> list[RawJob]:
    return checked([_job(row) for row in rows_under(load_json(body), "jobs")])


def _job(row: dict[str, Any]) -> RawJob:
    url = link_on(row.get("url"), HOST) or link_on(row.get("shortlink"), HOST) or ""
    place = ", ".join(text_list([row.get(key) for key in ("city", "state", "country")]))
    return RawJob(
        source_job_id=as_text(row.get("shortcode")) or "",
        title=as_text(row.get("title")) or "",
        url=url,
        apply_url=link_on(row.get("application_url"), HOST) or url or None,
        text=html_to_text(as_text(row.get("description"))),
        locations=(place,) if place else (),
        # telecommuting is a yes/no flag, not words from the posting, so it gives no quote.
        workplace="Remote" if row.get("telecommuting") is True else None,
        employment=as_text(row.get("employment_type")),
        # created_at is when the job was drafted, not when it was posted.
        posted_at=iso_time(row.get("published_on")),
        raw=row,
    )


READER = Reader("workable", HOST, api_url, parse)
