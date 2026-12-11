"""Oracle Recruiting Cloud career sites, through the public job list the careers page itself uses.

GET .../hcmRestApi/resources/latest/recruitingCEJobRequisitions (finder findReqs) lists 25 jobs a
page, newest first; recruitingCEJobRequisitionDetails (finder ById) gives one job's text.
A board is <tenant>.fa.<region>.oraclecloud.com and one career site number, e.g. CX_1, or the same
career site served on the company's own host (slug "<host>/<site>"), seen with the same paths.
"""

import re
from dataclasses import replace
from datetime import UTC, datetime, time
from typing import Any

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.common import (
    BadExtractionError,
    BoardRead,
    BoardReadError,
    Fetch,
    ReadBudgetSpentError,
    Reader,
    as_dict,
    as_text,
    checked,
    iso_time,
    load_json,
    positive_int,
    rows_under,
)

PAGE_SIZE = 25
MAX_PAGES = 8  # 200 jobs a read
DOMAIN = ".oraclecloud.com"
_HOST = re.compile(r"([a-z0-9][a-z0-9-]{0,62})\.fa\.([a-z0-9]{2,12})\.oraclecloud\.com")
# A company's own host: dotted labels ending in a letters-only top level, so never an IP address.
_OWN_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_LOCALE = re.compile(r"[a-z]{2}(-[A-Z]{2})?", re.I)
_SITE = re.compile(r"[A-Za-z0-9_]{1,40}")
_JOB_ID = re.compile(r"[0-9]{1,20}")  # anything else could change the finder query
_API = "hcmRestApi/resources/latest"


def is_career_site_path(path: list[str]) -> bool:
    """The path every Oracle Recruiting Cloud career site starts with, on any host."""
    return [p.lower() for p in path[:2]] == ["hcmui", "candidateexperience"]


def slug_for(host: str, path: list[str]) -> str | None:
    """'acme.fa.us2.oraclecloud.com', ['hcmUI', 'CandidateExperience', 'en', 'sites', 'CX_1']
    -> 'acme/us2/CX_1'; on a company's own host, 'careers.acme.com/CX_1'."""
    if len(path) < 5 or not is_career_site_path(path):
        return None
    locale, sites, site = path[2:5]
    if not _LOCALE.fullmatch(locale) or sites.lower() != "sites" or not _SITE.fullmatch(site):
        return None
    if found := _HOST.fullmatch(host):
        return f"{found[1]}/{found[2]}/{site}"
    # Oracle's own domain, or a host made to look like it, is never a company's own host.
    if "oraclecloud." in host or not _OWN_HOST.fullmatch(host):
        return None
    return f"{host}/{site}"


def _parts(slug: str) -> tuple[str, str, str]:
    """(https://host, the job id prefix, the site number)."""
    parts = slug.split("/")
    if len(parts) == 2:  # the company's own host
        host, site = parts
        return f"https://{host}", host, site
    tenant, region, site = parts
    return f"https://{tenant}.fa.{region}{DOMAIN}", tenant, site


def board_url(slug: str) -> str:
    host, _, site = _parts(slug)
    return f"{host}/hcmUI/CandidateExperience/en/sites/{site}"


def api_url(slug: str) -> str:
    host, _, _ = _parts(slug)
    return f"{host}/{_API}/recruitingCEJobRequisitions"


def _list_url(slug: str, offset: int) -> str:
    _, _, site = _parts(slug)
    return (
        f"{api_url(slug)}?onlyData=true&expand=requisitionList&finder=findReqs;siteNumber={site},"
        f"limit={PAGE_SIZE},offset={offset},sortBy=POSTING_DATES_DESC"
    )


def _detail_url(slug: str, job_id: str) -> str:
    host, _, site = _parts(slug)
    return (
        f"{host}/{_API}/recruitingCEJobRequisitionDetails?onlyData=true&expand=all"
        f"&finder=ById;Id=%22{job_id}%22,siteNumber={site}"
    )


