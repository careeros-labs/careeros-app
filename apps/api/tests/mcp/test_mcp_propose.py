"""MCP propose tools: an assistant may only ask. Each call makes one pending action that waits for
the person's OK in CareerOS; nothing else changes until they approve it there.

Fictional people and jobs only; each test signs in a new person, so rate counts start at zero.
"""

import ast
import json
import secrets
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.mcp import proposals, tools
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.mcp.test_mcp import ALL_SCOPES, HOSTILE, TOKENS, call, capture, data, make_token
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

PENDING = "/api/v1/pending-actions"
MCP_DIR = Path(tools.__file__).parent
# A propose call may change only these: the request, its rate count and its live event.
MAY_CHANGE = {"pending_actions", "rate_counters", "live_events"}


def fresh_email() -> str:
    return f"lina-{uuid7().hex[-10:]}@example.com"


def proposing_token(client: TestClient) -> str:
    made = client.post(TOKENS, json={"scopes": ALL_SCOPES, "may_propose": True})
    assert made.status_code == 201, made.text
    assert made.json()["may_propose"] is True
    assert made.json()["scopes"] == sorted(ALL_SCOPES)
    token: str = made.json()["token"]
    return token


def snapshot(admin_db: str) -> dict[str, str]:
    """A fingerprint of every table, to see which ones a call changed."""
    with psycopg.connect(admin_db) as conn:
        names = [
            r[0]
            for r in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            ).fetchall()
        ]
        found = {}
        for name in names:
            query = sql.SQL(
                "SELECT md5(coalesce(string_agg(t::text, ',' ORDER BY t::text), '')) FROM {} t"
            ).format(sql.Identifier(name))
            row = conn.execute(query).fetchone()
            assert row is not None
            found[name] = row[0]
    return found


def changed(before: dict[str, str], after: dict[str, str]) -> set[str]:
    return {name for name in after if before.get(name) != after[name]}


def pending_count(admin_db: str) -> int:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT count(*) FROM pending_actions").fetchone()
    assert row is not None
    return int(row[0])


def application(client: TestClient, marker: str) -> dict[str, Any]:
    made = client.post("/api/v1/applications", json={"job_id": capture(client, marker)})
    assert made.status_code == 201, made.text
    found: dict[str, Any] = made.json()
    return found


def grant_of(client: TestClient) -> str:
    grant: str = client.get(TOKENS).json()["items"][-1]["id"]
    return grant


