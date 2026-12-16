"""safe_fetch refuses every way of reaching our own network, and pins the address it checked."""

import ipaddress
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import anyio
import httpx2
import pytest

from careeros_api.platform.errors import (
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
    UpstreamTimeoutError,
    UrlNotAllowedError,
)
from careeros_api.platform.net.fetch import (
    OffSiteRedirectError,
    _read_capped,
    is_public,
    make_client,
    nat64_prefixes,
    resolve,
    safe_fetch,
    site_link,
)

pytestmark = pytest.mark.anyio

PUBLIC_IP = "93.184.216.34"


@dataclass
class FakeDns:
    answers: dict[str, list[str]]
    asked: list[str] = field(default_factory=list)

    async def __call__(self, host: str, port: int) -> list[str]:
        self.asked.append(host)
        return self.answers[host]


@dataclass
class FakeWeb:
    """Answers by path; records the host each request was sent to and its Host header."""

    pages: dict[str, httpx2.Response]
    seen: list[tuple[str, str]] = field(default_factory=list)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append((request.url.host, request.headers["host"]))
        return self.pages[request.url.path]

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle))


def page(body: str = "<p>job</p>", content_type: str = "text/html") -> httpx2.Response:
    return httpx2.Response(200, text=body, headers={"content-type": content_type})


def redirect(to: str) -> httpx2.Response:
    return httpx2.Response(302, headers={"location": to})


async def test_fetches_a_public_page_through_the_checked_address() -> None:
    web = FakeWeb({"/jobs": page()})
    fetched = await safe_fetch(
        web.client(),
        "https://boards.example.com/jobs",
        resolver=FakeDns({"boards.example.com": [PUBLIC_IP]}),
    )
    assert fetched.body == b"<p>job</p>"
    assert web.seen == [(PUBLIC_IP, "boards.example.com")]


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://[::ffff:169.254.169.254]/",
        "http://[::1]/",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://10.0.0.5/",
        "http://100.64.0.1/",
    ],
)
async def test_internal_addresses_are_refused(url: str) -> None:
    web = FakeWeb({})
    with pytest.raises(UrlNotAllowedError):
        await safe_fetch(web.client(), url, resolver=resolve)
    assert web.seen == []


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "http://user:pw@example.com/",
        "http://example.com:8080/",
    ],
)
async def test_odd_schemes_ports_and_passwords_are_refused(url: str) -> None:
    with pytest.raises(UrlNotAllowedError):
        await safe_fetch(FakeWeb({}).client(), url, resolver=FakeDns({"example.com": [PUBLIC_IP]}))


async def test_a_name_that_points_inside_is_refused() -> None:
    dns = FakeDns({"sneaky.example.com": [PUBLIC_IP, "192.168.1.10"]})
    with pytest.raises(UrlNotAllowedError):
        await safe_fetch(FakeWeb({}).client(), "https://sneaky.example.com/", resolver=dns)


async def test_security_an_ip_in_the_link_must_resolve_to_itself() -> None:
    """An unknown NAT64 prefix (not learned from ipv4only.arpa) must not make 10.0.0.5 public."""
    web = FakeWeb({})
    dns = FakeDns({"10.0.0.5": ["2607:7700:0:27:0:2:a00:5"], PUBLIC_IP: ["64:ff9b::808:808"]})
    for url in ("http://10.0.0.5/", f"http://{PUBLIC_IP}/"):
        with pytest.raises(UrlNotAllowedError):
            await safe_fetch(web.client(), url, resolver=dns)
    assert web.seen == []


async def test_a_redirect_to_an_internal_address_is_refused() -> None:
    web = FakeWeb({"/go": redirect("http://127.0.0.1/admin")})
    dns = FakeDns({"jobs.example.com": [PUBLIC_IP], "127.0.0.1": ["127.0.0.1"]})
    with pytest.raises(UrlNotAllowedError):
        await safe_fetch(web.client(), "https://jobs.example.com/go", resolver=dns)
    assert len(web.seen) == 1


async def test_a_same_host_fetch_refuses_a_redirect_to_another_site_before_sending() -> None:
    web = FakeWeb({"/jobs/1": redirect("https://boards.example.net/acme/1"), "/a": redirect("/b")})
    web.pages["/b"] = page()
    dns = FakeDns({"jobs.example.com": [PUBLIC_IP], "boards.example.net": [PUBLIC_IP]})
    with pytest.raises(OffSiteRedirectError):
        await safe_fetch(
            web.client(), "https://jobs.example.com/jobs/1", resolver=dns, same_host=True
        )
    assert len(web.seen) == 1
    # the same site may move a page
    got = await safe_fetch(web.client(), "https://jobs.example.com/a", resolver=dns, same_host=True)
    assert got.body == b"<p>job</p>"


async def test_each_hop_is_resolved_once_and_never_again() -> None:
    """A DNS answer that changes after the check cannot be used: we connect to the checked IP."""
    web = FakeWeb({"/a": redirect("/b"), "/b": page()})
    dns = FakeDns({"jobs.example.com": [PUBLIC_IP]})
    await safe_fetch(web.client(), "https://jobs.example.com/a", resolver=dns)
    assert dns.asked == ["jobs.example.com", "jobs.example.com"]
    assert {host for host, _ in web.seen} == {PUBLIC_IP}


