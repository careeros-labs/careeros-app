"""Vendor requirement mail ("Role: Java Developer | Rate: $65/hr C2C | Duration: 12 months") as one
job posting. A consultant hotlist (a vendor advertising its own people) is never a job.

Fields are read only from labelled lines ("Rate: ...", "Job Title - ...", a table row, a label on
one line and its value on the next). The first value wins, so the newest mail in a forwarded chain
counts first. Hotlist words and the title rules are ported from the old CareerOS
careeros/inbox/intake.py and rules/sources.json.
"""

import hashlib
import re
from collections.abc import Iterator
from decimal import Decimal

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.pay_text import pay_in_text
from careeros_api.jobs.requisitions import norm_company, norm_title, proof_keys
from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.mailjobs.message import MailJob, Message, arrived, body_text, clean, sender_of

HOTLIST = re.compile(
    r"\bhot ?lists?\b|\bbench (?:consultants?|sales|profiles?|resources?|list)\b"
    r"|\bon (?:our )?bench\b|\bconsultants? (?:are )?available\b|\bavailable consultants?\b",
    re.IGNORECASE,
)
_LABELS = {
    "title": ("job title", "position title", "job role", "role", "position", "title", "job"),
    "location": ("job location", "work location", "location", "locations"),
    "rate": ("pay rate", "hourly rate", "rate", "pay", "salary", "compensation", "budget"),
    "duration": ("contract duration", "project duration", "duration", "contract length"),
    "client": ("end client", "end-client", "client name", "client"),
    "visa": ("visa status", "visa type", "work authorization", "visa", "eligibility"),
    "workplace": ("work mode", "work model", "workplace", "onsite/remote", "remote/onsite"),
}
_FIELD = {label: field for field, labels in _LABELS.items() for label in labels}
_ANY_LABEL = "|".join(re.escape(label) for label in sorted(_FIELD, key=len, reverse=True))
_PAIR = re.compile(rf"(?<![\w-])({_ANY_LABEL})[ \t]{{0,3}}[:=]", re.IGNORECASE)
_DASH = re.compile(rf"({_ANY_LABEL})[ \t]{{1,3}}[-\u2013\u2014][ \t]", re.IGNORECASE)
_ALONE = re.compile(rf"({_ANY_LABEL})[ \t]{{0,3}}:?", re.IGNORECASE)
_LEADING = re.compile(r"^[\s>\u2022*\u00b7-]+")
_TRIM = " \t.,;:|*\u2022"
# "Client: Example Bank. Send resume." ends at the sentence; "U.S. Bank", "St. Louis", "Sr. Java
# Developer" and "$65.50/hr" do not. shortcut: a value ending in an initialism followed by a new
# sentence ("Example Bank N.A. Send resume") is not cut; add a word list if that shows up.
_SENTENCE_END = re.compile(r"(?<!\b[A-Za-z])(?<!\b(?:St|Ft|Mt|Sr|Jr|Dr))\.\s+(?=[A-Z])")
# Mail that only talks about a job is not a requirement: it needs a rate, a duration, a client or
# a contract word.
_VENDOR_WORDS = re.compile(
    r"\b(?:c2c|corp[ -]to[ -]corp|w-?2|1099|implementation partner|end client|prime vendor)\b",
    re.IGNORECASE,
)
ROLE_NOUN = re.compile(
    r"\b(?:engineer|developer|analyst|architect|administrator|admin|scientist|manager|lead"
    r"|consultant|designer|tester|specialist|programmer|devops|sre|qa|master|owner|dba)\b",
    re.IGNORECASE,
)
_NOT_A_TITLE = re.compile(
    r"\b(?:ignore|instructions?|disregard|send|ssn|password|passport|click|reply|forward"
    r"|assistant)\b",
    re.IGNORECASE,
)
# "We have an urgent need for a Senior Data Engineer with ...": the words after the ask, up to a
# small word ("with", "to"), as a vendor writes a role in a sentence.
_TITLE_WORD = r"(?!(?:to|with|for|at|in|on|who|that|and|our|the|from|based)\b)[\w.+#/&-]+"
_BODY_ROLE = re.compile(
    r"\b(?:we|i)(?: are| am)? (?:have|need|hiring|looking for)\b(?: an?)?"
    r"(?: (?:urgent|immediate|new|open))?(?: (?:need|requirement|opening|position|role) for)?"
    rf"(?: an?)? ({_TITLE_WORD}(?: {_TITLE_WORD}){{0,5}})",
    re.IGNORECASE,
)
_TITLE_CHARS = re.compile(r"[\w .+#/&,()'-]+")
_SUBJECT_PREFIX = re.compile(r"^\s*(?:(?:re|fwd?|fw)\s*:\s*)+", re.IGNORECASE)
_SUBJECT_PARTS = re.compile(r"\s[-\u2013\u2014]\s|[|:()\[\]]")
_LEAD_WORDS = re.compile(
    r"^(?:(?:urgent|immediate|hot|new|direct client)\s+)*"
    r"(?:(?:need|needs|needed|requirement|req|opening|opportunity|hiring|looking)\s+(?:for\s+)?)?"
    r"(?:an?\s+)?",
    re.IGNORECASE,
)
# "Direct client", "Banking client", "Confidential": a description, not the client's name.
_NOT_A_NAME = re.compile(
    r"\b(?:confidential|undisclosed|disclosed|direct|client|customer|leading|major|fortune"
    r"|reputed|tbd|n/?a|our)\b",
    re.IGNORECASE,
)
_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_TITLE_NOISE = {"c2c", "w2", "1099", "only", "remote", "hybrid", "onsite", "urgent", "need"}
_SAME_WORD = {"sr": "senior", "jr": "junior", "dev": "developer", "engg": "engineer"}
_PLACE_NOISE = {"hybrid", "onsite", "on", "site", "days", "day", "week", "a"}
_DURATION = re.compile(r"(\d{1,3})\s*\+?\s*(months?|mos?|years?|yrs?|weeks?|wks?)\b", re.I)
_MAX_VALUES = 5


