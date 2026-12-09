from typing import Any
from urllib.parse import quote

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import html_to_text
from careeros_api.sources.readers.common import (
    Reader,
    as_dict,
    as_text,
    checked,
    iso_time,
    load_json,
    rows_under,
    web_link,
)


def api_url(slug: str) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{quote(slug, safe='')}/jobs?content=true"


def parse(body: bytes, slug: str) -> list[RawJob]:
    return checked([_job(row) for row in rows_under(load_json(body), "jobs")])


def _job(row: dict[str, Any]) -> RawJob:
    location = as_text(as_dict(row.get("location")).get("name"))
    url = web_link(row.get("absolute_url")) or ""
    return RawJob(
        source_job_id=as_text(row.get("id")) or "",
        title=as_text(row.get("title")) or "",
        url=url,
        apply_url=url or None,
        text=html_to_text(as_text(row.get("content"))),
        locations=(location,) if location else (),
        # first_published, not updated_at: an edit is not a new posting
        posted_at=iso_time(row.get("first_published")),
        raw=row,
    )


# One call returns every job with its full text; big company boards send more than 20 MB.
READER = Reader("greenhouse", "boards-api.greenhouse.io", api_url, parse, max_bytes=80_000_000)
