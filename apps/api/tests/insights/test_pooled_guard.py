"""CO-PRIV-05 guard: a number about other people can only come from a database function that runs
with the owner's rights (the app's own queries see one person under RLS). Every such function that
counts distinct people must hold back groups under p_min_people, and every minimum the code passes
is at least pooled.MIN_PEOPLE."""

import ast
import re
from pathlib import Path

from careeros_api.insights import pooled

API = Path(pooled.__file__).resolve().parents[3]
FUNCTION = re.compile(
    r"CREATE (?:OR REPLACE )?FUNCTION\s+(\w+)\s*\(.*?\)(.*?)AS \$\$(.*?)\$\$",
    re.IGNORECASE | re.DOTALL,
)
COUNTS_PEOPLE = re.compile(
    r"count\(\s*DISTINCT\s+(?:\w+\.)?(?:captured_by|user_id|person_id|created_by|workspace_id)\b",
    re.IGNORECASE,
)
GATED = re.compile(r">=\s*p_min_people\b", re.IGNORECASE)


def definer_bodies(texts: list[str]) -> dict[str, str]:
    """The newest body of every SECURITY DEFINER function (a later migration replaces it)."""
    out: dict[str, str] = {}
    for text in texts:
        for name, head, body in FUNCTION.findall(text):
            if "SECURITY DEFINER" in head.upper():
                out[name.lower()] = body
    return out


def ungated(bodies: dict[str, str]) -> list[str]:
    return sorted(n for n, b in bodies.items() if COUNTS_PEOPLE.search(b) and not GATED.search(b))


def test_co_priv_05_every_definer_that_counts_people_holds_back_small_groups() -> None:
    texts = [p.read_text() for p in sorted((API / "migrations" / "versions").glob("*.py"))]
    bodies = definer_bodies(texts)
    assert "admin_board_links" in bodies  # the scan finds the one that counts people today
    assert ungated(bodies) == []


def test_co_priv_05_the_guard_catches_a_function_without_the_gate() -> None:
    bad = (
        "CREATE FUNCTION savers(p text) RETURNS bigint LANGUAGE sql SECURITY DEFINER AS $$"
        " SELECT count(DISTINCT j.captured_by) FROM jobs j $$;"
    )
    assert ungated(definer_bodies([bad])) == ["savers"]
    invoker = bad.replace("SECURITY DEFINER", "")  # under RLS it sees one person only
    assert ungated(definer_bodies([invoker])) == []


def test_co_priv_05_no_minimum_in_the_code_is_below_10_people() -> None:
    low = []
    for path in (API / "src").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                for t in node.targets:
                    named = isinstance(t, ast.Name) and "MIN_PEOPLE" in t.id
                    if named and node.value.value < pooled.MIN_PEOPLE:  # type: ignore[operator]
                        low.append(f"{path.name}:{t.id}")  # type: ignore[attr-defined]
    assert low == []
