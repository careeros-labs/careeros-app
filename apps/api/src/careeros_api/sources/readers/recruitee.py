"""Recruitee career sites (https://<company>.recruitee.com): one GET of /api/offers/ returns every
published job with its text. Ported from the old app's Recruitee adapter."""

import re
from typing import Any

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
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

DOMAIN = ".recruitee.com"
_COMPANY = re.compile(r"(?!(?:www|api|app|careers)\.)([a-z0-9][a-z0-9-]{0,62})\.recruitee\.com")


def slug_for(host: str) -> str | None:
    """'kestrel.recruitee.com' -> 'kestrel'; Recruitee's own sites are no company."""
    found = _COMPANY.fullmatch(host)
    return found[1] if found else None


def board_url(slug: str) -> str:
    return f"https://{slug}{DOMAIN}"


def api_url(slug: str) -> str:
    return f"https://{slug}{DOMAIN}/api/offers/"


def parse(body: bytes, slug: str) -> list[RawJob]:
    """Job links must be on this board's own site, <slug>.recruitee.com, never another company's
    or Recruitee's own (app., api.)."""
    rows = rows_under(load_json(body), "offers")
    host = f"{slug}{DOMAIN}"
    published = (row for row in rows if row.get("status", "published") == "published")
    return checked([_job(row, host) for row in published])


def _job(row: dict[str, Any], host: str) -> RawJob:
    # shortcut: a company on its own domain sends careers_url there, so its jobs are dropped as
    # off-host; build the link from the offer's slug on <slug>.recruitee.com once we have seen
    # that Recruitee sends such a link on to the company's own domain.
    url = link_on(row.get("careers_url"), host) or ""
    place = ", ".join(text_list([row.get(key) for key in ("city", "state_code", "country")]))
    parts = (html_to_text(as_text(row.get(key))) for key in ("description", "requirements"))
    published = as_text(row.get("published_at")) or ""
    return RawJob(
        source_job_id=as_text(row.get("id")) or "",
        title=as_text(row.get("title")) or "",
        url=url,
        apply_url=url or None,
        text="\n\n".join(part for part in parts if part)[:MAX_TEXT],
        locations=(place,) if place else (),
        # remote is a yes/no flag, not words from the posting, so it gives no quote.
        workplace="Remote" if row.get("remote") is True else None,
        employment=as_text(row.get("employment_type_code")),
        posted_at=iso_time(published.removesuffix(" UTC")),  # "2026-12-01 10:00:00 UTC"
        raw=row,
    )


READER = Reader("recruitee", "recruitee.com", api_url, parse)
