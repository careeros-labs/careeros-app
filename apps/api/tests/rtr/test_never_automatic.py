"""CO-RTR-06: an RTR is only ever made or changed by the person in the app. No automatic path
(autopilot, auto-replies, mail rules, assistant or MCP drafts, workers) may create or sign one.

Three guards: the routes accept only a browser session with its CSRF token (no tokens); only the
RTR router calls the service that writes, and only the RTR repo writes the table; and the service
refuses a caller made by a background task (no session behind it).
"""

import ast
import re
from pathlib import Path
from uuid import uuid7

import pytest

from careeros_api.identity import Principal
from careeros_api.identity.router import signed_in_write
from careeros_api.platform.db.roles import TABLE_GRANTS
from careeros_api.rtr import router, service
from careeros_api.rtr.schemas import RtrIn, RtrPatch
from tests.conftest import World
from tests.rtr.test_ledger import KEK

pytestmark = pytest.mark.anyio

SRC = Path(service.__file__).resolve().parents[1]
WRITERS = {"create_rtr", "update_rtr"}
REPO_WRITES = {"insert", "update"}
TABLE_WRITE = re.compile(
    r"(?:insert\s+into|update)\s+rtr_records\b|identifier\(\s*[\"']rtr_records", re.I
)


def test_co_rtr_06_rtr_writes_need_a_browser_session_never_a_token() -> None:
    routes = {getattr(r, "operation_id", None): r for r in router.router.routes}
    for name in ("createRtr", "updateRtr"):
        calls = {d.call for d in routes[name].dependant.dependencies}  # type: ignore[attr-defined]
        assert signed_in_write in calls, name
        names = {getattr(c, "__qualname__", "") for c in calls}
        assert not any("token" in n for n in names), (name, names)


def test_co_rtr_06_only_the_rtr_router_calls_the_writing_service() -> None:
    found = []
    for path in SRC.rglob("*.py"):
        if path.parent.name == "rtr" and path.name in ("router.py", "service.py"):
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            name = getattr(node, "attr", None) or getattr(node, "name", None)
            if isinstance(node, (ast.Attribute, ast.alias)) and name in WRITERS:
                found.append(f"{path.relative_to(SRC)}: {name}")
    assert found == []


def test_co_rtr_06_only_the_rtr_service_calls_the_repo_writes() -> None:
    """The repo's insert and update skip the service's person check, so nothing else uses them."""
    found = []
    for path in SRC.rglob("*.py"):
        if path.parent.name == "rtr" and path.name in ("service.py", "repo.py"):
            continue
        tree = ast.parse(path.read_text())
        aliases = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "careeros_api.rtr":
                aliases |= {a.asname or a.name for a in node.names if a.name == "repo"}
            if isinstance(node, ast.ImportFrom) and node.module == "careeros_api.rtr.repo":
                found += [
                    f"{path.relative_to(SRC)}: {a.name}"
                    for a in node.names
                    if a.name in REPO_WRITES
                ]
            if isinstance(node, ast.Import):
                aliases |= {
                    a.asname or a.name for a in node.names if a.name == "careeros_api.rtr.repo"
                }
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and node.attr in REPO_WRITES
                and (
                    ast.unparse(node.value) in aliases
                    or ast.unparse(node.value).endswith("rtr.repo")  # rtr.repo.update(...)
                )
            ):
                found.append(f"{path.relative_to(SRC)}: {ast.unparse(node)}")
    assert found == []


def test_co_rtr_06_only_the_rtr_repo_writes_the_table() -> None:
    found = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if TABLE_WRITE.search(p.read_text()) and p != SRC / "rtr" / "repo.py"
    ]
    assert found == []
    assert not TABLE_GRANTS.get("careeros_queue", {}).get("rtr_records")  # workers cannot write


async def test_co_rtr_06_a_background_caller_cannot_make_or_change_an_rtr(world: World) -> None:
    task = Principal(world.meera.user_id, world.meera.workspace_id, b"")  # made by a task
    from careeros_api.platform.db import make_pool
    from tests.conftest import as_role

    pool = make_pool(as_role("careeros_app"))
    await pool.open()
    try:
        with pytest.raises(service.NotByAPersonError):
            await service.create_rtr(pool, KEK, task, RtrIn(vendor="Apex", title="SRE"), uuid7())
        with pytest.raises(service.NotByAPersonError):
            await service.update_rtr(pool, KEK, task, uuid7(), RtrPatch(notes="x"))
    finally:
        await pool.close()