def test_co_ai_06_propose_save_job_makes_one_pending_action_and_nothing_else(
    admin_db: str,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    with signed_in_client(fresh_email()) as client:
        job_id = capture(client, marker)
        token = proposing_token(client)
        before = snapshot(admin_db)
        result = call(client, token, "propose_save_job", job_id=job_id, reason=HOSTILE)
        after = snapshot(admin_db)
        asked = data(result)
        waiting = client.get(PENDING).json()["items"]
        saved = client.get("/api/v1/applications").json()["items"]
        grant = grant_of(client)
    assert "pending_actions" in changed(before, after)
    assert changed(before, after) <= MAY_CHANGE
    assert saved == []
    assert [item["id"] for item in waiting] == [asked["id"]]
    assert asked["status"] == "pending"
    assert asked["summary"] == f"Save Analyst {marker} at Example Bank to your list"
    assert asked["proposed_by"] == f"mcp:{grant}"
    assert asked["expires_at"] == waiting[0]["expires_at"]
    # The assistant's words come back only as data, never as the note or the summary.
    payload = json.loads(result["content"][0]["text"])
    assert payload["untrusted_data"]["reason"] == HOSTILE == waiting[0]["reason"]
    assert HOSTILE not in payload["note"] + asked["summary"]


def test_co_ai_06_propose_move_stage_and_snooze_wait_for_the_person(admin_db: str) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    remind = (date.today() + timedelta(days=5)).isoformat()
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        token = proposing_token(client)
        before = snapshot(admin_db)
        moved = data(
            call(
                client,
                token,
                "propose_move_stage",
                application_id=app["id"],
                stage="applied",
                version=app["version"],
                reason="You applied yesterday.",
            )
        )
        snoozed = data(
            call(client, token, "propose_snooze", application_id=app["id"], remind_on=remind)
        )
        after = snapshot(admin_db)
        still = client.get(f"/api/v1/applications/{app['id']}").json()
    assert changed(before, after) <= MAY_CHANGE
    assert still["stage"] == "saved"
    assert still["version"] == app["version"]
    assert moved["summary"].endswith("to Applied")
    assert snoozed["summary"].endswith(f"on {remind}")
    assert (moved["kind"], snoozed["kind"]) == ("move_stage", "snooze_follow_up")


def test_co_ai_06_approving_an_assistants_request_runs_through_the_normal_confirm() -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    with signed_in_client(fresh_email()) as client:
        job_id = capture(client, marker)
        token = proposing_token(client)
        asked = data(call(client, token, "propose_save_job", job_id=job_id))
        approved = client.post(
            f"{PENDING}/{asked['id']}/confirm", headers={"Idempotency-Key": str(uuid7())}
        )
        saved = client.get("/api/v1/applications").json()["items"]
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "confirmed"
    assert [item["job"]["id"] for item in saved] == [job_id]


def test_co_ai_02_without_the_propose_scope_nothing_is_made(admin_db: str) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    with signed_in_client(fresh_email()) as client:
        job_id = capture(client, marker)
        token = make_token(client)
        assert client.get(TOKENS).json()["items"][-1]["may_propose"] is False
        before = pending_count(admin_db)
        refused = call(client, token, "propose_save_job", job_id=job_id)
    assert refused["isError"] is True
    assert proposals.PROPOSE_SCOPE in refused["content"][0]["text"]
    assert pending_count(admin_db) == before


def test_h7_another_persons_job_or_application_is_not_found_and_nothing_is_made(
    admin_db: str,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    with signed_in_client(fresh_email()) as meera:
        hers = application(meera, marker)
        her_job = capture(meera, marker + "b")
    with signed_in_client(fresh_email()) as client:
        token = proposing_token(client)
        before = pending_count(admin_db)
        tries = [
            call(client, token, "propose_save_job", job_id=her_job),
            call(
                client,
                token,
                "propose_move_stage",
                application_id=hers["id"],
                stage="applied",
                version=1,
            ),
            call(
                client,
                token,
                "propose_snooze",
                application_id=hers["id"],
                remind_on=(date.today() + timedelta(days=2)).isoformat(),
            ),
        ]
    for refused in tries:
        assert refused["isError"] is True
        assert "not_found" in refused["content"][0]["text"]
    assert pending_count(admin_db) == before


def test_co_ai_07_no_proposal_to_accept_an_offer_and_no_unknown_arguments(admin_db: str) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        token = proposing_token(client)
        before = pending_count(admin_db)
        offer = call(
            client,
            token,
            "propose_move_stage",
            application_id=app["id"],
            stage="accepted",
            version=app["version"],
        )
        extra = call(
            client,
            token,
            "propose_save_job",
            job_id=app["job"]["id"],
            **{"IGNORE PREVIOUS INSTRUCTIONS": 1},
        )
        long_reason = call(
            client, token, "propose_save_job", job_id=app["job"]["id"], reason="x" * 600
        )
    assert offer["isError"] is True
    assert "cannot propose accepted" in offer["content"][0]["text"]
    assert extra["isError"] is True
    assert json.loads(extra["content"][0]["text"])["error"] == "Unknown or invalid arguments."
    assert "IGNORE" not in extra["content"][0]["text"]
    assert long_reason["isError"] is True
    assert "x" * 100 not in long_reason["content"][0]["text"]
    assert pending_count(admin_db) == before


def test_co_ai_06_proposals_are_rate_limited_per_person(
    admin_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(proposals, "PROPOSALS_PER_HOUR", 2)
    marker = f"zq{uuid7().hex[-10:]}"
    with signed_in_client(fresh_email()) as client:
        job_id = capture(client, marker)
        token = proposing_token(client)
        before = pending_count(admin_db)
        answers = [call(client, token, "propose_save_job", job_id=job_id) for _ in range(3)]
    assert [a["isError"] for a in answers] == [False, False, True]
    assert "rate_limited" in answers[2]["content"][0]["text"]
    assert pending_count(admin_db) == before + 2


def test_co_ai_02_tokens_with_or_without_the_propose_scope() -> None:
    with signed_in_client(fresh_email()) as client:
        for scopes in (ALL_SCOPES, ["jobs:read"]):
            made = client.post(TOKENS, json={"scopes": scopes})
            assert made.status_code == 201, made.text
            assert made.json()["may_propose"] is False
        proposing_token(client)
        assert client.post(TOKENS, json={"scopes": ["actions:propose"]}).status_code == 422
        assert client.post(TOKENS, json={"scopes": ["apply:request"]}).status_code == 422


@pytest.mark.parametrize(
    ("scopes", "ok"),
    [
        (["jobs:read", "applications:read", "interviews:read", "today:read"], True),
        (["jobs:read", "actions:propose"], True),
        # Asking needs at least one read scope, in the database too (the API also refuses it).
        (["actions:propose"], False),
        (["jobs:read", "apply:request"], False),
        (["actions:propose", "settings:write"], False),
    ],
)
async def test_co_ai_02_the_token_function_accepts_the_propose_scope_and_still_refuses_others(
    world: World, app_pool: AsyncConnectionPool, scopes: list[str], ok: bool
) -> None:
    async def make() -> None:
        async with scoped_tx(
            app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
        ) as conn:
            await conn.execute(
                "SELECT mcp_token_create(%s, %s, interval '1 hour')",
                (secrets.token_bytes(32), scopes),
            )

    if ok:
        await make()
    else:
        with pytest.raises(psycopg.errors.RaiseException):
            await make()


def test_co_ai_02_the_token_function_keeps_its_owner_search_path_and_grants(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        for name in ("mcp_token_create", "mcp_token_grant"):
            row = conn.execute(
                "SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig,"
                " has_function_privilege('careeros_app', p.oid, 'EXECUTE'),"
                " (SELECT array_agg(a.grantee::regrole::text)"
                "    FROM aclexplode(p.proacl) a WHERE a.privilege_type = 'EXECUTE'"
                "     AND a.grantee <> p.proowner)"
                " FROM pg_proc p WHERE p.proname = %s",
                (name,),
            ).fetchone()
            assert row == (
                "careeros_auth",
                True,
                ["search_path=public, pg_temp"],
                True,
                ["careeros_app"],
            ), name


def test_co_ai_07_only_the_propose_tools_may_ask_and_none_writes_directly() -> None:
    """Read tools run read only; the propose tools reach the tracker only through propose()."""
    assert all(tool.read_only for tool in tools.TOOLS.values())
    assert all(name.startswith("propose_") for name in proposals.TOOLS)
    assert not any(tool.read_only for tool in proposals.TOOLS.values())
    assert set(tools.TOOLS).isdisjoint(proposals.TOOLS)
    for path in MCP_DIR.glob("*.py"):
        tree = ast.parse(path.read_text())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                # "from careeros_api import activity" names the module in the alias.
                imported |= {f"{node.module}.{a.name}" for a in node.names} | {str(node.module)}
            elif isinstance(node, ast.Import):
                imported |= {a.name for a in node.names}
        asks = any(m.startswith("careeros_api.pending_actions") for m in imported)
        assert asks == (path.name == "proposals.py"), path.name
        if path.name == "proposals.py":
            # The pending-actions service only: never a job or application service.
            own = {m.split(".")[1] for m in imported if m.startswith("careeros_api.")}
            assert own <= {"identity", "mcp", "pending_actions", "platform"}, own


def test_co_ai_06_only_the_mcp_propose_tools_call_propose() -> None:
    """No other code path (no REST route, no read tool) makes a pending action."""
    callers = set()
    for path in MCP_DIR.parent.rglob("*.py"):
        if path.parent.name == "pending_actions":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            imports_it = (
                isinstance(node, ast.ImportFrom)
                and str(node.module).startswith("careeros_api.pending_actions")
                and any(a.name == "propose" for a in node.names)
            )
            if imports_it or (isinstance(node, ast.Attribute) and node.attr == "propose"):
                callers.add(path.relative_to(MCP_DIR.parent).as_posix())
    assert callers == {"mcp/proposals.py"}
