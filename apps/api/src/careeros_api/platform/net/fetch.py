"""Fetch outside URLs without letting anyone point our server at our own network (SSRF).

We resolve the host ourselves, refuse it if any address is not public, and connect to the address we
checked, so a DNS answer that changes between check and connect cannot sneak in. Redirects are
followed by hand, and each hop is checked again (and, when the caller names hosts, must stay on
them). A POST (Workday's job list) is never redirected:
the body would go somewhere we did not choose.
"""

import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from functools import cache
from typing import Any

import anyio
import httpx2

from careeros_api.platform.errors import (
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
    UpstreamTimeoutError,
    UrlNotAllowedError,
)

MAX_REDIRECTS = 3
TOTAL_SECONDS = 15.0  # the whole fetch, redirects and a slow drip of bytes included
MAX_BYTES = 5_000_000
ALLOWED_PORTS = frozenset({80, 443})
# A stored link's host: plain lower-case DNS letters only (IDN arrives as punycode), no IP v6.
_HOST = re.compile(r"[a-z0-9.-]+")
# NAT64 (RFC 6052) carries an IPv4 address in its last 32 bits; the local-use range is never public.
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
# A network may use its own NAT64 prefix; ipv4only.arpa answers with these two addresses inside it.
_IPV4ONLY_ARPA = frozenset(
    {int(ipaddress.IPv4Address("192.0.0.170")), int(ipaddress.IPv4Address("192.0.0.171"))}
)
# The XML types: sitemaps and job feeds. Read as text by patterns only, never by an XML parser.
READABLE_TYPES = (
    "text/",
    "application/json",
    "application/rdap+json",  # domain registration records
    "application/vnd.oracle.adf.resourcecollection+json",  # Oracle Recruiting Cloud job lists
    "application/vnd.oracle.adf.resourceitem+json",
    "application/pdf",
    "application/xhtml+xml",
    "application/xml",
    "application/gzip",  # a gzipped sitemap (sitemap.xml.gz); its reader unpacks it with a cap
    "application/x-gzip",
    "application/rss+xml",
    "application/atom+xml",
)
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
USER_AGENT = "CareerOS/0.1 (+https://careeros.example/bot)"

Resolver = Callable[[str, int], Awaitable[list[str]]]


@dataclass(frozen=True)
class Fetched:
    url: str
    status: int
    content_type: str
    body: bytes
    retry_after: str | None = None
    # The site answered with a browser check (Cloudflare's documented cf-mitigated: challenge).
    # Such a check is never answered or got around; the read stops and says why.
    challenged: bool = False
    etag: str | None = None  # a good answer's ETag, as sent; the caller checks it before keeping it


def make_client() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        timeout=httpx2.Timeout(15.0, connect=5.0),
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
    )


async def resolve(host: str, port: int) -> list[str]:
    infos = await anyio.to_thread.run_sync(socket.getaddrinfo, host, port, 0, socket.SOCK_STREAM)
    return sorted({str(info[4][0]) for info in infos})


def nat64_prefixes(addresses: Iterable[str]) -> frozenset[ipaddress.IPv6Network]:
    """The network's own NAT64 prefixes, from the IPv6 answers for ipv4only.arpa (RFC 7050).
    shortcut: only /96 prefixes (IPv4 in the last 32 bits); add RFC 6052's other lengths if seen."""
    found = set()
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if isinstance(ip, ipaddress.IPv6Address) and int(ip) & 0xFFFFFFFF in _IPV4ONLY_ARPA:
            found.add(ipaddress.IPv6Network((int(ip) >> 32 << 32, 96)))
    # A wrong or forged answer must not turn a private range (fd00::, fe80::) into "public".
    return frozenset(
        p for p in found if p.network_address.is_global and p.network_address not in _NAT64_LOCAL
    )


