"""LinkedIn vs resume, by rules only: no AI, nothing stored. Ported from careeros
resume/onboarding.py (DATES, employer, _when, role_details, linkedin_check), with the person's
facts read from the dated lines of their resume's Experience section instead of saved facts.
Advice only: it changes nothing."""

import re
from datetime import date
from typing import Any

from careeros_api.matching.skills import exact_word, mentions

EXPERIENCE = {
    "experience", "work experience", "professional experience", "relevant experience",
    "employment", "employment history", "work history", "career history",
}  # fmt: skip
OTHER = {
    "education", "skills", "technical skills", "core skills", "summary", "professional summary",
    "profile", "objective", "certifications", "certificates", "awards", "publications",
    "languages", "interests", "references", "contact", "volunteering", "about", "projects",
}  # fmt: skip
BULLETS = "•-*▪◦·‣\u2013●○■"  # \u2013: the en dash some resumes use as a bullet
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+"
_SIDE = rf"(?:{MONTH}|\d{{1,2}}/)?\d{{4}}"
# The two sides are named, so they are read from the one match; PDF text often drops the spaces
# ("2019to2021", "Jan 2020to Present").
DATES = re.compile(
    rf"(?P<start>{_SIDE})\s*(?:-|\u2013|—|to)\s*(?P<end>{_SIDE}|present|current|now)", re.I
)
TITLE_WORDS = re.compile(
    r"\b(?:engineer|developer|manager|analyst|intern|lead|scientist|designer|consultant|architect"
    r"|specialist|administrator|director|associate|assistant|officer|programmer|technician"
    r"|coordinator|head)\b",
    re.I,
)
_SPLIT = re.compile(r"\s+at\s+|[,|•·—\u2013@]|\s-\s")
MONTH_NUM = {
    m: i
    for i, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}


def _named(skill: str, text: str) -> bool:
    # As fit does: short names (Go, R) only with their own capitals.
    skill = skill.strip()
    return exact_word(skill, text) if len(skill) <= 2 else mentions(skill, text)


def norm(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text).casefold().strip()


def _parts(line: str) -> list[str]:
    return [p.strip() for p in _SPLIT.split(DATES.sub(" ", line)) if p.strip()]


def employer(role: str) -> str:
    """The first part of a role line that is not a job title:
    'Software Engineer, Acme Corp | 2020 - 2023' -> 'Acme Corp'."""
    return next((p for p in _parts(role) if not TITLE_WORDS.search(p)), "")


def _when(side: str) -> str:
    """'Jan 2020' -> '2020-01', '01/2020' -> '2020-01', '2020' -> '2020', 'Present' -> 'present'."""
    side = side.strip().rstrip(".").casefold()
    if side in ("present", "current", "now"):
        return "present"
    m = re.fullmatch(r"(?:([a-z]{3})[a-z]*\.?\s+|(\d{1,2})/)?(\d{4})", side)
    if not m:
        return ""
    month = MONTH_NUM.get(m.group(1) or "") or (int(m.group(2)) if m.group(2) else 0)
    return f"{m.group(3)}-{month:02}" if 1 <= month <= 12 else m.group(3)


def _later(a: str, b: str) -> bool:
    """'2021-03' after '2020'? A year alone is compared by its year only ('2020' vs '2020-05')."""
    n = min(len(a), len(b))
    return a[:n] > b[:n]


def role_details(line: str, today: date) -> dict[str, str]:
    """{employer, role, start, end} with only what the line says. Dates in the future, or an end
    before the start, are dropped (the names stay)."""
    found = {
        "employer": employer(line),
        "role": next((p for p in _parts(line) if TITLE_WORDS.search(p)), ""),
    }
    if dates := DATES.search(line):
        found |= {"start": _when(dates["start"]), "end": _when(dates["end"])}
    now = f"{today:%Y-%m}"
    start, end = found.get("start", ""), found.get("end", "")
    if _later(start, now) or (
        end not in ("", "present") and (_later(end, now) or (start and _later(start, end)))
    ):
        found.pop("start", None)
        found.pop("end", None)
    return {k: v[:120] for k, v in found.items() if v}


def resume_roles(text: str, today: date) -> list[dict[str, str]]:
    """Dated, non-bullet lines in the Experience section; without such a heading, dated lines
    outside Education and the other known sections."""
    section: str | None = None
    inside, loose = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        head = line.rstrip(":").strip().casefold()
        if len(line) <= 40 and (head in EXPERIENCE or head in OTHER):
            section = "experience" if head in EXPERIENCE else head
            continue
        if line[0] in BULLETS or not DATES.search(line):
            continue
        if section == "experience":
            inside.append(line)
        elif section is None:
            loose.append(line)
    roles = [role_details(line, today) for line in (inside or loose)]
    return [r for r in roles if r.get("employer")]


def linkedin_roles(text: str, today: date) -> list[dict[str, str]]:
    """A date line with no title and employer on it takes the two lines above it (the LinkedIn
    layout: company, title, dates)."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    roles = []
    for i, line in enumerate(lines):
        if dates := DATES.search(line):
            own = DATES.sub(" ", line)
            head = (
                line
                if employer(line) and TITLE_WORDS.search(own)
                else ", ".join(lines[max(0, i - 2) : i]) + " | " + dates[0]
            )
            roles.append(role_details(head, today))
    return [r for r in roles if r.get("employer")]


def _agree(key: str, ours: str, theirs: str) -> bool:
    if key == "role":
        return ours.casefold() == theirs.casefold()
    # A year alone ("2020") agrees with a month in that year ("2020-01").
    return ours.startswith(theirs) or theirs.startswith(ours)


def compare(linkedin: str, resume: str, skills: list[str], today: date) -> list[str]:
    """Plain mismatch sentences. With no readable LinkedIn roles there is no comparison (never
    "every job is missing")."""
    theirs = linkedin_roles(linkedin, today)
    if not theirs:
        return []
    mine: dict[str, list[dict[str, Any]]] = {}
    for role in resume_roles(resume, today):
        mine.setdefault(norm(role["employer"]), []).append(role)
    out = []
    for r in theirs:
        have = mine.get(norm(r["employer"]))
        if not have:
            out.append(f"LinkedIn lists {r['employer']}; your resume does not name it.")
            continue
        for key, label in (("role", "title"), ("start", "start date"), ("end", "end date")):
            ours = sorted({f[key] for f in have if f.get(key)})
            value = r.get(key, "")
            if value and ours and not any(_agree(key, o, value) for o in ours):
                says = ", ".join(ours)
                out.append(
                    f"{r['employer']}: LinkedIn {label} is {value}; your resume says {says}."
                )
    seen = {norm(r["employer"]) for r in theirs}
    out += [
        f"{group[0]['employer']} is on your resume but not on LinkedIn."
        for k, group in mine.items()
        if k not in seen
    ]
    missing = [s for s in skills if s.strip() and not _named(s, linkedin)]
    if missing:
        them = "it" if len(missing) == 1 else "them"
        out.append(f"Your profile lists {', '.join(missing)}; LinkedIn does not mention {them}.")
    return list(dict.fromkeys(out))