_JOB_WORDS = re.compile(
    r"\b(?:req(?:uirement)?s?|openings?|positions?|roles?|jobs?|hiring|needed|urgent need"
    r"|immediate need|contract(?:or)?|c2h|full[ -]time)\b",
    re.IGNORECASE,
)


# Vendor subject layouts: "Urgent Requirement || Data Engineer || Denver, CO (Onsite) || W2",
# "Senior Java Developer - W2 Contract - 100% Remote", "ETL Developer- Austin, US (Hybrid)-
# ABCD00123456". Parts are split by "|" or a dash with a space beside it.
_SEPARATOR = re.compile(r"\|| [-\u2013\u2014]|[-\u2013\u2014] ")
_CONTRACT_SIGN = re.compile(
    r"(?i:\b(?:c2c|c2h|corp[ -]to[ -]corp|w-?2|1099|contract)\b)|\b[A-Z]{2,}\d{5,}\b|\|\|"
)
_PLACE = re.compile(r"\b[A-Z][a-z]+\.?(?: [A-Z][a-z]+){0,2}, ?(?:[A-Z]{2}|USA?)\b")
_WORKPLACE = re.compile(r"\b(?:on-?site|hybrid|remote)\b", re.IGNORECASE)
_MARKETING = re.compile(
    r"\b(?:tips?|webinars?|newsletters?|digest|masterclass|workshops?|e-?books?|career advice"
    r"|promo(?:tion)?s?|this week in|weekly roundup|issue #?\d+)\b|\d+ ?% off\b",
    re.IGNORECASE,
)
_MARKETING_SENDER = re.compile(
    r"^(?:news(?:letters?)?|marketing|promos?|promotions|digest|webinars?|events|tips|learn"
    r"|academy)@"
)


def job_subject(subject: str) -> bool:
    head = subject[:300]
    return any(p.search(head) for p in (ROLE_NOUN, _VENDOR_WORDS, _JOB_WORDS)) or (
        requirement_subject(head)
    )


def requirement_subject(subject: str) -> bool:
    """A vendor's requirement by the subject's layout alone: parts split by "|" or " - ", a
    contract word or requisition id, and a role (or both a place and a workplace); never a
    subject with a marketing word ("Data Engineer tips - W2 vs 1099")."""
    head = subject[:300]
    return bool(
        _SEPARATOR.search(head)
        and _CONTRACT_SIGN.search(head)
        and (
            ROLE_NOUN.search(head)
            or _JOB_WORDS.search(head)
            or (_PLACE.search(head) and _WORKPLACE.search(head))
        )
        and not _MARKETING.search(head)
    )


