"""Contractor fields from a resume's lines (CO-PARSE-02): per experience entry, the employer of
record, end client, vendor, implementation partner, tax type and the Environment line's tools.

Rules only (the book's P1-P6, P10, P13, research/notes/parts/profile.md section 2B), on the stored
numbered lines. Every value is copied from the line it cites, never re-typed; an unsure value
stays empty. They are drafts: the person confirms or fixes each one. An employer of record is
read only where the resume names one (a "(W2)", "(C2C)" or "(1099)" company, or "Employer:"),
never guessed from a vendor. The lines are untrusted text: only matched, never followed (P13).
"""

import re
from dataclasses import dataclass, field

from careeros_api.platform.sensitive import find as sensitive_kind
from careeros_api.tailor.consultant import TITLE
from careeros_api.tailor.drafting import BULLET, is_job_line, sections

MAX_VALUE = 200
MAX_WRAP = 3  # an Environment line may wrap onto this many more lines


@dataclass(frozen=True)
class Cited:
    value: str  # exactly as written
    line: int  # 1-based line number


@dataclass
class Engagement:
    line: int  # the line that starts the experience entry
    employer_of_record: Cited | None = None
    client: Cited | None = None
    vendor: Cited | None = None
    implementation_partner: Cited | None = None
    tax_type: Cited | None = None  # value: w2, c2c or 1099
    environment_tools: list[Cited] = field(default_factory=list)


_LABEL = re.compile(
    r"\b(?P<label>end client|client|implementation partner|prime vendor|vendor"
    r"|employer of record|employer|project|role|title|duration|location)\s*:\s*",
    re.IGNORECASE,
)
_FIELDS = {
    "end client": "client",
    "client": "client",
    "implementation partner": "implementation_partner",
    "prime vendor": "vendor",
    "vendor": "vendor",
    "employer of record": "employer_of_record",
    "employer": "employer_of_record",
}  # project, role, title, duration and location only end the value before them
_ENVIRONMENT = re.compile(
    r"^(?:environment|tools|tech(?:nology)? stack|technologies)\s*:\s*", re.IGNORECASE
)
_VIA = re.compile(r"\(\s*(?:via|through|thru)\s+(?P<vendor>[^()]+?)\s*\)", re.IGNORECASE)
_TAX = re.compile(r"\(\s*(?P<tag>w-?2|c2c|corp[- ]to[- ]corp|1099)\b[^()]*\)", re.IGNORECASE)
_TAX_TYPES = {"w2": "w2", "w-2": "w2", "c2c": "c2c", "1099": "1099"}
# What ends a value: a bar, a semicolon, a spaced slash or dash.
_END = re.compile(r"\s*(?:\||;|\s/\s|\s[-\u2013\u2014]\s)")
_SPLIT = re.compile(r"\s*(?:\||;|,|\s/\s|\s[-\u2013\u2014]\s|\s+at\s+)\s*")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_WHEN = rf"(?:{_MONTH}\s*'?\d{{2,4}}|\d{{1,2}}/\d{{4}}|(?:19|20)\d\d)"
_UNTIL = rf"(?:{_WHEN}|present|current|now|till date|to date)"
# A date at the very end of a value: a month and year, or a range. A year inside a name stays.
_DATE_TAIL = re.compile(
    rf"\s*[(,]?\s*(?:{_MONTH}\s*'?\d{{2,4}}|\d{{1,2}}/\d{{4}}|{_WHEN}\s*(?:-|\u2013|\u2014|to|until)"
    rf"\s*{_UNTIL})\s*\)?\s*$",
    re.IGNORECASE,
)
# A description written as sentences, not bullets: it ends the entry's header (81 on #201).
MAX_HEADER_WORDS = 12


def engagements(lines: list[str]) -> list[Engagement]:
    """The experience entries that name any contractor field, in resume order."""
    parts = _parts(lines)
    blocks: dict[int, list[tuple[int, str]]] = {}
    for n, (part, line) in enumerate(zip(parts, lines, strict=True), 1):
        if part:
            blocks.setdefault(part, []).append((n, line))
    out: list[Engagement] = []
    group: tuple[Cited, Cited] | None = None  # (employer of record, tax type) over its clients
    for start, block in blocks.items():
        if not any(is_job_line(line) for _, line in block[:2]):
            group = None  # a heading such as Education ends the employer's group
            continue
        found = _read(start, block)
        named = found.client or found.vendor or found.implementation_partner
        if found.tax_type and found.employer_of_record and not named:
            if not [line for n, line in block if n != start and line.strip()]:
                group = (found.employer_of_record, found.tax_type)
                continue  # only a heading over the client entries below it (P1)
            group = None  # a job with lines of its own heads no group
        elif named and group and not found.employer_of_record:
            found.employer_of_record, found.tax_type = group[0], found.tax_type or group[1]
        elif not named:
            group = None  # a job of its own ends the group above
        if named or found.employer_of_record or found.tax_type or found.environment_tools:
            out.append(found)
    return out


