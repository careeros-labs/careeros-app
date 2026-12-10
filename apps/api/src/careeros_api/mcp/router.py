"""POST /mcp: the read-only MCP server (Streamable HTTP, stateless, JSON answers only), and the
Settings endpoints that make, list and end the tokens it accepts.

/mcp is left out of the OpenAPI contract on purpose: MCP clients follow the MCP spec, not our
contract. Its tools read, or only ask for a change that waits for the person's OK. It speaks the
small part of JSON-RPC 2.0 such a server needs: initialize, ping,
tools/list and tools/call; notifications get 202 with no body.
"""

import json
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.identity.router import mcp_token, web_origin
from careeros_api.mcp import proposals, tokens, tools
from careeros_api.platform.errors import ErrorOut

router = APIRouter()
settings_router = APIRouter(
    prefix="/api/v1/mcp/tokens",
    tags=["mcp"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)
# Real requests are well under 1 KB; anything this big is not a tool call.
MAX_BODY = 64 * 1024
TOOLS = tools.TOOLS | proposals.TOOLS


def _mcp_url(request: Request) -> str:
    api_url: str = request.app.state.settings.api_url
    return api_url.rstrip("/") + "/mcp"


@settings_router.post("", operation_id="createMcpToken", status_code=201)
async def create_token(
    body: tokens.McpTokenIn, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> tokens.McpTokenMade:
    """A token for an AI assistant (Claude, ChatGPT, Cursor) to read CareerOS over MCP, with only
    the read scopes picked; with may_propose it may also ask for changes that wait for the
    person's OK. The token is in this answer only; it ends after 30 days."""
    pool = request.app.state.pool
    return await tokens.make(pool, who, list(body.scopes), body.may_propose, _mcp_url(request))


@settings_router.get("", operation_id="listMcpTokens")
async def list_tokens(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> tokens.McpTokenListOut:
    """The person's live MCP tokens in this workspace (never the tokens themselves)."""
    found = await tokens.live(request.app.state.pool, who)
    return tokens.McpTokenListOut(items=found, mcp_url=_mcp_url(request))


@settings_router.delete(
    "/{token_id}",
    operation_id="revokeMcpToken",
    status_code=204,
    responses={404: {"model": ErrorOut}},
)
async def revoke_token(
    token_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> None:
    """Ends the token at once. 404 when it is not one of yours or already ended."""
    await tokens.revoke(request.app.state.pool, who, token_id)


def _rpc_error(message_id: Any, code: int, text: str, status: int = 200) -> JSONResponse:
    body = {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": text}}
    return JSONResponse(body, status_code=status)


def _no_constant(name: str) -> Any:
    """NaN and Infinity are not JSON (RFC 8259); they could not be sent back either."""
    raise ValueError(name)


async def _message(request: Request) -> dict[str, Any] | JSONResponse:
    """The one JSON-RPC message in the body, or the answer that refuses it."""
    origin = request.headers.get("origin")
    # The spec asks servers to refuse other sites' pages (DNS rebinding).
    if origin is not None and origin != web_origin(request.app.state.settings.public_url):
        return _rpc_error(None, -32600, "This origin may not call CareerOS MCP.", 403)
    version = request.headers.get("mcp-protocol-version")
    if version is not None and version not in tools.VERSIONS:
        return _rpc_error(None, -32600, "Unsupported MCP-Protocol-Version.", 400)
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            return _rpc_error(None, -32600, "The request is too large.", 413)
    try:
        message = json.loads(raw, parse_constant=_no_constant)
    except ValueError:
        return _rpc_error(None, -32700, "Parse error")
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _rpc_error(None, -32600, "Send one JSON-RPC 2.0 message (no batches).")
    return message


@router.post("/mcp", include_in_schema=False)
async def mcp(
    request: Request, token: Annotated[tuple[Principal, tuple[str, ...]], Depends(mcp_token)]
) -> Response:
    message = await _message(request)
    if isinstance(message, JSONResponse):
        return message
    if "id" not in message or "method" not in message:
        return Response(status_code=202)  # a notification or a response: nothing to answer
    message_id, method = message["id"], message["method"]
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _rpc_error(message_id, -32602, "params must be an object")
    if method == "initialize":
        asked = params.get("protocolVersion")
        result: dict[str, Any] = {
            "protocolVersion": asked if asked in tools.VERSIONS else tools.VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "careeros", "version": "1.0.0"},
            "instructions": tools.INSTRUCTIONS,
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tools.listed(TOOLS)}
    elif method == "tools/call":
        tool = TOOLS.get(str(params.get("name")))
        if tool is None:
            return _rpc_error(message_id, -32602, "Unknown tool. Call tools/list for the names.")
        state = request.app.state
        pool = tools.read_only(state.pool) if tool.read_only else state.pool
        caller = tools.Caller(pool, state.kek, token[0], state.secret)
        result = await tools.call(caller, token[1], tool, params.get("arguments") or {})
    else:
        return _rpc_error(message_id, -32601, "Method not found")
    return JSONResponse({"jsonrpc": "2.0", "id": message_id, "result": result})
