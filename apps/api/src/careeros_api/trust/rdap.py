"""When a domain was registered, from public RDAP (the modern WHOIS, RFC 9224).

Only the domain name is sent: IANA's bootstrap file says which registry answers for its ending,
then that registry is asked about the domain. Any failure is "unknown", never a bad sign."""

import json
import re
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx2

from careeros_api.platform.errors import AppError
from careeros_api.platform.net import make_client, safe_fetch
from careeros_api.platform.net.fetch import Resolver, resolve

BOOTSTRAP = "https://data.iana.org/rdap/dns.json"
KEEP = timedelta(days=30)
RETRY_AFTER = timedelta(days=1)  # a failure may be the registry's bad day; ask again tomorrow
SECONDS = 5.0  # each request; the person is waiting for the page
MAX_BYTES = 1_000_000
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")

# shortcut: kept in this process only (lost on restart, not shared between API processes); move to
# a shared table when many people look up the same vendors.
_dates: dict[str, tuple[datetime, date | None]] = {}  # domain -> (ask again after, date)
# The bootstrap file: (read again after, {domain ending: its registry's RDAP address}).
_servers: dict[str, tuple[datetime, dict[str, str]]] = {}


def forget() -> None:
    _dates.clear()
    _servers.clear()


async def registered_on(
    domain: str,
    *,
    client: httpx2.AsyncClient | None = None,
    resolver: Resolver = resolve,
    now: datetime | None = None,
) -> date | None:
    """The date the domain was registered, or None when it cannot be found out."""
    if not _DOMAIN.fullmatch(domain):
        return None
    now = now or datetime.now(UTC)
    if (kept := _dates.get(domain)) and now < kept[0]:
        return kept[1]
    try:
        async with nullcontext(client) if client else make_client() as http:
            found = await _lookup(http, resolver, domain, now)
    # The answers come from outside; whatever goes wrong, the age is simply unknown.
    except AppError, httpx2.TransportError, ValueError, TypeError, KeyError, AttributeError:
        found = None
    _dates[domain] = (now + (KEEP if found else RETRY_AFTER), found)
    return found


async def _get(http: httpx2.AsyncClient, resolver: Resolver, url: str) -> dict[str, Any]:
    got = await safe_fetch(http, url, resolver=resolver, total_seconds=SECONDS, max_bytes=MAX_BYTES)
    data = json.loads(got.body) if got.status == 200 else None
    if not isinstance(data, dict):
        raise ValueError(got.status)
    return data


async def _registries(
    http: httpx2.AsyncClient, resolver: Resolver, now: datetime
) -> dict[str, str]:
    if (kept := _servers.get(BOOTSTRAP)) and now < kept[0]:
        return kept[1]
    found: dict[str, str] = {}
    for endings, urls in (await _get(http, resolver, BOOTSTRAP))["services"]:
        if https := [u for u in urls if u.startswith("https://")]:
            found.update(dict.fromkeys(endings, https[0].rstrip("/")))
    _servers[BOOTSTRAP] = (now + KEEP, found)
    return found


async def _lookup(
    http: httpx2.AsyncClient, resolver: Resolver, domain: str, now: datetime
) -> date | None:
    server = (await _registries(http, resolver, now)).get(domain.rpartition(".")[2])
    if server is None:
        return None
    record = await _get(http, resolver, f"{server}/domain/{domain}")
    for event in record.get("events", []):
        if event["eventAction"] == "registration":
            return datetime.fromisoformat(event["eventDate"]).date()
    return None