@cache
def local_nat64() -> frozenset[ipaddress.IPv6Network]:
    """Asked once per process; no answer (no NAT64, no IPv6) means no extra prefix.
    shortcut: kept for the process life, so a Mac that changes Wi-Fi keeps the old prefix (a
    restart learns the new one); a server's network does not change."""
    try:
        infos = socket.getaddrinfo("ipv4only.arpa", None, socket.AF_INET6, socket.SOCK_STREAM)
    except OSError:
        return frozenset()
    return nat64_prefixes(str(info[4][0]) for info in infos)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def is_public(address: str, nat64: frozenset[ipaddress.IPv6Network] = frozenset()) -> bool:
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address = ipaddress.ip_address(
        address.split("%", 1)[0]
    )
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64_LOCAL:
            return False
        if ip in _NAT64 or any(ip in prefix for prefix in nat64):
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif ip.ipv4_mapped:
            ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


class OffSiteRedirectError(UrlNotAllowedError):
    """A same-site fetch was sent to another site. The redirect was not followed."""


async def safe_fetch(
    client: httpx2.AsyncClient,
    url: str,
    *,
    max_bytes: int = MAX_BYTES,
    resolver: Resolver = resolve,
    total_seconds: float = TOTAL_SECONDS,
    method: str = "GET",
    json_body: Any = None,
    same_host: bool = False,
    hosts: frozenset[str] | None = None,
    if_none_match: str | None = None,
    accept: str | None = None,
) -> Fetched:
    """same_host: refuse a redirect to another host, so a site's robots.txt covers every request.
    hosts: when given, every hop must go to one of these, so a redirect never leaves them.
    if_none_match: an ETag from an earlier answer; an unchanged page then answers 304 with no body.
    It is sent only to the address asked, never after a redirect.
    accept: an Accept header the site insists on (Dice's MCP answers 406 without its own)."""
    if method not in ("GET", "POST"):
        raise UrlNotAllowedError(reason="only GET and POST")
    try:
        with anyio.fail_after(total_seconds):
            return await _fetch(
                client,
                url,
                max_bytes,
                resolver,
                method,
                json_body,
                same_host,
                hosts,
                if_none_match,
                accept,
            )
    except TimeoutError as exc:
        raise UpstreamTimeoutError(limit_seconds=total_seconds) from exc


async def _fetch(
    client: httpx2.AsyncClient,
    url: str,
    max_bytes: int,
    resolver: Resolver,
    method: str,
    json_body: Any,
    same_host: bool,
    hosts: frozenset[str] | None,
    if_none_match: str | None = None,
    accept: str | None = None,
) -> Fetched:
    host = _parse(url).host
    for hop in range(MAX_REDIRECTS + 1):
        parsed = _parse(url)
        if hosts is not None and parsed.host not in hosts:
            raise UrlNotAllowedError(reason="not one of the allowed sites")
        etag = if_none_match if hop == 0 else None
        request = await _pinned_request(client, parsed, resolver, method, json_body, etag, accept)
        response = await client.send(request, stream=True)
        try:
            # Only these move a page. httpx counts every 3xx, but a 304 says "not changed".
            if response.status_code in _REDIRECTS:
                if method != "GET":
                    raise UrlNotAllowedError(reason="a POST is never redirected")
                location = response.headers.get("location")
                if not location:
                    raise UrlNotAllowedError(reason="redirect without a location")
                url = str(httpx2.URL(url).join(location))
                if same_host and _parse(url).host != host:
                    raise OffSiteRedirectError(reason="a redirect to another site")
                continue
            content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if not response.is_success:
                # Errors are answers, not exceptions; the caller decides. Their bodies are not read.
                return Fetched(
                    url=url,
                    status=response.status_code,
                    content_type=content_type,
                    body=b"",
                    retry_after=response.headers.get("retry-after"),
                    challenged=response.headers.get("cf-mitigated", "").lower() == "challenge",
                )
            if not content_type.startswith(READABLE_TYPES):
                raise UnsupportedMediaTypeError(content_type=content_type)
            body = await _read_capped(response, max_bytes)
            return Fetched(
                url=url,
                status=response.status_code,
                content_type=content_type,
                body=body,
                etag=response.headers.get("etag"),
            )
        finally:
            await response.aclose()
    raise UrlNotAllowedError(reason="too many redirects")


