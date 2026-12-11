"""Role rubric and job rubric, rules only (no AI).

Role rubric: what recruiters check for a role family, from a fixed list per family
(rules/role_rubrics.json). Job rubric: what one posting asks for (skills, years, domain, work
authorization, and hidden priorities behind phrases such as "production support"), read from its
own text and stored facts, each with the posting's words. Both carry the person's proof from the
evidence bank, so a priority reads "Kafka: must-have, proven by 2 stories"."""

import json
import re
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.schemas import EvidenceOut, ProofLevel
from careeros_api.evidence.service import list_evidence, proof_for, skill_names
from careeros_api.identity import Principal
from careeros_api.jobs.repo import get_job
from careeros_api.jobs.text import SENTENCES, any_phrase, clip
from careeros_api.matching.skills import known_skills, synonyms, written
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.profile import default_preferences
from careeros_api.profile.service import export_engagements
from careeros_api.roles.schemas import (
    JobPriority,
    JobRubricOut,
    Need,
    PriorityKind,
    RolePriority,
    RoleRubricOut,
)
from careeros_api.skill_plans.service import key_of, plans_by_key

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "role_rubrics.json"
Prove = Callable[[list[str]], tuple[ProofLevel, int]]
# shortcut: only the first 30,000 characters are read; read in chunks if a long posting loses
# skills.
MAX_TEXT = 30_000
MAX_SKILLS = 20
MAX_YEARS = 3
NOTE = (
    "Read by rules from the posting's own words, not by AI. The role list is a fixed starting"
    " list, not yet counted from real postings. Work status lines are general information,"
    " not legal advice."
)
# shortcut: must or nice comes from the sentence's own words only, so a list under a "Nice to
# have:" heading reads as "listed"; switch to matching/coverage.py's heading-aware split (and its
# skill dictionary) once it is on main.
_NICE = re.compile(
    r"\b(?:preferred|nice[- ]to[- ]haves?|(?:is|are|a|big) plus|bonus|desired|desirable)\b",
    re.IGNORECASE,
)
_MUST = re.compile(r"\b(?:required|requires?|must|minimum|mandatory)\b", re.IGNORECASE)
_YEARS = re.compile(
    r"\b\d{1,2}\s*\+?\s*(?:(?:-|\u2013|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b", re.IGNORECASE
)
_EXPERIENCE = re.compile(r"\bexperience\b", re.IGNORECASE)
# Asked first: "We are looking for someone with 5+ years" is about the reader despite "we".
_ABOUT_YOU = re.compile(
    r"\b(?:you|your|someone|looking for|we're looking|hiring|seeking|join|candidates?|required"
    r"|requires?|minimum|must|preferred|plus|ideally)\b",
    re.IGNORECASE,
)
_ABOUT_COMPANY = re.compile(
    r"\b(?:company has|serving|served|founded|we have|we've|our team has)\b", re.IGNORECASE
)
# A requirements bullet: "- 5+ years of ...", "Experience in ...".
_STARTS_WITH_ASK = re.compile(r"[\s\-*•·]*(?:\d|experience\b)", re.IGNORECASE)
_WORK_AUTHORIZATION: dict[tuple[str, str], tuple[str, Need]] = {
    ("citizenship", "usc"): ("US citizens only", "must"),
    ("citizenship", "usc_gc"): ("US citizens or green card holders only", "must"),
    ("citizenship", "us_person"): ("US persons only", "must"),
    ("sponsorship", "not_offered"): ("No visa sponsorship", "must"),
    ("sponsorship", "unclear"): ("Visa sponsorship unclear", "listed"),
    ("clearance", "required"): ("Security clearance", "must"),
    ("clearance", "preferred"): ("Security clearance", "nice"),
    ("export_control", "mentioned"): ("Export control rules", "must"),
}
_NEED_ORDER = {"must": 0, "listed": 1, "nice": 2}


@cache
def rules() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RULES_FILE.read_text())
    return data


@cache
def _pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    return any_phrase(list(words))


@cache
def _all_words() -> tuple[str, ...]:
    """Every family's words, once: the skills a posting is searched for."""
    words = (w for f in rules()["families"].values() for p in f["priorities"] for w in p["words"])
    return tuple(dict.fromkeys(words))


def role_family(title: str) -> str | None:
    """The first family whose titles the title names."""
    families = rules()["families"].items()
    return next((k for k, f in families if _pattern(tuple(f["titles"])).search(title)), None)


