"""Every action_events type the code writes is allowed by the table's CHECK at head.

Several migrations drop and re-add action_events_type_check to add types; one that forgets an
older type would make that write fail only at run time. This reads the types from the code (every
activity.record call and every SQL that inserts into action_events) and the allowed ones from the
database migrated to head."""

import ast
import re

import psycopg
import pytest

from tests.conftest import API_DIR

SRC = API_DIR / "src" / "careeros_api"
_QUOTED = re.compile(r"'([a-z_]+\.[a-z_]+)'")


def _literals(node: ast.expr, where: str) -> set[str]:
    """The type argument as plain strings; anything else fails, so no write slips past."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return _literals(node.body, where) | _literals(node.orelse, where)
    raise AssertionError(f"{where}: the action type must be a string literal")


def written_types() -> set[str]:
    found: set[str] = set()
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(), str(path))
        for node in ast.walk(tree):
            where = f"{path.relative_to(SRC)}:{getattr(node, 'lineno', '?')}"
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "record"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "activity"
            ):
                assert len(node.args) >= 2, f"{where}: activity.record needs its type"
                found |= _literals(node.args[1], where)
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and "INSERT INTO action_events" in node.value
            ):
                # Either a fixed type in the SQL, or record()'s own parameter (checked above).
                own = set(_QUOTED.findall(node.value))
                assert own or "%(type)s" in node.value, f"{where}: unreadable action type"
                found |= own
    return found


def allowed_types(admin_db: str) -> set[str]:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
            " WHERE conname = 'action_events_type_check'"
        ).fetchone()
    assert row is not None
    return set(re.findall(r"'([^']+)'::text", row[0]))


def not_allowed(written: set[str], allowed: set[str]) -> list[str]:
    return sorted(written - allowed)


def test_every_written_action_type_is_allowed_at_head(admin_db: str) -> None:
    written = written_types()
    # The scan really found the writes (a broken scan would pass with nothing).
    assert {"job.open", "job.impression", "job.save", "pending.confirmed"} <= written
    assert not_allowed(written, allowed_types(admin_db)) == []


def test_a_missing_type_is_caught(admin_db: str) -> None:
    allowed = allowed_types(admin_db) - {"pending.rejected"}
    assert not_allowed(written_types(), allowed) == ["pending.rejected"]


def test_the_scan_refuses_a_type_it_cannot_read() -> None:
    call = ast.parse("activity.record(conn, kind)").body[0]
    assert isinstance(call, ast.Expr)
    assert isinstance(call.value, ast.Call)
    with pytest.raises(AssertionError, match="string literal"):
        _literals(call.value.args[1], "x.py:1")