def is_marketing(sender: str, subject: str, text: str) -> bool:
    """A newsletter or an advert: a marketing mailbox (news@, events@, ...) whose subject and text
    name no job. A marketing word in the subject alone ("tips", "workshop") never decides."""
    names_a_job = any(
        p.search(part) for p in (ROLE_NOUN, _VENDOR_WORDS, _JOB_WORDS) for part in (subject, text)
    )
    return bool(_MARKETING_SENDER.match(sender_of(sender)[1])) and not names_a_job


def is_hotlist(msg: Message) -> bool:
    return HOTLIST.search(f"{msg.subject[:300]}\n{body_text(msg)}") is not None


def vendor_job(msg: Message) -> MailJob | None:
    """The requirement in a vendor mail, or None when the mail holds none."""
    text = body_text(msg)
    subject = msg.subject[:300]
    fields = _fields(text)
    title = next((t for t in fields.get("title", []) if _title_ok(t)), None)
    has_terms = any(f in fields for f in ("rate", "duration", "client"))
    title = title or _subject_title(subject) or (_body_title(text) if has_terms else None)
    from_subject = not (has_terms or _VENDOR_WORDS.search(text))
    if not title or (from_subject and not requirement_subject(subject)):
        return None
    if from_subject:  # the contract words are in the subject: the facts must read them too
        text = f"{clean(subject, 300)}\n\n{text}"
    first = {name: values[0] for name, values in fields.items()}
    title = clean(title, 120)
    place = _PLACE.search(subject) if from_subject else None
    location = clean(first.get("location", "") or (place[0] if place else ""), 120)
    rate = clean(first.get("rate", ""), 120)
    pay = pay_in_text(f"Rate: {rate}") if rate else None
    place_words = first.get("workplace") or location
    if from_subject and _workplace(place_words) is None and _workplace(subject):
        place_words = subject
    company = _client(first.get("client", ""))
    duration = clean(first.get("duration", ""), 60) or None
    key = requirement_key(title, company, location, pay, duration)
    job = RawJob(
        source_job_id=key,
        title=title,
        url="",
        text=text,
        locations=(location,) if location else (),
        workplace=_workplace(place_words),
        workplace_quote=clean(place_words, 120) or None,
        pay=pay,
    )
    name, email = sender_of(msg.sender)
    return MailJob(
        kind="vendor_requirement",
        source="vendor",
        job=job,
        facts=to_facts(job),
        arrived_at=arrived(msg),
        company=company,
        vendor_name=name or None,
        vendor_email=email or None,
        pay_text=rate or None,
        duration=duration,
        visa=clean(first.get("visa", ""), 200) or None,
        requirement_key=key,
        opening_keys=opening_keys(title, company, duration, text),
    )


def requirement_key(
    title: str, company: str | None, location: str, pay: Pay | None, duration: str | None
) -> str:
    """The same title, end client (or place when no client is named), rate and duration give the
    same key, however each vendor wrote them. A missed merge is better than a wrong one, so any
    other difference gives another key."""
    words = _title_words(title)
    place = (
        norm_company(company)
        if company
        else " ".join(sorted(set(norm_title(_BRACKETS.sub(" ", location)).split()) - _PLACE_NOISE))
    )
    rate = f"{_number(pay.min)}-{_number(pay.max)}/{pay.period}" if pay else ""
    parts = ["v1", " ".join(sorted(words)), place, rate, _months(duration)]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:32]


def opening_keys(
    title: str, company: str | None, duration: str | None, text: str
) -> tuple[str, ...]:
    """Keys shared by other copies of this opening, whatever rate each vendor offers: a board's
    requisition proof (a "Req ID" for the end client), and the title, end client and duration when
    the client is named and a duration in months was read (title and client alone match every
    such opening at that client). They only put copies side by side; they never merge or hide a
    job."""
    keys = sorted(proof_keys(company, "", None, text))
    months = _months(duration)
    if company and months:
        parts = ["o1", " ".join(sorted(_title_words(title))), norm_company(company), months]
        digest = hashlib.sha256("\x1f".join(parts).encode()).hexdigest()
        keys.append(f"mail {digest[:32]}")
    return tuple(keys)


