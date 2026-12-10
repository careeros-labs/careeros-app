"""Does a job's text name a skill? Also by the skill's other names (Postgres = PostgreSQL) and,
one way only, by a tool that implies it (Terraform is infrastructure as code, not the reverse).
Names match as whole words, so Java never matches JavaScript and C never matches C#."""

# Adapted from Job Hunter resume.py: skill synonyms and one-way implied skills.
import json
import re
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "skill_synonyms.json"
_JOINED = r"[\w&+#-]"


@cache  # the shipped file only, never per-user words, so one copy per process is safe
def synonyms() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RULES_FILE.read_text())
    return data


def known_skills() -> list[str]:
    """The skills dictionary a posting is read for, written the way people write them."""
    known: list[str] = synonyms()["known"]
    return known


def has_skill(skill: str, text: str) -> bool:
    """Short skills (Go, R, C) need their own capitals and a whole word (exact_word). Longer
    skills match as whole words in any case, also by their other names (Postgres = PostgreSQL)."""
    if len(skill.strip()) <= 2:
        return exact_word(skill.strip(), text)
    return mentions(skill, text)


def mentions(skill: str, text: str) -> bool:
    return written(skill, text) is not None


def written(skill: str, text: str, first_ok: bool = False) -> str | None:
    """The words in `text` that name the skill, as written there ("Postgres" for PostgreSQL).
    first_ok: a resume's skill lines start with "Go, Python"; a posting's "Go" there is the verb."""
    exact, other = _patterns(skill)
    found = other.search(text)
    if found:
        return found.group(0)
    return next((w for w in exact if exact_word(w, text, first_ok)), None)


def exact_word(word: str, text: str, first_ok: bool = False) -> bool:
    """Short skills (Go, R, C) must appear with their own capitals as a whole word, never inside
    "R&D", "C-level" or "C++", and never first in a sentence or line, where "Go" is the verb."""
    pattern = rf"(?<!{_JOINED}){re.escape(word)}(?!{_JOINED})"
    return any(
        first_ok or not _starts_sentence(text, m.start()) for m in re.finditer(pattern, text)
    )


def _starts_sentence(text: str, at: int) -> bool:
    # Walks back over spaces only (never the whole text before), so long text stays linear.
    while at and text[at - 1].isspace():
        at -= 1
        if text[at] == "\n":
            return True
    return at == 0 or text[at - 1] in ".!?"


def same_skill(skill: str, mine: str) -> bool:
    """One way only: `mine` is the skill, another name of it, or a tool that implies it (Terraform
    counts for infrastructure as code). React Native is not React, and SQL is not SQL Server."""
    return " ".join(mine.casefold().split()) in _names(skill)


@lru_cache(maxsize=1024)  # skills are the user's own words, so this cache stays bounded
def _names(skill: str) -> frozenset[str]:
    data = synonyms()
    name = " ".join(skill.casefold().split())
    names: set[str] = {name}.union(*(group for group in data["same"] if name in group))
    names |= {tool for n in list(names) for tool in data["implied_by"].get(n, ())}
    return frozenset(names)


@lru_cache(maxsize=1024)  # skills are the user's own words, so this cache stays bounded
def _patterns(skill: str) -> tuple[tuple[str, ...], re.Pattern[str]]:
    """-> (names that need their exact capitals, one case-blind pattern for every other name)."""
    data = synonyms()
    name = " ".join(skill.casefold().split())
    names = set(_names(skill))
    cased = {w.casefold(): w for w in data["exact_case"]}
    if len(name) <= 2 and name not in cased:
        cased[name] = skill.strip()
    exact = tuple(cased[n] for n in sorted(names) if n in cased)
    rest = sorted(names - cased.keys(), key=len, reverse=True)
    words = "|".join(r"\s+".join(map(re.escape, n.split())) for n in rest) or "(?!)"
    never = "".join("|" + re.escape(n) for n in data["never_before"])  # TS/SCI is a clearance
    return exact, re.compile(rf"(?<![\w#+])(?:{words})(?![\w#+]{never})", re.IGNORECASE)
