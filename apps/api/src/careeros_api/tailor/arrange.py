"""CO-TLR-01 by rules, from the person's own lines: a short summary for this job, and moves that
put a job's best bullets first. It names only the
job's required skills that the resume itself shows, cites each line that shows one, and is offered
only when it passes the case-blind check (drafting.supported_by). Truthful by construction."""

from dataclasses import dataclass

from careeros_api.matching.coverage import job_skills
from careeros_api.matching.skills import written
from careeros_api.tailor.drafting import (
    MAX_EVIDENCE,
    MAX_TEXT,
    Edit,
    is_job_line,
    locked_lines,
    sections,
    supported_by,
)

# A line the employer reads: about the person, never about the tailoring. The skills come first,
# because the check refuses a capital first word the resume does not have.
TAIL = ", used in the roles below."


def _shows(skill: str, line: str) -> bool:
    """The line names the skill with the same case rule as the draft check (#296/#308), so
    "react to outages" is not React and "spark interest" is not Spark."""
    return written(skill, line) is not None and supported_by(skill, line)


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
            (n for n in range(top + 1, len(lines) + 1) if _shows(skill["name"], lines[n - 1])),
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


@dataclass(frozen=True)
class Move:
    """Put line `moved_from` right above line `line_n`: two bullets of one job, in its own words."""

    line_n: int
    moved_from: int
    reason: str


def move_edits(job_text: str, company: str | None, lines: list[str]) -> list[Move]:
    """Within each job, a bullet that shows more of the job's required skills moves above the
    first bullet above it that shows fewer. Job lines, headings and the top never move, and no
    bullet leaves its job. Highest first, so taking every move puts the best bullets first."""
    skills = [s["name"] for s in job_skills(job_text, [], company)["required"]]
    parts, locked = sections(lines), locked_lines(lines)
    shows = {
        n: sum(_shows(skill, lines[n - 1]) for skill in skills)
        for n in range(1, len(lines) + 1)
        if n not in locked
    }
    moves = []
    for start in sorted(set(parts)):
        if start == 0 or not is_job_line(lines[start - 1]):
            continue  # only the bullets of a job, never "Skills" or the top
        bullets = [n for n in shows if parts[n - 1] == start]
        for i, n in enumerate(bullets):
            fewer = [t for t in bullets[:i] if shows[t] < shows[n]]
            if fewer and shows[n] > 0:
                reason = f"Moves up a line that shows {shows[n]} of the skills this job asks for"
                moves.append((shows[n], n, Move(line_n=fewer[0], moved_from=n, reason=reason)))
    return [move for _, _, move in sorted(moves, key=lambda m: (-m[0], m[1]))]


def apply_moves(order: list[int], moves: list[Move]) -> list[int]:
    """The line order after these moves, in their order. A move only takes a line out and puts
    it back, so no mix of accepted moves can repeat or lose a line."""
    order = list(order)
    for move in moves:
        if move.moved_from in order and move.line_n in order and move.moved_from != move.line_n:
            order.remove(move.moved_from)
            order.insert(order.index(move.line_n), move.moved_from)
    return order
