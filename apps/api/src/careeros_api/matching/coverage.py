"""Which skills a posting asks for, split into required and nice-to-have, and which of them the
person already has. Read-side only: nothing is stored, and no AI is used.

Skills come from the dictionary (rules/skill_synonyms.json "known") plus the person's own skills,
found with the same matcher as fit (matching/skills.py). The split follows the posting's headings
("Requirements", "Must have" vs "Nice to have", "Preferred", "Bonus"); a sentence that says "is a
plus" or "preferred" is nice-to-have wherever it stands, and a skill asked for in both parts counts
as required. Ported from careeros resume/studio.py (split_preferred, breakdown): the part before
"preferred" wording is required, and each skill keeps the posting's sentence as its quote.
"""

import re
from typing import Any

from careeros_api.matching.skills import has_skill, known_skills, same_skill

QUOTE = 120
# shortcut: only the first 30,000 characters are read (every posting seen so far is shorter);
# read in chunks if a long posting ever loses skills.
MAX_TEXT = 30_000
_NICE = re.compile(
    r"\b(?:preferred|nice[- ]to[- ]haves?|bonus(?: points)?|pluses|(?:is|are|a|big) plus"
    r"|desired|desirable|good[- ]to[- ]haves?|extra credit)\b",
    re.I,
)
_REQUIRED = re.compile(
    r"\b(?:requirements?|required|qualifications?|must[- ]haves?|what you (?:bring|need|have)"
    r"|you (?:have|bring|will need)|minimum|skills)\b",
    re.I,
)
# "Client: Databricks", "End client - Example Bank": who the work is for, not a skill.
_CLIENT = re.compile(r"\b(?:end[ -])?client\s{0,3}(?::|-|is)\s{0,3}([^.\n,;|<>]{2,60})", re.I)
# A clause ends at . ! ? or ;, so "Python required; AWS preferred." is two parts.
_SENTENCE = re.compile(r"(?:[^.!?;]|[.!?](?=\S))+[.!?;]*")
# In postings these are also plain words ("swift delivery", "a typical workday"), so only their
# own capitals count.
_CAPITALS_ONLY = ("Swift", "Spark", "Hive", "Workday", "Agile")


def split_parts(text: str) -> list[tuple[str, str]]:
    """[(part, sentence)] with part "required" or "nice"; heading lines set the part that follows
    and are left out. Text before any heading is required."""
    mode, out = "required", []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if _is_heading(line):
            mode = "nice" if _NICE.search(line) else "required"
            continue
        for m in _SENTENCE.finditer(line):
            if sentence := m.group().strip():
                out.append(("nice" if _NICE.search(sentence) else mode, sentence))
    return out


def job_skills(text: str, mine: list[str], company: str | None = None) -> dict[str, Any]:
    """{required, nice_to_have: [{name, quote, have}], summary}, in the order the posting names
    them. The employer's own name (`company`) and a client the posting names are never skills:
    "Oracle is hiring", "Client: Databricks"."""
    text = text[:MAX_TEXT]
    firms = {(company or "").casefold(), *(c.strip().casefold() for c in _CLIENT.findall(text))}
    known = [k for k in known_skills() if k.casefold() not in firms]
    own = [
        s for s in mine if s.casefold() not in firms and not any(same_skill(k, s) for k in known)
    ]
    found: dict[str, tuple[str, str]] = {}
    for part, sentence in split_parts(text):
        for name in _named(sentence, [*known, *own]):
            earlier = found.get(name)
            if earlier is None or (earlier[0] == "nice" and part == "required"):
                found[name] = (part, _quote(sentence, name))
    items = {
        part: [
            {"name": n, "quote": q, "have": any(same_skill(n, m) for m in mine)}
            for n, (p, q) in found.items()
            if p == part
        ]
        for part in ("required", "nice")
    }
    return {
        "required": items["required"],
        "nice_to_have": items["nice"],
        "summary": _summary(items["required"], items["nice"], bool(mine)),
    }


def _is_heading(line: str) -> bool:
    short = len(line) <= 60 and len(line.split()) <= 6
    if line.endswith(":"):
        return short
    return (
        short
        and not line.endswith((".", "!", "?"))
        and bool(_NICE.search(line) or _REQUIRED.fullmatch(line.strip("#*- ").rstrip(":")))
    )


def _named(sentence: str, names: list[str]) -> list[str]:
    """The names the sentence mentions, less a shorter one that only sits inside a longer one
    found there ("SQL Server" names SQL Server, not SQL too)."""
    hits = [n for n in names if _mentions(n, sentence)]
    return [n for n in hits if not _only_inside_longer(n, hits, sentence)]


def _mentions(name: str, sentence: str) -> bool:
    if name in _CAPITALS_ONLY:
        return re.search(rf"(?<![\w#+]){name}(?![\w#+])", sentence) is not None
    return has_skill(name, sentence)


def _only_inside_longer(name: str, hits: list[str], sentence: str) -> bool:
    longer = [h for h in hits if len(h) > len(name) and name.casefold() in h.casefold()]
    if not longer:
        return False
    rest = sentence
    for h in longer:
        rest = re.sub(re.escape(h), " ", rest, flags=re.I)
    return not _mentions(name, rest)


def _quote(sentence: str, name: str) -> str:
    """The sentence, or an exact window of it around the skill."""
    if len(sentence) <= QUOTE:
        return sentence
    at = max(0, sentence.casefold().find(name.casefold()))
    begin = max(0, min(at - 40, len(sentence) - QUOTE))
    return sentence[begin : begin + QUOTE].strip()


def _summary(required: list[dict[str, Any]], nice: list[dict[str, Any]], has_skills: bool) -> str:
    if not required and not nice:
        return "This posting names no skills we know yet."
    if not has_skills:
        return "Add your skills to your profile to see how you match."
    parts = []
    if required:
        parts.append(f"{sum(i['have'] for i in required)} of {len(required)} required skills")
    if nice:
        parts.append(f"{sum(i['have'] for i in nice)} of {len(nice)} nice-to-have")
    return f"You match {' and '.join(parts)}."
