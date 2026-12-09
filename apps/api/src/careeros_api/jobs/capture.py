"""Turn a job the person found on any page into a private job. Nothing here is fetched.

Every field came from a page, so every field is untrusted: it is cleaned and cut to size, and a
value we cannot read is dropped (unknown), never guessed.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.poster import poster_kind
from careeros_api.jobs.schemas import MAX_PASTED_TEXT, MAX_URL, CapturedPostingIn, RawJob
from careeros_api.jobs.text import html_to_text, safe_text
from careeros_api.platform.errors import UrlNotAllowedError
from careeros_api.platform.net import check_link

SHORT = 300
_TRACKING = re.compile(r"utm_.*|gclid|fbclid", re.IGNORECASE)
# A page can claim any date; one more than a day ahead would sit on top of "newest" forever.
_FUTURE_SLACK = timedelta(days=1)


@dataclass(frozen=True)
class Captured:
    job: RawJob
    facts: dict[str, Any]
    raw: dict[str, Any]  # the cleaned page fields, for raw_json


def canonical_url(url: str) -> str:
    """One stored form per page: lowercase host, no fragment, no utm_*, gclid or fbclid. The rest
    stays as written. Raises UrlNotAllowedError for links we would never open."""
    link = check_link(url.strip())
    kept = [p for p in link.query.split(b"&") if p and not _tracking(p)]
    default_port = {"http": 80, "https": 443}[link.scheme]
    return str(
        link.copy_with(
            fragment=None,
            query=b"&".join(kept) or None,
            port=None if link.port in (None, default_port) else link.port,
        )
    )


def source_job_id(workspace_id: UUID, link: str) -> str:
    """Two workspaces capturing one page never share a key."""
    return hashlib.sha256(f"{workspace_id}\x1f{link}".encode()).hexdigest()


def read(
    key: str, link: str, posting: CapturedPostingIn | None, pasted: str | None, now: datetime
) -> Captured | None:
    """The private job to store (key = source_job_id), or None when there is neither a title nor
    any text."""
    page = posting or CapturedPostingIn()
    pay_text = _short(page.pay_text)
    body = [_long(page.description), _long(pasted)]
    # The pay line goes first, so the pay-from-text rules read it before the description.
    text = "\n\n".join(part for part in [pay_text, *body] if part)[:MAX_PASTED_TEXT]
    title = _short(page.title) or _first_line("\n".join(body))
    if not title:
        return None
    company = _short(page.company)
    employment = _short(page.employment_type)
    job = RawJob(
        source_job_id=key,
        title=title,
        url=link,
        text=text,
        apply_url=_apply_link(page.apply_url),
        locations=tuple(place for place in [_short(page.location)] if place),
        employment=employment.replace("_", " ") if employment else None,  # FULL_TIME, schema.org
        posted_at=_posted(page.date_posted, now),
    )
    facts = to_facts(job) | {"poster_kind": poster_kind(company, text, own_board=False)}
    if company:
        facts["company_as_given"] = {
            "value": company,
            "quote": company,
            "source": "source_field",
            "confidence": 1.0,
        }
    raw = {
        "company": company,
        "location": job.locations[0] if job.locations else None,
        "employment_type": employment,
        "pay_text": pay_text,
        "date_posted": _short(page.date_posted),
    }
    return Captured(job=job, facts=facts, raw=raw)


def _tracking(pair: bytes) -> bool:
    return bool(_TRACKING.fullmatch(pair.split(b"=", 1)[0].decode("ascii", "ignore")))


def _long(value: str | None) -> str:
    return safe_text(html_to_text(value))[:MAX_PASTED_TEXT]


def _short(value: str | None) -> str | None:
    """One clean line: no tags, no NUL, single spaces, at most SHORT characters."""
    return " ".join(_long(value).split())[:SHORT] or None


def _first_line(text: str) -> str | None:
    return next((" ".join(line.split())[:SHORT] for line in text.split("\n") if line.strip()), None)


def _apply_link(value: str | None) -> str | None:
    """Kept only when it is a plain public http(s) link: never javascript:, never our network."""
    if not value or len(value) > MAX_URL:
        return None
    try:
        return str(check_link(safe_text(value).strip()))
    except UrlNotAllowedError:
        return None


def _posted(value: str | None, now: datetime) -> datetime | None:
    """A real date from the page, or unknown. "next tuesday" and future dates are unknown."""
    text = _short(value)
    if not text:
        return None
    try:
        posted = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    posted = posted if posted.tzinfo else posted.replace(tzinfo=UTC)
    return None if posted > now + _FUTURE_SLACK else posted