def role_for(titles: list[str], job_title: str) -> tuple[str, str | None] | None:
    """(family, the target title it came from): the person's target that fits this job, else
    their first target we have a list for, else the job's own title (no target title)."""
    mine = [(family, t) for t in titles if (family := role_family(t))]
    job = role_family(job_title)
    fits = [m for m in mine if m[0] == job]
    if fits or mine:
        return (fits or mine)[0]
    return (job, None) if job else None


def role_rubric(family: str, target: str | None, prove: Prove) -> RoleRubricOut:
    rules_for = rules()["families"][family]
    priorities = []
    for p in rules_for["priorities"]:
        level, stories = prove(p["words"])
        priorities.append(
            RolePriority(
                name=p["name"],
                weight=p["weight"],
                why=p["why"],
                good_proof=p["good_proof"],
                proof=level,
                stories=stories,
            )
        )
    return RoleRubricOut(role=rules_for["name"], target_title=target, priorities=priorities)


def job_priorities(
    text: str, facts: dict[str, Any], mine: list[str], prove: Prove
) -> list[JobPriority]:
    """Work authorization first (it can block), then must, listed and nice; `mine` = the
    person's own skill names, looked for next to every family's words."""
    sentences = [s.strip() for s in SENTENCES.split(text[:MAX_TEXT]) if s.strip()]
    found = (
        _skills(sentences, [*mine, *_all_words()], prove)
        + _years(sentences)
        + _domains(sentences, prove)
        + _hidden(sentences, prove)
    )
    found.sort(key=lambda p: _NEED_ORDER[p.need])
    return _work_authorization(facts) + found


def _need(sentence: str) -> Need:
    if _NICE.search(sentence):
        return "nice"
    return "must" if _MUST.search(sentence) else "listed"


def _item(
    kind: PriorityKind,
    name: str,
    sentence: str,
    m: re.Match[str] | None,
    proof: tuple[ProofLevel, int] | None,
    why: str | None = None,
) -> JobPriority:
    level, stories = proof or (None, 0)
    return JobPriority(
        kind=kind,
        name=name,
        need=_need(sentence),
        quote=clip(sentence, m),
        why=why,
        proof=level,
        stories=stories,
    )


def _key(name: str) -> str:
    """One key per skill, so Postgres and PostgreSQL count once."""
    plain = " ".join(name.casefold().split())
    return next((group[0] for group in synonyms()["same"] if plain in group), plain)


def _says(name: str, sentence: str) -> str | None:
    if name in rules()["exact_case"]:  # "excel at", "spark joy" are not skills
        pattern = rf"(?<![\w#+]){re.escape(name)}(?![\w#+])"
        found = next((m for m in re.finditer(pattern, sentence) if _tool_here(sentence, m)), None)
        return found.group(0) if found else None
    return written(name, sentence)


def _tool_here(sentence: str, m: re.Match[str]) -> bool:
    """First in a sentence a capital proves nothing: "Excel in", "Express interest" are verbs."""
    if sentence[: m.start()].strip(" -*•·\t"):
        return True
    after = sentence[m.end() :].split(maxsplit=1)
    return not after or after[0].casefold() not in rules()["exact_case_first_not_before"]


def _for_candidate(sentence: str) -> bool:
    """Years and domains are asked of the reader only in a sentence about them, never in one
    about the company ("our company has 20 years of experience serving healthcare clients")."""
    if _ABOUT_YOU.search(sentence):
        return True
    return not _ABOUT_COMPANY.search(sentence) and bool(_STARTS_WITH_ASK.match(sentence))


def _skills(sentences: list[str], names: list[str], prove: Prove) -> list[JobPriority]:
    seen: set[str] = set()
    out: list[JobPriority] = []
    for sentence in sentences:
        hits = [(name, said) for name in names if (said := _says(name, sentence))]
        hits.sort(key=lambda hit: sentence.find(hit[1]))  # in the posting's order
        for name, said in hits:
            if {_key(name), _key(said)} & seen:
                continue
            seen |= {_key(name), _key(said)}
            m = re.search(re.escape(said), sentence)
            out.append(_item("skill", name, sentence, m, prove([name])))
            if len(out) == MAX_SKILLS:
                return out
    return out


def _years(sentences: list[str]) -> list[JobPriority]:
    """ "5+ years of experience"; a number of years with no word about experience (a company's
    age, a contract's length) is left out."""
    out: dict[str, JobPriority] = {}
    for sentence in sentences:
        if _EXPERIENCE.search(sentence) and _for_candidate(sentence):
            for m in _YEARS.finditer(sentence):
                name = " ".join(m.group().split())
                out.setdefault(name.casefold(), _item("years", name, sentence, m, None))
    return list(out.values())[:MAX_YEARS]


