"""The states of an apply run and the moves between them. Pure code."""

from typing import Literal

RunState = Literal["queued", "filling", "needs_person", "submitted", "failed", "cancelled"]
STATES: tuple[RunState, ...] = (
    "queued",
    "filling",
    "needs_person",
    "submitted",
    "failed",
    "cancelled",
)
TERMINAL: frozenset[RunState] = frozenset({"submitted", "failed", "cancelled"})
OPEN: tuple[RunState, ...] = ("queued", "filling", "needs_person")

_MOVES: dict[RunState, frozenset[RunState]] = {
    "queued": frozenset({"filling", "needs_person", "failed", "cancelled"}),
    "filling": frozenset({"needs_person", "submitted", "failed", "cancelled"}),
    "needs_person": frozenset({"filling", "submitted", "failed", "cancelled"}),
}

# The one reason a run waits today: no driver fills or sends anything.
NEEDS_PERSON_REASON = "The browser helper fills the form; you press Submit."


def can_move(old: RunState, new: RunState) -> bool:
    return new in _MOVES.get(old, frozenset())
