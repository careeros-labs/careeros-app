"""CO-TLR-01 by rules, from the person's own lines: a short summary for this job. It names only the
job's required skills that the resume itself shows, cites each line that shows one, and is offered
only when it passes the case-blind check (drafting.supported_by). Truthful by construction."""

from careeros_api.matching.coverage import job_skills
from careeros_api.matching.skills import written
from careeros_api.tailor.drafting import MAX_EVIDENCE, MAX_TEXT, Edit, sections, supported_by

# The skills come first: the check refuses a capital first word the resume does not have.
TAIL = ": skills this job asks for, each shown below."


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def summary_edit(job_text: str, company: str | None, lines: list[str]) -> Edit | None:
    """An added line after the name and contact lines; None with fewer than two shown skills, no
    top part to follow, or anything the check refuses."""
    parts = sections(lines)
    top = sum(1 for part in parts if part == 0)  # the name and contact lines come first
    if top == 0:
        return None
    names: list[str] = []
    evidence: list[int] = []
    for skill in job_skills(job_text, [], company)["required"]:
        shown = next(
            (n for n in range(top + 1, len(lines) + 1) if written(skill["name"], lines[n - 1])),
            None,
        )
        if shown is None:
            continue
        if shown not in evidence and len(evidence) == MAX_EVIDENCE:
            continue
        names.append(skill["name"])
        evidence += [] if shown in evidence else [shown]
    if len(names) < 2:
        return None
    text = f"{_listed(names)}{TAIL}"
    source = "\n".join(lines[n - 1] for n in sorted(evidence))
    if len(text) > MAX_TEXT or not supported_by(text, source):
        return None
    return Edit(
        action="add",
        line_n=top,
        text=text,
        reason="A short summary for this job, from your own lines: only skills you show",
        evidence=sorted(evidence),
    )
