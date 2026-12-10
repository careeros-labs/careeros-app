"""The consultant layout vendors expect: each job as "Client | Role | Dates", then its
lines, then an "Environment:" line of the tools those lines name, and a work-authorization line
under the contact details. Code only, and only words already in the resume: a job line that
cannot be split for sure stays exactly as written, and a tool goes in only as its own job's lines
write it.
"""

import json
import re
from collections.abc import Mapping

from careeros_api.jobs.requisitions import COMPANY_SUFFIXES
from careeros_api.matching.skills import synonyms, written
from careeros_api.tailor import wording
from careeros_api.tailor.drafting import is_job_line, role_lines, sections

# Adapted from the old CareerOS careeros/resume/onboarding.py (TITLE_WORDS).
TITLE = re.compile(
    r"\b(?:engineer|developer|manager|analyst|intern|lead|scientist|designer|consultant"
    r"|architect|specialist|administrator|director|associate|assistant|officer|programmer"
    r"|technician|coordinator|head)\b",
    re.IGNORECASE,
)
_COMPANY_WORDS = COMPANY_SUFFIXES | {
    *("bank", "group", "partners", "holdings", "technologies", "solutions", "systems"),
    *("services", "consulting"),
}
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_WHEN = rf"(?:{_MONTH}\s*'?(?:19|20)?\d\d|\d{{1,2}}/(?:19|20)\d\d|(?:19|20)\d\d)"
_END = rf"(?:{_WHEN}|present|current|now|till date|to date|today)"
# A date or a date range, with the brackets around it if any: "(Jun 2023 - Present)".
_DATES = re.compile(
    rf"\(?(?<![\w/])(?P<when>{_WHEN}(?:\s*(?:-|\u2013|\u2014|to|until)\s*{_END})?)(?![\w/])\)?",
    re.IGNORECASE,
)
_SPLIT = re.compile(r"\s*[|,]\s*|\s+[-\u2013\u2014]\s+|\s+at\s+")

# Tool names the app knows, besides the person's own skills.
KNOWN_SKILLS = (
    *(group[0] for group in synonyms()["same"]),
    *(tool for tools in synonyms()["implied_by"].values() for tool in tools),
    *json.loads(wording.RULES_FILE.read_text())["both_ways"],
)


def layout(
    lines: list[str],
    skills: list[str],
    work_status: str | None,
    clients: Mapping[str, str] | None = None,
) -> list[tuple[str, bool]]:
    """(text, bold) paragraphs. `work_status` is the plain label the person saved with their OK,
    or None for no line. `clients`: the client the person confirmed for a job (CO-PARSE-02), by
    the job's first line exactly as written."""
    parts = sections(lines)
    top = parts.count(0)  # the name and contact details: they stay in the body, never a header
    out = [(line, False) for line in lines[:top]]
    if work_status:
        out.append((f"Work authorization: {work_status}", False))
    groups: dict[int, list[str]] = {}
    for part, line in zip(parts[top:], lines[top:], strict=True):
        groups.setdefault(part, []).append(line)
    for start, part_lines in groups.items():
        role = len(role_lines(lines, start))
        head, rest = part_lines[:role], part_lines[role:]
        if not any(map(is_job_line, head)):
            out += [(line, False) for line in part_lines]
            continue
        joined = heading(head, (clients or {}).get(head[0].strip()))
        out += [(joined, True)] if joined else [(line, True) for line in head]
        out += [(line, False) for line in rest]
        tools = environment("\n".join(rest), skills)
        if tools and not any(line.strip().lower().startswith("environment") for line in rest):
            out.append((f"Environment: {', '.join(tools)}", False))
    return out


def heading(role: list[str], client: str | None = None) -> str | None:
    """The "Client | Role | Dates" heading from a job's own lines; None unless there is exactly
    one date and exactly two other pieces, one of them a job title. With the client the person
    confirmed, that piece is the client and the other must name a role; a confirmed client the
    lines do not write gives None."""
    text = " | ".join(line.strip() for line in role)
    dates = list(_DATES.finditer(text))
    if len(dates) != 1:
        return None
    rest = text[: dates[0].start()] + " | " + text[dates[0].end() :]
    pieces = [p for p in (piece.strip() for piece in _SPLIT.split(rest)) if p]
    if client is not None:
        named = [p for p in pieces if p.casefold() == client.strip().casefold()]
        if len(pieces) != 2 or len(named) != 1:
            return None
        other = next(p for p in pieces if p is not named[0])
        return f"{named[0]} | {other} | {dates[0].group('when')}" if TITLE.search(other) else None
    titles = [p for p in pieces if TITLE.search(p)]
    if len(pieces) != 2 or len(titles) != 1 or _names_a_company(titles[0]):
        return None
    client = next(p for p in pieces if p != titles[0])
    return f"{client} | {titles[0]} | {dates[0].group('when')}"


def environment(text: str, skills: list[str]) -> list[str]:
    """The tools `text` names, as written there, in the order it names them."""
    found: dict[str, str] = {}
    for skill in skills:
        word = written(skill, text)
        # All lowercase is an everyday word more often than a tool ("react to", "containers").
        if word and word != word.lower():
            found.setdefault(word.casefold(), word)
    return sorted(found.values(), key=text.find)


def _names_a_company(piece: str) -> bool:
    """A company word not right before a title word: "Assistant Bank" and "Lead Partners LLC"
    name a company, "Systems Engineer" and "Solutions Architect" are titles."""
    words = re.sub(r"[^a-z0-9 ]+", " ", piece.casefold().replace(".", "")).split()
    return any(
        w in _COMPANY_WORDS and not (i + 1 < len(words) and TITLE.fullmatch(words[i + 1]))
        for i, w in enumerate(words)
    )