async def read(fetch: Fetch, slug: str, known: frozenset[str], now: datetime) -> BoardRead:
    """Every list page, then one detail request per job not stored yet, while the budget lasts."""
    listed, complete = await _list(fetch, slug)
    seen = tuple(job.source_job_id for job in listed if job.source_job_id in known)
    postings: list[RawJob] = []
    waiting = False
    try:
        for job in listed:
            if job.source_job_id in known:
                continue
            try:
                body = await fetch("GET", _detail_url(slug, job.raw["Id"]), None)
            except BoardReadError as exc:
                if exc.code == "http_404":  # closed between the list and its detail
                    continue
                raise
            postings.append(_with_detail(job, load_json(body)))
    except ReadBudgetSpentError:
        # New jobs not read yet wait for the next read, which comes soon while reads still
        # bring jobs; the list itself was read.
        waiting = bool(postings)
    return BoardRead(postings, seen, complete, waiting=waiting)


async def _list(fetch: Fetch, slug: str) -> tuple[list[RawJob], bool]:
    """The listed jobs, and whether the whole list was read without the list moving."""
    found: list[RawJob] = []
    ids: set[str] = set()
    done = total = 0
    complete = shifted = False
    try:
        for _ in range(MAX_PAGES):
            data = load_json(await fetch("GET", _list_url(slug, done), None))
            wrappers = rows_under(data, "items")
            wrapper = wrappers[0] if wrappers else {}
            page = rows_under(wrapper, "requisitionList")
            count = len(wrapper["requisitionList"])  # every row moves the offset
            if done == 0:
                total = positive_int(wrapper.get("TotalJobsCount"))
            if not count:
                if done == 0 and total:
                    raise BadExtractionError("empty first page")
                complete = done == 0
                break
            done += count
            for row in page:
                job = _listed(row, slug)
                if job.source_job_id and job.source_job_id in ids:
                    shifted = True  # a job posted between page reads moves the list
                    continue
                ids.add(job.source_job_id)
                found.append(job)
            if not (done < total if total else count >= PAGE_SIZE):
                complete = True
                break
    except ReadBudgetSpentError:
        complete = False
    return checked(found), complete and not shifted


def _listed(row: dict[str, Any], slug: str) -> RawJob:
    job_id = as_text(row.get("Id")) or ""
    if not _JOB_ID.fullmatch(job_id):
        job_id = ""  # no id we can put in a query: checked() drops it
    _, tenant, site = _parts(slug)
    url = f"{board_url(slug)}/job/{job_id}" if job_id else ""
    workplace = as_text(row.get("WorkplaceType"))
    location = as_text(row.get("PrimaryLocation"))
    return RawJob(
        source_job_id=f"{tenant}/{site}/{job_id}" if job_id else "",
        title=as_text(row.get("Title")) or "",
        url=url,
        apply_url=url or None,
        text=html_to_text(as_text(row.get("ShortDescriptionStr")))[:MAX_TEXT],
        locations=(location,) if location else (),
        workplace=workplace,
        workplace_quote=workplace,
        employment=as_text(row.get("JobSchedule")),
        posted_at=_day(row.get("PostedDate")),
        raw=row | {"Id": job_id},
    )


def _with_detail(job: RawJob, data: Any) -> RawJob:
    items = rows_under(data, "items")
    info = items[0] if items else {}
    parts = (
        info.get("ExternalDescriptionStr"),
        info.get("ExternalResponsibilitiesStr"),
        info.get("ExternalQualificationsStr"),
    )
    text = "\n\n".join(html_to_text(as_text(part)) for part in parts if as_text(part))
    return replace(
        job,
        text=(text or job.text)[:MAX_TEXT],
        posted_at=iso_time(info.get("ExternalPostedStartDate")) or job.posted_at,
        raw=job.raw | {"detail": as_dict(info)},
    )


def _day(value: Any) -> datetime | None:
    """PostedDate is a plain day, e.g. 2027-01-04."""
    when = iso_time(value)
    return datetime.combine(when.date(), time(), UTC) if when else None


def _one_answer_is_not_enough(body: bytes, slug: str) -> list[RawJob]:
    raise BadExtractionError("Oracle Recruiting Cloud is read page by page")


READER = Reader("oracle", "oraclecloud.com", api_url, _one_answer_is_not_enough, paged=read)