def _parts(lines: list[str]) -> list[int]:
    """sections(), except that an Environment line stays with the job above it: sections() reads
    a short line right above a job line as that job's employer line."""
    parts = sections(lines)
    for i in range(1, len(lines)):
        n = i + 1
        if parts[i] == n and _ENVIRONMENT.match(lines[i].strip()):
            for j in range(i + 1, len(lines)):
                if parts[j] != n:
                    break
                parts[j] = n + 1
            parts[i] = parts[i - 1]
    return parts


def _read(start: int, block: list[tuple[int, str]]) -> Engagement:
    found = Engagement(line=start)
    wrap, open_list = 0, False  # an Environment list may wrap after a trailing comma (P6)
    header = True  # contractor fields are read only from the lines above the description
    for n, raw in block:
        line = raw.strip()
        if not line or BULLET.match(line):
            wrap, header = 0, header and not line
            continue
        if env := _ENVIRONMENT.match(line):
            found.environment_tools += _tools(line[env.end() :], n)
            wrap, open_list = MAX_WRAP, line.endswith(",")
            continue
        if wrap and open_list and not is_job_line(line) and not _LABEL.search(line):
            found.environment_tools += _tools(line, n)
            wrap, open_list = wrap - 1, line.endswith(",")
            continue
        wrap = 0
        if header and n != start and _sentence(line):
            header = False
        if header:
            _labels(found, line, n)
            _inline(found, line, n)
    return found


def _sentence(line: str) -> bool:
    if _LABEL.match(line):
        return False  # "Client: Example Bank Inc." is a header line, full stop or not
    words = re.findall(r"[a-z0-9]+", line, re.IGNORECASE)
    return line.endswith(".") or (
        len(words) > MAX_HEADER_WORDS and "|" not in line and not _LABEL.search(line)
    )


def _tools(text: str, n: int) -> list[Cited]:
    tools = [t.strip().rstrip(".") for t in re.split(r"[,;]", text)]
    return [Cited(t, n) for t in tools if t and len(t) <= MAX_VALUE and sensitive_kind(t) is None]


def _labels(found: Engagement, line: str, n: int) -> None:
    marks = list(_LABEL.finditer(line))
    for i, mark in enumerate(marks):
        name = _FIELDS.get(mark.group("label").casefold())
        if name is None or getattr(found, name) is not None:
            continue
        end = marks[i + 1].start() if i + 1 < len(marks) else len(line)
        text = line[mark.end() : end]
        cut = _END.search(text)
        text = text[: cut.start()] if cut else text
        if name == "client" and (via := _VIA.search(text)):
            if found.vendor is None:
                found.vendor = _cited(via.group("vendor"), n)
            text = text[: via.start()]
        setattr(found, name, _cited(_DATE_TAIL.sub("", text), n))


def _inline(found: Engagement, line: str, n: int) -> None:
    """ "Client A Bank (via Vendor Y)" (P2) and "Example Consulting Inc (W2)" (P1, P4)."""
    if _LABEL.search(line):
        return
    if (via := _VIA.search(line)) and found.vendor is None:
        found.vendor = _cited(via.group("vendor"), n)
        if found.client is None:
            found.client = _named_before(line[: via.start()], n)
    if (tax := _TAX.search(line)) and found.tax_type is None:
        tag = re.sub(r"[\s-]to[\s-]", "2", tax.group("tag").casefold())
        found.tax_type = Cited(_TAX_TYPES.get(tag, tag), n)
        if found.employer_of_record is None:
            found.employer_of_record = _named_before(line[: tax.start()], n)


def _named_before(text: str, n: int) -> Cited | None:
    """The piece right before a bracket, unless it holds a job title (never guess which is
    which) or another bracket."""
    piece = _SPLIT.split(text.strip())[-1] if text.strip() else ""
    if not piece or "(" in piece or ")" in piece or TITLE.search(piece):
        return None
    return _cited(piece, n)


def _cited(text: str, n: int) -> Cited | None:
    value = text.strip(" \t|;,/-\u2013\u2014:")
    if not value or len(value) > MAX_VALUE or sensitive_kind(value) is not None:
        return None
    return Cited(value, n)