def _parse(url: str) -> httpx2.URL:
    try:
        return httpx2.URL(url)
    except httpx2.InvalidURL as exc:  # e.g. "0177.0.0.1", an octal trick for 127.0.0.1
        raise UrlNotAllowedError(reason="not a valid address") from exc


def check_link(url: str) -> httpx2.URL:
    """The checks that need no DNS answer, for links we store now and open later. A host name is
    only proven public when safe_fetch resolves it."""
    # A browser reads "\" as "/", so "https://evil.com\.linkedin.com/" opens evil.com, while the
    # parser here would see one long host; refuse anything the two could read differently.
    if "\\" in url:
        raise UrlNotAllowedError(reason="not a valid address")
    parsed = _parse(url)
    _check_shape(parsed)
    host = parsed.raw_host.decode("ascii", "replace")  # IDN as punycode, as on the wire
    if not _HOST.fullmatch(host):
        raise UrlNotAllowedError(reason="not a valid address")
    if host == "localhost" or host.endswith(".localhost") or ("." not in host and ":" not in host):
        raise UrlNotAllowedError(reason="not a public address")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        numeric = _old_style_ipv4(host)
        if numeric is None:
            return parsed
        host = numeric
    if not is_public(host):
        raise UrlNotAllowedError(reason="not a public address")
    return parsed


def site_link(url: str, field: str, site: str | None = None) -> str:
    """A link we store and show later, as the browser will read it (lower-case host, IDN as
    punycode); on `site` or its subdomains when given. A refusal names `field`."""
    try:
        parsed = check_link(url)
    except UrlNotAllowedError as exc:
        raise UrlNotAllowedError(field=field, **exc.details) from None
    host = parsed.raw_host.decode("ascii")
    if site is not None and host != site and not host.endswith("." + site):
        raise UrlNotAllowedError(field=field, reason=f"only {site} links")
    return str(parsed)


def _old_style_ipv4(host: str) -> str | None:
    """Browsers still open "127.1" and "0x7f.1" as 127.0.0.1; read them the same way, so a stored
    link can never point at the user's own machine."""
    try:
        return str(ipaddress.IPv4Address(socket.inet_aton(host)))
    except OSError:
        return None


def _check_shape(url: httpx2.URL) -> int:
    """The port to use, after refusing anything but plain http and https on ports 80 and 443."""
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise UrlNotAllowedError(reason="only plain http and https links")
    port = url.port or (443 if url.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise UrlNotAllowedError(reason="only ports 80 and 443")
    return port


async def _pinned_request(
    client: httpx2.AsyncClient,
    url: httpx2.URL,
    resolver: Resolver,
    method: str,
    json_body: Any,
    if_none_match: str | None = None,
    accept: str | None = None,
) -> httpx2.Request:
    port = _check_shape(url)
    addresses = await resolver(url.host, port)
    nat64 = await anyio.to_thread.run_sync(local_nat64)
    if _is_ip(url.host) and addresses != [str(ipaddress.ip_address(url.host))]:
        # An IP written in the link must resolve to itself: an unknown NAT64 prefix could hide it.
        raise UrlNotAllowedError(reason="not a public address")
    if not addresses or not all(is_public(a, nat64) for a in addresses):
        raise UrlNotAllowedError(reason="not a public address")
    host_header = url.host if url.port is None else f"{url.host}:{url.port}"
    return client.build_request(
        method,
        url.copy_with(host=addresses[0]),
        json=json_body,
        headers={"Host": host_header}
        | ({"If-None-Match": if_none_match} if if_none_match else {})
        | ({"Accept": accept} if accept else {}),
        extensions={"sni_hostname": url.host},
    )


async def _read_capped(response: httpx2.Response, max_bytes: int) -> bytes:
    declared = response.headers.get("content-length")
    if declared and declared.isascii() and declared.isdigit() and int(declared) > max_bytes:
        raise PayloadTooLargeError(limit=max_bytes)
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > max_bytes:
            raise PayloadTooLargeError(limit=max_bytes)
    return bytes(body)
