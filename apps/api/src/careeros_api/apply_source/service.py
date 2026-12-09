"""Apply at the source: for a job from an agency's board or a page the person captured, the same
opening on the employer's own board, so they can apply there without a middleman.

Proof first: the employer posting shares the job's requisition (jobs/requisitions.py) or one of
its proof keys (the same requisition ID, link or ATS posting). Without proof, only one employer
posting with the same company, the same title words and the same place is shown, as "possibly the
same job" with that evidence. Two candidates, or none, show nothing: we never guess. Read-only.

Ported from careeros jobs/intel.py (best_route): the employer's own applicant system is the
direct route, found through the copies of the same opening.
"""

from typing import Any

from psycopg import AsyncConnection

from careeros_api.apply_source import repo
from careeros_api.apply_source.schemas import ApplyAtSourceOut
from careeros_api.jobs.requisitions import norm_company, norm_title, proof_keys

CAPTURED = "capture"  # the source of a page the person captured
MIDDLEMEN = frozenset({"staffing_agency", "prime_vendor", "implementation_partner", "consulting"})
Row = dict[str, Any]


async def find(conn: AsyncConnection, job: Row) -> ApplyAtSourceOut | None:
    """job: a row of jobs.repo.get_job."""
    if not (job["source"] == CAPTURED or _poster(job) in MIDDLEMEN):
        return None
    company = job["company_name"] or _fact(job, "company_as_given")
    keys = proof_keys(company, job["url"], job["apply_url"], job["raw_text"] or "")
    rows = await repo.same_opening(conn, job["id"], job["requisition_id"], sorted(keys))
    copies = [r for r in rows if _poster(r) not in MIDDLEMEN and apply_link(r)]
    if copies:
        if len({r["requisition_id"] or r["id"] for r in copies}) > 1:
            return None  # two different openings share a key: never guess
        shared = sorted(set(copies[0]["proof_keys"] or []) & keys)
        evidence = [key_evidence(k) for k in shared] or ["CareerOS grouped them as one opening."]
        return _out("same_opening", copies[0], evidence)
    return await _possible(conn, job)


async def _possible(conn: AsyncConnection, job: Row) -> ApplyAtSourceOut | None:
    employer = _fact(job, "end_client") or (
        _fact(job, "company_as_given") if job["source"] == CAPTURED else None
    )
    name = norm_company(employer)
    if not name:
        return None
    rows = await repo.at_company(conn, job["id"], name, norm_title(job["title"]))
    if len(rows) >= repo.MAX_CANDIDATES:
        return None  # more look-alikes than we read: a true second posting may be among the rest
    found = []
    for r in rows:
        place = _same_place(job, r)
        if (
            place
            and _poster(r) not in MIDDLEMEN
            and apply_link(r)
            and norm_company(r["company_name"]) == name
            and norm_title(r["title"]) == norm_title(job["title"])
        ):
            found.append((r, place))
    if len(found) != 1:
        return None
    r, place = found[0]
    evidence = [f"Same company: {r['company_name']}", f"Same title: {r['title']}", place]
    return _out("possibly_same", r, evidence)


def key_evidence(key: str) -> str:
    """A proof key (jobs/requisitions.py) in plain words."""
    kind, _, rest = key.partition(" ")
    if kind == "req":
        return f"Both postings give requisition ID {rest.rsplit(' ', 1)[-1]}."
    if kind == "post":
        return f"Both postings point to the same {rest.split(':', 1)[0].title()} posting."
    return f"Both postings link to the same page: {rest.rsplit(' ', 1)[-1]}"


def _same_place(a: Row, b: Row) -> str | None:
    if _fact(a, "workplace") == "remote" and _fact(b, "workplace") == "remote":
        return "Both are remote"
    places = {str(p).casefold(): str(p) for p in _list(b, "location")}
    same = [places[p.casefold()] for p in map(str, _list(a, "location")) if p.casefold() in places]
    return f"Same place: {same[0]}" if same else None


def _out(match: str, r: Row, evidence: list[str]) -> ApplyAtSourceOut:
    return ApplyAtSourceOut(
        match=match,  # type: ignore[arg-type]
        job_id=r["id"],
        title=r["title"],
        company=r["company_name"],
        apply_url=apply_link(r),
        evidence=evidence,
    )


def apply_link(r: Row) -> str:
    """The apply link, else the posting's page; https only, so the person never leaves on a
    plain http link."""
    for link in (r["apply_url"], r["url"]):
        if link and str(link).startswith("https://"):
            return str(link)
    return ""


def _poster(r: Row) -> Any:
    return _fact(r, "poster_kind")


def _fact(r: Row, name: str) -> Any:
    fact = r["facts"].get(name)
    return fact.get("value") if isinstance(fact, dict) else None


def _list(r: Row, name: str) -> list[Any]:
    value = _fact(r, name)
    return value if isinstance(value, list) else []
