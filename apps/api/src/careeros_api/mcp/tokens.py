"""MCP tokens a person makes in Settings: one OAuth grant each, with one access token and no
refresh token, so the extension's token check, revoke and account deletion cover them as well.
Only the token's SHA-256 is stored; the token itself is shown once."""

from datetime import datetime, timedelta
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from careeros_api.identity.oauth import MCP_PROPOSE, MCP_SCOPES, McpScope
from careeros_api.identity.service import Principal
from careeros_api.identity.tokens import digest, new_secret
from careeros_api.platform import legal_log
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

# As long as an extension sign-in may last; then the person makes a new one.
TOKEN_TTL = timedelta(days=30)


class McpTokenIn(BaseModel):
    scopes: list[McpScope] = Field(min_length=1, max_length=4)
    may_propose: bool = Field(
        False, description="The assistant may ask for changes that wait for your OK in CareerOS"
    )


class McpTokenOut(BaseModel):
    id: UUID
    scopes: list[McpScope]
    may_propose: bool = Field(description="May ask for changes that wait for your OK")
    created_at: datetime
    expires_at: datetime


class McpTokenMade(McpTokenOut):
    token: str = Field(description="Shown only this once. Paste it into the assistant.")
    mcp_url: str


class McpTokenListOut(BaseModel):
    items: list[McpTokenOut]
    mcp_url: str = Field(description="The address to give the assistant")


async def make(
    pool: AsyncConnectionPool, who: Principal, scopes: list[str], may_propose: bool, mcp_url: str
) -> McpTokenMade:
    token = new_secret()
    scopes = [*scopes, MCP_PROPOSE] if may_propose else scopes
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT mcp_token_create(%s, %s, %s)", (digest(token), sorted(set(scopes)), TOKEN_TTL)
        )
        grant = await cur.fetchone()
        made = next(t for t in await _live(conn) if grant and t.id == grant[0])
    await legal_log.record(
        "mcp.token_create",
        "ok",
        actor_id=who.user_id,
        workspace_id=who.workspace_id,
        object_type="oauth_grant",
        object_id=made.id,
    )
    return McpTokenMade(**made.model_dump(), token=token, mcp_url=mcp_url)


async def _live(conn: AsyncConnection) -> list[McpTokenOut]:
    cur = await conn.execute("SELECT id, scopes, created_at, expires_at FROM mcp_tokens_list()")
    rows = await cur.fetchall()
    # The propose scope is shown as may_propose, so the read scope list keeps its values.
    return [
        McpTokenOut(
            id=r[0],
            scopes=[s for s in r[1] if s in MCP_SCOPES],
            may_propose=MCP_PROPOSE in r[1],
            created_at=r[2],
            expires_at=r[3],
        )
        for r in rows
    ]


async def live(pool: AsyncConnectionPool, who: Principal) -> list[McpTokenOut]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await _live(conn)


async def revoke(pool: AsyncConnectionPool, who: Principal, grant: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute("SELECT mcp_token_revoke(%s)", (grant,))
        row = await cur.fetchone()
    if row is None or not row[0]:
        raise NotFoundError
    await legal_log.record(
        "mcp.token_revoke",
        "ok",
        actor_id=who.user_id,
        workspace_id=who.workspace_id,
        object_type="oauth_grant",
        object_id=grant,
    )
