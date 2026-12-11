"""Rate limits: how many calls one IP address, person or client may make in a fixed window.

Counters live in Postgres (rate_counters), so every API process shares them. The key is an HMAC of
the limit's name and the counted value, so the table holds no plain IP address or email. Only
rate_hit() touches the table; the app may call it and nothing else.

Example: 10 sign-in starts a minute per IP address. The 11th call in the same minute gets
429 rate_limited with Retry-After = the seconds left in that minute.
"""

import hashlib
import hmac
import ipaddress
from collections.abc import Sequence

from fastapi import Request
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import RateLimitedError

# shortcut: fixed windows let up to twice the limit through around a window's edge (end of one,
# start of the next); switch to a sliding window if a limit ever needs to be exact.
MINUTE = 60
HOUR = 3600
DAY = 24 * HOUR

type Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def key_for(secret: bytes, name: str, value: str) -> bytes:
    # A key of its own, so these hashes can never stand in for a CSRF signature made with `secret`.
    own = hmac.new(secret, b"careeros rate_counters", hashlib.sha256).digest()
    return hmac.new(own, f"{name}\n{value}".encode(), hashlib.sha256).digest()


async def take(pool: AsyncConnectionPool, key: bytes, limit: int, window: int) -> int | None:
    """Counts one call. None = allowed; a number = refused, wait that many seconds."""
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        cur = await conn.execute("SELECT * FROM rate_hit(%s, %s, %s)", (key, limit, window))
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("rate_hit() returned no row")
    allowed, retry_after = row
    return None if allowed else int(retry_after)


async def over_limit(
    request: Request, name: str, value: str, limit: int, window: int
) -> int | None:
    """Counts one call of `name` for `value` (an IP address, user id or client id)."""
    key = key_for(request.app.state.secret, name, value)
    return await take(request.app.state.pool, key, limit, window)


async def enforce(request: Request, name: str, value: str, limit: int, window: int) -> None:
    """Like over_limit, but answers 429 rate_limited with Retry-After when over."""
    wait = await over_limit(request, name, value, limit, window)
    if wait is not None:
        raise RateLimitedError(headers={"Retry-After": str(wait)})


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else None
    trusted = request.app.state.settings.trusted_proxy_networks
    return address_of(peer, request.headers.get("x-forwarded-for"), trusted)


def address_of(peer: str | None, forwarded: str | None, trusted: Sequence[Network]) -> str:
    """The caller's address. X-Forwarded-For counts only when the connection comes from one of our
    trusted proxies; then the right-most address that is not a trusted proxy is the caller (anyone
    can write anything on the left). An IPv6 address counts as its /64: one home or phone usually
    holds a whole /64, so single addresses would be free to change."""
    if peer is None:
        return "unknown"
    found = _parse(peer)
    if forwarded and found is not None and _is_trusted(found, trusted):
        for entry in reversed([e.strip() for e in forwarded.split(",") if e.strip()]):
            hop = _parse(entry)
            if hop is None:
                # Not an address, yet a trusted proxy passed it on: count by that text.
                return entry
            found = hop
            if not _is_trusted(hop, trusted):
                break
    if found is None:
        return peer
    if found.version == 6:
        return str(ipaddress.ip_network(f"{found}/64", strict=False))
    return str(found)


def _parse(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def _is_trusted(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address, trusted: Sequence[Network]
) -> bool:
    return any(address in network for network in trusted)
