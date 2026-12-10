"""Job-alert digests from job boards: one alert-only job per listed job.

A mail is an alert only when it comes from the board's own domain. A job link counts only when it
matches the board's own job-page pattern; the kept link is rebuilt from the job id on a fixed https
host, so tracking parameters are dropped. A click tracker's link is unwrapped from its own
parameters, never followed. Ported from the old CareerOS careeros/sources/alert_emails.py.
"""

import re
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlsplit

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.pay_text import pay_in_text
from careeros_api.jobs.schemas import RawJob
from careeros_api.mailjobs.message import MailJob, Message, arrived, clean, sender_of

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_PATH_PART = r"([\w%,.()+~-]{1,160})"
# board: (sender domains, job link pattern on "host/path?query", clean link, company above title)
BOARDS: dict[str, tuple[tuple[str, ...], str, str, bool]] = {
    "linkedin": (
        ("linkedin.com",),
        r"(?:www\.)?linkedin\.com/(?:comm/)?jobs/view/(\d{5,15})/?\?",
        "https://www.linkedin.com/jobs/view/{}/",
        False,
    ),
    "indeed": (
        ("indeed.com",),
        r"(?:www\.)?indeed\.com/(?:viewjob|rc/clk(?:/dl)?|pagead/clk(?:/dl)?)\?(?:.*&)?"
        r"jk=([0-9a-f]{12,20})(?:&|$)",
        "https://www.indeed.com/viewjob?jk={}",
        False,
    ),
    "dice": (
        ("dice.com",),
        rf"(?:www\.)?dice\.com/job-detail/({_UUID})/?\?",
        "https://www.dice.com/job-detail/{}",
        False,
    ),
    "glassdoor": (
        ("glassdoor.com",),
        r"(?:www\.)?glassdoor\.com/(?:partner/jobListing\.htm|job-listing/[^?]*)\?(?:.*&)?"
        r"(?:jobListingId|jl)=(\d{5,20})(?:&|$)",
        "https://www.glassdoor.com/job-listing/j?jl={}",
        True,
    ),
    # shortcut: built from ZipRecruiter's public job-page shape, not checked against a real alert
    # mail yet; adjust the pattern when the first real one arrives.
    "ziprecruiter": (
        ("ziprecruiter.com",),
        rf"(?:www\.)?ziprecruiter\.com/c/{_PATH_PART}/Job/{_PATH_PART}/-in-{_PATH_PART}\?(?:.*&)?"
        r"jid=([0-9a-f]{8,32})(?:&|$)",
        "https://www.ziprecruiter.com/c/{}/Job/{}/-in-{}?jid={}",
        False,
    ),
    "wellfound": (
        ("wellfound.com",),
        r"wellfound\.com/jobs/(\d{3,12}(?:-[a-z0-9]+){0,12})/?\?",
        "https://wellfound.com/jobs/{}",
        False,
    ),
    "hiringcafe": (
        ("hiring.cafe",),
        r"hiring\.cafe/viewjob/([a-z0-9]{6,40})/?\?",
        "https://hiring.cafe/viewjob/{}",
        False,
    ),
    # shortcut: built from Monster's public job-page shape ("title-place--uuid"), not checked
    # against a real alert mail yet; adjust the pattern when the first real one arrives.
    "monster": (
        ("monster.com",),
        rf"(?:www\.)?monster\.com/job-openings/([a-z0-9][a-z0-9-]{{0,159}})--({_UUID})/?\?",
        "https://www.monster.com/job-openings/{}--{}",
        False,
    ),
}
# The hosts of the rebuilt links: the only places an alert job's page may be read from.
BOARD_HOSTS = frozenset(urlsplit(spec[2]).hostname or "" for spec in BOARDS.values())
_PATTERNS = {board: re.compile(spec[1] + ".*", re.DOTALL) for board, spec in BOARDS.items()}
_POSTED = re.compile(
    r"^(?:posted\b.{0,30}|just posted|new|today|yesterday"
    r"|\d{1,3}\+?\s*(?:h|d|hr|hrs|hours?|days?|weeks?|months?)(?: ago)?)$",
    re.IGNORECASE,
)
_BLOCK = {"p", "div", "td", "th", "tr", "br", "li", "table", "h1", "h2", "h3", "h4", "h5", "h6"}
_MAX_LINK = 2048
_MAX_JOBS = 200  # a real digest lists at most a few dozen jobs
_MAX_HTML = 300_000  # a real digest is about 50 to 150 KB of HTML
_LOOK_AHEAD = 12