def _domains(sentences: list[str], prove: Prove) -> list[JobPriority]:
    """Only where the sentence asks for experience or knowledge: "healthcare benefits" is not
    a domain."""
    names = {d.casefold(): d for d in rules()["domains"]}
    domains, context = _pattern(tuple(names.values())), _pattern(tuple(rules()["domain_context"]))
    out: dict[str, JobPriority] = {}
    for sentence in sentences:
        if context.search(sentence) and _for_candidate(sentence):
            for m in domains.finditer(sentence):
                name = names[" ".join(m.group().casefold().split())]
                if name not in out:
                    out[name] = _item("domain", name, sentence, m, prove([name]))
    return list(out.values())


def _hidden(sentences: list[str], prove: Prove) -> list[JobPriority]:
    out = []
    for rule in rules()["hidden"]:
        pattern = _pattern(tuple(rule["phrases"]))
        for sentence in sentences:
            if m := pattern.search(sentence):
                proof = prove(rule["words"])
                out.append(_item("hidden", rule["name"], sentence, m, proof, rule["why"]))
                break
    return out


def _work_authorization(facts: dict[str, Any]) -> list[JobPriority]:
    """From the stored facts, which already quote the posting; never proven by stories."""
    out = []
    for key in ("citizenship", "sponsorship", "clearance", "export_control"):
        fact = facts.get(key)
        if not isinstance(fact, dict) or not fact.get("quote"):
            continue
        if found := _WORK_AUTHORIZATION.get((key, str(fact.get("value")))):
            name, need = found
            out.append(
                JobPriority(
                    kind="work_authorization",
                    name=name,
                    need=need,
                    quote=fact["quote"],
                    why=None,
                    proof=None,
                    stories=0,
                )
            )
    return out


# A related but different tool: "React Native" is not React.
_NOT_SAME = re.compile(r"\breact native\b", re.IGNORECASE)


def resume_tools(entries: list[dict[str, Any]]) -> dict[str, int]:
    """CO-PARSE-05: the known skills named on confirmed entries' Environment lines -> the line of
    the first entry naming each. Only names the skill dictionary knows: "fast-paced" is no tool."""
    out: dict[str, int] = {}
    for entry in sorted(entries, key=lambda e: int(e["line"])):
        for tool in entry.get("environment_tools") or []:
            for skill in known_skills():
                if written(skill, tool) and not _NOT_SAME.search(tool):
                    out.setdefault(_key(skill), int(entry["line"]))
    return out


def with_resume_tools(priorities: list[JobPriority], tools: dict[str, int]) -> list[JobPriority]:
    """A skill not proven by a story, but on the resume, is mentioned there, with its line."""
    return [
        p.model_copy(
            update={"proof": "mentioned", "proof_note": f"mentioned on your resume (line {line})"}
        )
        if p.kind == "skill"
        and p.proof in ("none", "mentioned")
        and (line := tools.get(_key(p.name)))
        else p
        for p in priorities
    ]


def _build(
    row: dict[str, Any],
    titles: list[str],
    mine: list[str],
    items: list[EvidenceOut],
    entries: list[dict[str, Any]] | None = None,
) -> JobRubricOut:
    def prove(words: list[str]) -> tuple[ProofLevel, int]:
        return proof_for(words, items, mine)

    role = role_for(titles, row["title"])
    known = skill_names(mine, items)
    return JobRubricOut(
        role=role_rubric(*role, prove) if role else None,
        priorities=with_resume_tools(
            job_priorities(row["raw_text"] or "", row["facts"] or {}, known, prove),
            resume_tools(entries or []),
        ),
        note=NOTE,
    )


async def job_rubric(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, job_id: UUID
) -> JobRubricOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await get_job(conn, job_id)
        prefs = await default_preferences(conn, kek, who.workspace_id) if row else None
    if row is None:
        raise NotFoundError
    bank = await list_evidence(pool, kek, who)
    prefs = prefs or {}
    mine = [s for s in prefs.get("skills") or [] if isinstance(s, str)]
    titles = [t for t in prefs.get("titles") or [] if isinstance(t, str)]
    entries = await export_engagements(pool, kek, who)
    plans = await plans_by_key(pool, who)
    # Pure CPU (the resume tools too): off the event loop, so other requests keep moving.
    out = await anyio.to_thread.run_sync(_build, row, titles, mine, bank.items, entries)
    for p in out.priorities:
        p.skill_plan = plans.get(key_of(p.name))
    return out
