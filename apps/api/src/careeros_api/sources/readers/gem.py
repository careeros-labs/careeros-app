"""Gem job boards (jobs.gem.com/<board>). Gem's public Job Board API sends every posting of a
board with its full text in one answer. Answers are untrusted data."""

from typing import Any
from urllib.parse import quote

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.common import (
    Reader,
    as_dict,
    as_text,
    checked,
    iso_time,
    load_json,
    rows_under,
    text_list,
    web_link,
)

HOST = "jobs.gem.com"
# Gem's own fields, put in words our rules read. "in_office" is Gem's word for on-site.
_WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "in_office": "onsite"}


def api_url(slug: str) -> str:
    return f"https://api.gem.com/job_board/v0/{quote(slug, safe='')}/job_posts/"


def board_url(slug: str) -> str:
    return f"https://{HOST}/{slug}"


def parse(body: bytes, slug: str) -> list[RawJob]:
    return checked([_job(row) for row in rows_under(load_json(body), None)])


def _job(row: dict[str, Any]) -> RawJob:
    url = web_link(row.get("absolute_url")) or ""
    offices = row.get("offices")
    offices = offices if isinstance(offices, list) else []
    places = [as_dict(as_dict(office).get("location")).get("name") for office in offices]
    if not places:
        places = [as_dict(row.get("location")).get("name")]
    text = as_text(row.get("content_plain")) or html_to_text(as_text(row.get("content")))
    employment = as_text(row.get("employment_type"))
    return RawJob(
        source_job_id=as_text(row.get("id")) or "",
        title=as_text(row.get("title")) or "",
        url=url,
        apply_url=url or None,
        text=text[:MAX_TEXT],
        locations=tuple(dict.fromkeys(text_list(places))),
        # A field, not the posting's own words: it gives a value but no quote.
        workplace=_WORKPLACE.get(as_text(row.get("location_type")) or ""),
        # "full_time" is one word to our whole-word rules; "full time" is not.
        employment=employment.replace("_", " ") if employment else None,
        # first_published_at, not updated_at: an edit is not a new posting
        posted_at=iso_time(row.get("first_published_at")),
        raw=row,
    )


READER = Reader("gem", "api.gem.com", api_url, parse)