class _Tokens(HTMLParser):
    """HTML -> [(link or None, text)]: one entry per link text or text block."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[tuple[str | None, str]] = []
        self.buf: list[str] = []
        self.href: str | None = None
        self.skip = 0

    def flush(self) -> None:
        text = " ".join("".join(self.buf).split())
        self.buf = []
        if text:
            self.out.append((self.href, text))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("style", "script"):
            self.skip += 1
        elif tag == "a":
            self.flush()
            self.href = (dict(attrs).get("href") or "")[:_MAX_LINK]
        elif tag in _BLOCK:
            self.flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script"):
            self.skip = max(0, self.skip - 1)
        elif tag == "a":
            self.flush()
            self.href = None
        elif tag in _BLOCK:
            self.flush()

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.buf.append(data)


def board_of(sender: str) -> str | None:
    domain = sender_of(sender)[1].rpartition("@")[2]
    return next(
        (
            board
            for board, (domains, *_) in BOARDS.items()
            if any(domain == d or domain.endswith("." + d) for d in domains)
        ),
        None,
    )


def canonical(board: str, href: str, depth: int = 0) -> str | None:
    """The board's clean job link, or None."""
    try:
        p = urlsplit(href.strip()[:_MAX_LINK])
        bad = p.scheme != "https" or p.username or p.password or p.port is not None
    except ValueError:
        return None
    if bad:
        return None
    found = _PATTERNS[board].fullmatch(f"{p.hostname}{p.path}?{p.query}")
    if found:
        return BOARDS[board][2].format(*found.groups())
    if depth == 0:
        for _, value in parse_qsl(p.query)[:20]:
            if value.startswith("https://") and (link := canonical(board, value, 1)):
                return link
    return None


def alert_jobs(msg: Message, board: str) -> list[MailJob]:
    """One job per listed job that has a clean link and a company. Text-only alerts give none."""
    parser = _Tokens()
    parser.feed(msg.html[:_MAX_HTML])
    parser.close()
    tokens = parser.out
    jobs: list[MailJob] = []
    seen: set[str] = set()
    for i, (href, title) in enumerate(tokens):
        link = canonical(board, href) if href else None
        if not link or link in seen:
            continue
        seen.add(link)
        company, location, pay = _company_place_pay(board, tokens, i, link)
        if company:
            jobs.append(_job(msg, board, link, title, company, location, pay))
        if len(jobs) == _MAX_JOBS:
            break
    return jobs


def _company_place_pay(
    board: str, tokens: list[tuple[str | None, str]], i: int, link: str
) -> tuple[str, str, str]:
    fields = []
    for other, text in tokens[i + 1 : i + _LOOK_AHEAD]:
        if other is not None:
            if canonical(board, other) == link:  # a "View job" button for the same job
                continue
            break
        fields.append(text)
    rest = [f for f in fields if not _POSTED.match(f)]
    # A line that is only pay ("$60 - $70 Per Hour") is the pay, never the company or place.
    pay = next((f for f in rest if len(f) <= 120 and f[:1] == "$" and pay_in_text(f)), "")
    rest = [f for f in rest if f != pay]
    if BOARDS[board][3]:
        company = tokens[i - 1][1] if i and tokens[i - 1][0] is None else ""
        return company, rest[0] if rest else "", pay
    company = rest[0] if rest else ""
    if " \u00b7 " in company:  # LinkedIn: "Company · Place" on one line
        company, _, place = company.partition(" \u00b7 ")
        return company, place, pay
    return company, rest[1] if len(rest) > 1 else "", pay


def _job(
    msg: Message, board: str, link: str, title: str, company: str, place: str, pay: str
) -> MailJob:
    location = clean(place, 180)
    pay_text = clean(pay, 120)
    job = RawJob(
        source_job_id=f"{board}:{link}",
        title=clean(title, 180),
        url=link,
        text="",
        locations=(location,) if location else (),
        pay=pay_in_text(pay_text) if pay_text else None,
    )
    return MailJob(
        kind="job_alert",
        source=board,
        job=job,
        facts=to_facts(job),
        arrived_at=arrived(msg),
        company=clean(company, 180),
        alert_only=True,
        pay_text=pay_text or None,
    )