async def test_more_than_three_redirects_are_refused() -> None:
    web = FakeWeb({"/a": redirect("/a")})
    with pytest.raises(UrlNotAllowedError):
        await safe_fetch(
            web.client(),
            "https://jobs.example.com/a",
            resolver=FakeDns({"jobs.example.com": [PUBLIC_IP]}),
        )
    assert len(web.seen) == 4


async def test_large_bodies_and_unreadable_types_are_refused() -> None:
    dns = FakeDns({"jobs.example.com": [PUBLIC_IP]})
    big = FakeWeb({"/": page("x" * 101)})
    with pytest.raises(PayloadTooLargeError):
        await safe_fetch(big.client(), "https://jobs.example.com/", max_bytes=100, resolver=dns)
    binary = FakeWeb({"/": page("MZ", content_type="application/octet-stream")})
    with pytest.raises(UnsupportedMediaTypeError):
        await safe_fetch(binary.client(), "https://jobs.example.com/", resolver=dns)


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("8.8.8.8", True),
        ("2606:4700::1111", True),
        ("224.0.0.1", False),
        ("fe80::1%en0", False),
        ("fc00::1", False),
        ("64:ff9b::0a00:0005", False),  # NAT64 wrapping 10.0.0.5
        ("64:ff9b::6440:1", False),  # NAT64 wrapping 100.64.0.1
        ("64:ff9b::808:808", True),  # NAT64 wrapping 8.8.8.8
    ],
)
def test_is_public(address: str, public: bool) -> None:
    assert is_public(address) is public


# A network's own NAT64 prefix, as ipv4only.arpa (RFC 7050) shows it on a NAT64 Wi-Fi.
OWN_NAT64 = frozenset({ipaddress.IPv6Network("2607:7700:0:27:0:2::/96")})


def test_the_networks_own_nat64_prefix_is_learned_from_ipv4only_arpa() -> None:
    answers = ["2607:7700:0:27:0:2:c000:aa", "2607:7700:0:27:0:2:c000:ab", "2001:db8::1"]
    assert nat64_prefixes(answers) == OWN_NAT64
    assert nat64_prefixes([]) == frozenset()
    # A private or link-local "prefix" is never learned: it would make fd00::808:808 public.
    assert nat64_prefixes(["fd00::c000:aa", "fe80::c000:ab", "64:ff9b:1::c000:aa"]) == frozenset()


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("2607:7700:0:27:0:2:a00:5", False),  # 10.0.0.5 wrapped by the network's own NAT64
        ("2607:7700:0:27:0:2:6440:1", False),  # 100.64.0.1
        ("2607:7700:0:27:0:2:808:808", True),  # 8.8.8.8
        ("2606:4700::1111", True),  # normal IPv6 is judged as before
    ],
)
def test_security_an_address_under_the_networks_nat64_is_judged_by_the_ipv4_inside(
    address: str, public: bool
) -> None:
    assert is_public(address, OWN_NAT64) is public


@pytest.mark.parametrize("kind", ["application/gzip", "application/x-gzip"])
async def test_a_gzipped_file_is_readable(kind: str) -> None:
    packed = httpx2.Response(200, content=b"\x1f\x8b...", headers={"content-type": kind})
    fetched = await safe_fetch(
        FakeWeb({"/sitemap.xml.gz": packed}).client(),
        "https://jobs.example.com/sitemap.xml.gz",
        resolver=FakeDns({"jobs.example.com": [PUBLIC_IP]}),
    )
    assert fetched.body == b"\x1f\x8b..."


@pytest.mark.parametrize(
    "kind",
    [
        "application/vnd.oracle.adf.resourcecollection+json",
        "application/vnd.oracle.adf.resourceitem+json",
    ],
)
async def test_oracle_recruiting_json_is_readable(kind: str) -> None:
    # Seen 10 Dec: Oracle Recruiting Cloud's public job list answers with its own JSON types.
    answer = httpx2.Response(200, content=b'{"items": []}', headers={"content-type": kind})
    fetched = await safe_fetch(
        FakeWeb({"/hcmRestApi/resources/latest/x": answer}).client(),
        "https://jobs.example.com/hcmRestApi/resources/latest/x",
        resolver=FakeDns({"jobs.example.com": [PUBLIC_IP]}),
    )
    assert fetched.body == b'{"items": []}'


async def test_error_answers_come_back_with_their_status_and_retry_after() -> None:
    busy = httpx2.Response(429, text="<h1>slow down</h1>", headers={"retry-after": "120"})
    fetched = await safe_fetch(
        FakeWeb({"/": busy}).client(),
        "https://jobs.example.com/",
        resolver=FakeDns({"jobs.example.com": [PUBLIC_IP]}),
    )
    assert (fetched.status, fetched.body, fetched.retry_after) == (429, b"", "120")


