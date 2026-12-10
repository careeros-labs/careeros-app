"""CO-ATS-01/02 keyword check: the job's skills against the tailored document's own text, with
synonyms (matching/skills.written). A missing skill the person has evidence for comes back when they
tailor again; one with no evidence is added only if true ("I have this", CO-ATS-04). Rules only, so
the same input gives the same result; shown as parts, label first, never "passes the ATS".

shortcut: the skill list is the job rubric's (roles/rubric.py: must / listed / nice from the
sentence's own words); switch to matching/coverage.py's heading-aware split when #87 lands.
"""

from careeros_api.matching.skills import written
from careeros_api.roles.schemas import JobPriority
from careeros_api.tailor.schemas import KeywordCheckOut, KeywordCount, KeywordItem

NOTE = (
    "A keyword check of your own file, read by rules, not AI. An employer's system may read it"
    " differently; it is never a promise that a resume gets through."
)


def check(lines: list[str], priorities: list[JobPriority]) -> KeywordCheckOut:
    text = "\n".join(lines)
    items = [
        KeywordItem(
            name=p.name,
            need=p.need,
            quote=p.quote,
            proof=p.proof,
            stories=p.stories,
            status="shown"
            if written(p.name, text)
            else "missing_with_evidence"
            if p.proof in ("proven", "mentioned")
            else "missing",
        )
        for p in priorities
        if p.kind == "skill"
    ]
    counts = {need: _count(items, need) for need in ("must", "listed", "nice")}
    base = [i for i in items if i.need != "nice"] or items
    score = round(100 * sum(i.status == "shown" for i in base) / len(base)) if base else None
    return KeywordCheckOut(
        label=_label(counts["must"], counts["listed"], score),
        coverage_score=score,
        must=counts["must"],
        listed=counts["listed"],
        nice=counts["nice"],
        items=items,
        fixes=[fix for i in items if (fix := _fix(i))],
        note=NOTE,
    )


def _count(items: list[KeywordItem], need: str) -> KeywordCount:
    mine = [i for i in items if i.need == need]
    return KeywordCount(shown=sum(i.status == "shown" for i in mine), total=len(mine))


def _label(must: KeywordCount, listed: KeywordCount, score: int | None) -> str:
    if score is None:
        return "No skills found in the posting to check"
    part = must if must.total else listed
    ratio = part.shown / part.total if part.total else score / 100
    word = "Good" if ratio >= 0.8 else "Fair" if ratio >= 0.5 else "Low"
    what = "must-haves" if must.total else "skills"
    return f"{word} · {part.shown} of {part.total} {what} shown" if part.total else word


def _fix(item: KeywordItem) -> str | None:
    if item.status == "missing_with_evidence":
        stories = f"{item.stories} {'story' if item.stories == 1 else 'stories'}"
        return f"{item.name}: you have proof ({stories}). Tailor again to show it."
    if item.status == "missing":
        return (
            f"{item.name}: not in your resume or your stories. Add it only if it is true:"
            " tap I have this."
        )
    return None