def _title_words(title: str) -> set[str]:
    words = {_SAME_WORD.get(w, w) for w in norm_title(_BRACKETS.sub(" ", title)).split()}
    return words - _TITLE_NOISE


def _fields(text: str) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    for field, value in _pairs(_cells(text)):
        value = _SENTENCE_END.split(value, maxsplit=1)[0]
        value = value.lstrip(_TRIM.replace(".", "")).rstrip(_TRIM)
        if value and len(fields.setdefault(field, [])) < _MAX_VALUES:
            fields[field].append(value)
    return fields


def _cells(text: str) -> Iterator[str]:
    for line in text.splitlines():
        for cell in line.split("|"):
            yield _LEADING.sub("", cell).strip()


def _pairs(cells: Iterator[str]) -> Iterator[tuple[str, str]]:
    """(field, value) for every labelled value; a label alone takes the next cell as its value."""
    waiting: str | None = None
    for cell in cells:
        if not cell:
            continue
        if alone := _ALONE.fullmatch(cell):
            waiting = _FIELD[alone[1].casefold()]
            continue
        if dash := _DASH.match(cell):
            yield _FIELD[dash[1].casefold()], cell[dash.end() :]
            waiting = None
            continue
        marks = list(_PAIR.finditer(cell))
        if waiting and (not marks or marks[0].start() > 0):
            yield waiting, cell[: marks[0].start() if marks else len(cell)]
        waiting = None
        for i, mark in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(cell)
            value = cell[mark.end() : end]
            if value.strip(_TRIM):
                yield _FIELD[mark[1].casefold()], value
            elif i == len(marks) - 1:
                waiting = _FIELD[mark[1].casefold()]


def _title_ok(title: str) -> bool:
    title = " ".join(title.split())
    return (
        2 <= len(title) <= 120
        and len(title.split()) <= 12
        and _TITLE_CHARS.fullmatch(title) is not None
        and re.search(r"[a-z]", title, re.IGNORECASE) is not None
        and not _NOT_A_TITLE.search(title)
    )


def _subject_title(subject: str) -> str | None:
    """A title from the subject line: a short part with a role noun, cut after the last one
    ("Hiring Java Developer at Example Bank" -> "Java Developer")."""
    split = _SUBJECT_PARTS.split(_SUBJECT_PREFIX.sub("", subject))
    parts = [_LEAD_WORDS.sub("", p.strip()) for p in split]
    for part in parts:
        ends = [m.end() for m in ROLE_NOUN.finditer(part)]
        if ends and _title_ok(part[: ends[-1]]):
            return part[: ends[-1]].strip()
    if requirement_subject(subject):  # "SAP FICO - Dallas, TX (Onsite) - ABCD00123456"
        for part in parts:
            signs = (_JOB_WORDS, _CONTRACT_SIGN, _PLACE, _WORKPLACE, _MARKETING)
            if _title_ok(part) and not any(p.search(part) for p in signs):
                return part
    return None


def _body_title(text: str) -> str | None:
    """A role named in a sentence, of two words or more, cut after its last role noun."""
    for m in _BODY_ROLE.finditer(text):
        ends = [r.end() for r in ROLE_NOUN.finditer(m[1])]
        title = m[1][: ends[-1]] if ends else ""
        if len(title.split()) >= 2 and _title_ok(title):
            return title
    return None


def _client(value: str) -> str | None:
    name = clean(value, 120)
    return name if name and not _NOT_A_NAME.search(name) else None


def _workplace(value: str) -> str | None:
    text = value.casefold()
    if "hybrid" in text:
        return "hybrid"
    if re.search(r"\bon[- ]?site\b", text):
        return "onsite"
    if re.search(r"\bremote\b", text) and not re.search(r"\b(?:no|not|non)\b", text):
        return "remote"
    return None


def _number(value: Decimal | None) -> str:
    return "" if value is None else f"{value.normalize():f}"


def _months(duration: str | None) -> str:
    m = _DURATION.search(duration or "")
    if not m:
        return ""
    unit = m[2][0].casefold()
    return f"{int(m[1]) * 12}m" if unit == "y" else f"{m[1]}{unit}"