@pytest.mark.parametrize(
    ("headers", "challenged"),
    [({"cf-mitigated": "challenge"}, True), ({"cf-mitigated": "Challenge"}, True), ({}, False)],
)
async def test_h3_a_browser_check_answer_is_marked_as_one(
    headers: dict[str, str], challenged: bool
) -> None:
    check = httpx2.Response(403, text="<title>Just a moment...</title>", headers=headers)
    fetched = await safe_fetch(
        FakeWeb({"/": check}).client(),
        "https://jobs.example.com/",
        resolver=FakeDns({"jobs.example.com": [PUBLIC_IP]}),
    )
    assert (fetched.status, fetched.challenged) == (403, challenged)


async def test_a_slow_drip_of_bytes_is_cut_off_by_the_total_limit() -> None:
    async def drip() -> AsyncIterator[bytes]:
        for _ in range(20):
            await anyio.sleep(0.1)
            yield b"x"

    web = FakeWeb(
        {"/": httpx2.Response(200, content=drip(), headers={"content-type": "text/html"})}
    )
    with pytest.raises(UpstreamTimeoutError):
        await safe_fetch(
            web.client(),
            "https://jobs.example.com/",
            resolver=FakeDns({"jobs.example.com": [PUBLIC_IP]}),
            total_seconds=0.5,
        )


async def test_a_post_sends_its_json_to_the_checked_address() -> None:
    sent: list[tuple[str, str, str, bytes]] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append((request.method, request.url.host, request.headers["host"], request.content))
        return httpx2.Response(200, json={"jobPostings": []})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    fetched = await safe_fetch(
        client,
        "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs",
        method="POST",
        json_body={"limit": 20, "offset": 0},
        resolver=FakeDns({"acme.wd5.myworkdayjobs.com": [PUBLIC_IP]}),
    )
    assert fetched.body == b'{"jobPostings":[]}'
    assert sent == [("POST", PUBLIC_IP, "acme.wd5.myworkdayjobs.com", b'{"limit":20,"offset":0}')]


async def test_a_post_is_never_redirected() -> None:
    """A redirect would carry the body to a place we did not choose, so it is refused."""
    web = FakeWeb(
        {"/jobs": httpx2.Response(307, headers={"location": "https://jobs.example.com/b"})}
    )
    with pytest.raises(UrlNotAllowedError):
        await safe_fetch(
            web.client(),
            "https://jobs.example.com/jobs",
            method="POST",
            json_body={},
            resolver=FakeDns({"jobs.example.com": [PUBLIC_IP]}),
        )
    assert len(web.seen) == 1


async def test_a_post_to_an_inside_address_is_refused_before_sending() -> None:
    web = FakeWeb({})
    with pytest.raises(UrlNotAllowedError):
        await safe_fetch(
            web.client(), "http://10.0.0.5/jobs", method="POST", json_body={}, resolver=resolve
        )
    assert web.seen == []


async def test_only_get_and_post_are_allowed() -> None:
    with pytest.raises(UrlNotAllowedError):
        await safe_fetch(
            FakeWeb({}).client(),
            "https://jobs.example.com/",
            method="DELETE",
            resolver=FakeDns({"jobs.example.com": [PUBLIC_IP]}),
        )


@pytest.mark.skipif(not os.environ.get("CAREEROS_LIVE_TESTS"), reason="uses the network; opt in")
async def test_live_greenhouse_answers_through_the_pinned_address() -> None:
    """Proves the pinned-IP + TLS name path against a real site. Run with CAREEROS_LIVE_TESTS=1."""
    async with make_client() as client:
        fetched = await safe_fetch(
            client, "https://boards-api.greenhouse.io/v1/boards/greenhouse/jobs"
        )
    assert fetched.status == 200


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com\\.linkedin.com/in/x",  # a browser reads "\" as "/": host evil.com
        "https://evil.com%2elinkedin.com/in/x",
        "https://linkedin.com@evil.com/in/x",
        "https://evil.com\\@www.linkedin.com/in/x",
    ],
)
def test_security_site_links_refuse_hosts_a_browser_reads_differently(url: str) -> None:
    with pytest.raises(UrlNotAllowedError) as refused:
        site_link(url, "linkedin_url", "linkedin.com")
    assert refused.value.details["field"] == "linkedin_url"


def test_site_links_come_back_as_the_browser_will_read_them() -> None:
    assert (
        site_link("https://WWW.LinkedIn.com/in/ravi", "linkedin_url", "linkedin.com")
        == "https://www.linkedin.com/in/ravi"
    )
    assert site_link("https://bücher.example/x", "website_url") == "https://xn--bcher-kva.example/x"


@pytest.mark.anyio
@pytest.mark.parametrize("declared", [b"\xb2", b"\xb3", b"\xb9"])
async def test_a_non_ascii_digit_content_length_is_not_a_number(declared: bytes) -> None:
    """The byte 0xB2 arrives as "²": str.isdigit() says yes, int() fails; a read must go on."""
    headers = [(b"Content-Length", declared)]
    response = httpx2.Response(200, headers=headers, stream=_Stream(b"ok"))
    assert await _read_capped(response, 100) == b"ok"


class _Stream(httpx2.AsyncByteStream):
    def __init__(self, body: bytes) -> None:
        self.body = body

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.body
