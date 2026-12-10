"""Staffing-firm job boards on Bullhorn's career portal (github.com/bullhorn/career-portal).

The portal's own app.json names the firm's corp token and swimlane. Its job list is the public
search the portal itself calls:
GET https://public-rest<swimlane>.bullhornstaffing.com/rest-services/<token>/search/JobOrder
with the portal's own query (open, not deleted), newest first, 30 a page. The list already holds
each job's public description, so no detail requests are needed.
"""

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.careers_site import site_root
from careeros_api.sources.readers.common import (
    BadExtractionError,
    BoardRead,
    Fetch,
    ReadBudgetSpentError,
    Reader,
    as_dict,
    as_text,
    checked,
    load_json,
    money,
    period_from,
    positive_int,
    rows_under,
)

NAME = "bullhorn"
PAGE_SIZE = 30  # the portal's own page size
MAX_PAGES = 10  # 300 jobs a read
_TOKEN = re.compile(r"[A-Za-z0-9]{1,40}")  # the portal itself refuses any other token
_SWIMLANE = re.compile(r"[0-9]{1,3}")
_JOB_ID = re.compile(r"[0-9]{1,20}")
_FIELDS = (
    "id,title,address(city,state,zip),employmentType,dateLastPublished,publicDescription,"
    "salary,salaryUnit"
)
_LATEST_MILLIS = 10**13  # year 2286; anything bigger is a broken value


def portal_address(url: str) -> str:
    """The stored form of a portal: https on a public site, no query, no #/jobs/... part."""
    path = urlsplit(url.strip()).path.rstrip("/")
    return f"{site_root(url)}{path}"


async def read(fetch: Fetch, portal: str, known: frozenset[str], now: datetime) -> BoardRead:
    token, api = _service(load_json(await fetch("GET", f"{portal}/app.json", None)))
    found: list[RawJob] = []
    done = total = 0
    complete = False
    try:
        for _ in range(MAX_PAGES):
            data = load_json(await fetch("GET", _search_url(api, done), None))
            rows = rows_under(data, "data")
            count = len(data["data"])  # every row moves the start, also a skipped one
            if done == 0:
                total = positive_int(data.get("total"))
            if not count:
                if done == 0 and total:
                    raise BadExtractionError("empty first page")
                complete = done == 0
                break
            done += count
            found += [_job(row, token, portal) for row in rows]
            if not (done < total if total else count >= PAGE_SIZE):
                complete = True
                break
    except ReadBudgetSpentError:
        complete = False
    return BoardRead(checked(found), complete=complete)


def _service(config: Any) -> tuple[str, str]:
    """(corp token, search address) from app.json; anything odd never reaches a request."""
    service = as_dict(as_dict(config).get("service"))
    token, swimlane = as_text(service.get("corpToken")), as_text(service.get("swimlane"))
    if (
        not token
        or not _TOKEN.fullmatch(token)
        or not swimlane
        or not _SWIMLANE.fullmatch(swimlane)
    ):
        raise BadExtractionError("not a Bullhorn career portal")
    return token, f"https://public-rest{swimlane}.bullhornstaffing.com/rest-services/{token}"


def _search_url(api: str, start: int) -> str:
    return (
        f"{api}/search/JobOrder?query=(isOpen:1)%20AND%20(isDeleted:0)&fields={_FIELDS}"
        f"&count={PAGE_SIZE}&start={start}&sort=-dateLastPublished&showTotalMatched=true"
    )


def _job(row: dict[str, Any], token: str, portal: str) -> RawJob:
    job_id = as_text(row.get("id")) or ""
    if not _JOB_ID.fullmatch(job_id):
        job_id = ""  # checked() drops it
    url = f"{portal}/#/jobs/{job_id}" if job_id else ""
    return RawJob(
        source_job_id=f"{token}/{job_id}" if job_id else "",
        title=as_text(row.get("title")) or "",
        url=url,
        apply_url=url or None,
        text=html_to_text(as_text(row.get("publicDescription")))[:MAX_TEXT],
        locations=_place(row.get("address")),
        employment=_words(row.get("employmentType")),
        pay=_pay(row.get("salary"), as_text(row.get("salaryUnit"))),
        posted_at=_from_millis(row.get("dateLastPublished")),
        raw=row,
    )


def _words(value: Any) -> str | None:
    """Text only: a number here is junk, not a job type."""
    return as_text(value) if isinstance(value, str) else None


def _place(value: Any) -> tuple[str, ...]:
    address = as_dict(value)
    words = [as_text(address.get("city")), as_text(address.get("state"))]
    place = ", ".join(word for word in words if word)
    return (place,) if place else ()


def _pay(value: Any, unit: str | None) -> Pay | None:
    """One figure as the firm gave it; Bullhorn names no currency, so none is guessed."""
    amount = money(value)
    if amount is None:
        return None
    return Pay(amount, amount, None, period_from(unit), f"{value} {unit or ''}".strip())


def _from_millis(value: Any) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not 0 < value < _LATEST_MILLIS:
        return None
    return datetime.fromtimestamp(value / 1000, UTC)


def _one_answer_is_not_enough(body: bytes, portal: str) -> list[RawJob]:
    raise BadExtractionError("a Bullhorn portal is read page by page")


READER = Reader(NAME, "", lambda portal: portal, _one_answer_is_not_enough, paged=read)
