"""Reads the LCA disclosure files of one fiscal year (dol.gov/agencies/eta/foreign-labor/
performance) into yearly counts per employer. Each file holds one quarter's decisions, one row
per case; a case decided again in a later quarter counts once, with its latest decision. Only the
columns below are read; the rest (contact people, emails, lawyers) never leave the files."""

from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, NamedTuple

import openpyxl

from careeros_api.jobs.requisitions import norm_company

NEEDED = (
    "CASE_NUMBER",
    "CASE_STATUS",
    "DECISION_DATE",
    "VISA_CLASS",
    "JOB_TITLE",
    "NEW_EMPLOYMENT",
    "EMPLOYER_NAME",
    "WORKSITE_STATE",
)
STATUS = {
    "certified": "certified",
    "certified - withdrawn": "certified_withdrawn",
    "withdrawn": "withdrawn",
    "denied": "denied",
}
TOP = 5


class Case(NamedTuple):
    decided: date
    status: str | None
    employer: str
    title: str
    state: str
    new_employment: int


def _day(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.min


def _count(value: Any) -> int:
    try:
        return max(0, int(float(value or 0)))
    except ValueError, OverflowError:  # "abc", or "1e400" which is infinite
        return 0


# Endings norm_company leaves, once dots are gone: "L.L.C." reads "l l c".
_MORE_ENDINGS = (" p l l c", " l l c", " l l p", " pllc", " llp")  # longest first


def name_key(name: str | None) -> str:
    """The employer as one key across spellings: "The Zq Group, L.L.C." = "ZQ GROUP LLP"."""
    key = norm_company(name).removeprefix("the ")
    while ending := next((e for e in _MORE_ENDINGS if key.endswith(e)), None):
        key = norm_company(key.removesuffix(ending))
    return key[:200]


def _fiscal_year(day: date) -> int:
    """US federal fiscal years start on 1 October: 1 Oct 2024 is in FY2025."""
    return day.year + 1 if day.month >= 10 else day.year


def _text(value: Any) -> str:
    return str(value or "").strip()


def _cases(paths: list[Path], fiscal_year: int) -> dict[str, Case]:
    """Every H-1B case in the files, each with its latest decision. A file with a decision
    outside the fiscal year is refused: it is the wrong file.
    shortcut: holds one year's cases (about 600k) in memory; stream by quarter if that grows."""
    cases: dict[str, Case] = {}
    for path in paths:
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            rows = book.worksheets[0].iter_rows(values_only=True)
            header = [_text(h).upper() for h in next(rows, ())]
            if missing := [c for c in NEEDED if c not in header]:
                raise ValueError(f"{path.name} is not an LCA file: missing {', '.join(missing)}")
            at = {c: header.index(c) for c in NEEDED}
            for row in rows:
                number = _text(row[at["CASE_NUMBER"]])
                if not number or _text(row[at["VISA_CLASS"]]).upper() != "H-1B":
                    continue
                case = Case(
                    _day(row[at["DECISION_DATE"]]),
                    STATUS.get(_text(row[at["CASE_STATUS"]]).casefold()),
                    _text(row[at["EMPLOYER_NAME"]])[:300],
                    _text(row[at["JOB_TITLE"]]),
                    _text(row[at["WORKSITE_STATE"]]),
                    _count(row[at["NEW_EMPLOYMENT"]]),
                )
                if case.decided != date.min and _fiscal_year(case.decided) != fiscal_year:
                    raise ValueError(
                        f"{path.name} has a decision on {case.decided}, outside FY{fiscal_year}"
                    )
                if number not in cases or case.decided >= cases[number].decided:
                    cases[number] = case
        finally:
            book.close()
    return cases


def _top(counts: Counter[str], shown: dict[str, Counter[str]]) -> list[list[Any]]:
    """The most frequent, then by name; each shown in its most common spelling."""
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], shown[kv[0]].most_common(1)[0][0]))
    return [[shown[key].most_common(1)[0][0], n] for key, n in ranked[:TOP]]


def aggregate(paths: list[Path], fiscal_year: int) -> list[dict[str, Any]]:
    """One dict per employer with H-1B filings in the year's files, ready to store."""
    cases = _cases(paths, fiscal_year)
    found: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "names": Counter(),
            "filings": 0,
            **dict.fromkeys(STATUS.values(), 0),
            "new_employment": 0,
            "titles": Counter(),
            "title_forms": defaultdict(Counter),
            "states": Counter(),
            "state_forms": defaultdict(Counter),
        }
    )
    for case in cases.values():
        key = name_key(case.employer)
        if not key:
            continue
        e = found[key]
        e["names"][case.employer] += 1
        e["filings"] += 1
        if case.status:
            e[case.status] += 1
        if case.status == "certified":
            e["new_employment"] += case.new_employment
        for text, counts, forms in (
            (case.title, "titles", "title_forms"),
            (case.state, "states", "state_forms"),
        ):
            if text:
                e[counts][text.casefold()] += 1
                e[forms][text.casefold()][text] += 1
    as_of = max((c.decided for c in cases.values()), default=date.min)
    source = ", ".join(p.name for p in paths)[:200]
    return [
        {
            "name_key": key,
            "fiscal_year": fiscal_year,
            "legal_name": e["names"].most_common(1)[0][0],
            "filings": e["filings"],
            **{s: e[s] for s in STATUS.values()},
            "new_employment": e["new_employment"],
            "top_titles": _top(e["titles"], e["title_forms"]),
            "states": _top(e["states"], e["state_forms"]),
            "source_file": source,
            "as_of": as_of,
        }
        for key, e in found.items()
    ]
