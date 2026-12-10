"""A vendor's trust level from facts CareerOS already has, each with its reason, and the domain
age from public RDAP. Rules only; a warning, never a block."""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx2
import pytest

from careeros_api.trust import rdap
from careeros_api.trust.repo import main_domain
from careeros_api.trust.vendor import Facts, judge

TODAY = date(2026, 12, 9)
PUBLIC_IP = "93.184.216.34"
NOTHING = Facts(rtrs=0, submissions=0, replies=0, scam_posts=0, flagged_mails=0, domain=None)


def facts(**changes: Any) -> Facts:
    return replace(NOTHING, **changes)


def test_co_trust_01_a_domain_under_a_year_old_is_a_warning() -> None:
    trust = judge(facts(domain="apex.example"), TODAY - timedelta(days=21), TODAY)
    assert trust.level == "risky"
    assert [(r.code, r.sign, r.text) for r in trust.reasons] == [
        ("young_domain", "warning", "domain 3 weeks old")
    ]


def test_co_trust_01_an_old_domain_is_a_good_sign_but_not_history() -> None:
    trust = judge(facts(domain="apex.example"), date(2019, 3, 1), TODAY)
    assert trust.level == "unknown"
    assert [(r.code, r.sign, r.text) for r in trust.reasons] == [
        ("old_domain", "good", "domain 7 years old")
    ]


def test_co_trust_01_unknown_domain_age_is_unknown_never_bad() -> None:
    no_domain = judge(NOTHING, None, TODAY)
    lookup_failed = judge(facts(domain="apex.example"), None, TODAY)
    for trust in (no_domain, lookup_failed):
        assert trust.level == "unknown"
        assert [(r.code, r.sign, r.text) for r in trust.reasons] == [
            ("domain_age_unknown", "fact", "domain age unknown")
        ]
    assert no_domain.summary == "Trust: unknown — domain age unknown"


def test_co_trust_03_scam_shield_hits_make_the_vendor_risky() -> None:
    trust = judge(facts(scam_posts=2), None, TODAY)
    assert trust.level == "risky"
    assert ("scam_signs", "warning", "2 scam-shield warnings") in [
        (r.code, r.sign, r.text) for r in trust.reasons
    ]


def test_co_trust_01_mail_with_a_sender_warning_makes_the_vendor_risky() -> None:
    trust = judge(facts(flagged_mails=1), None, TODAY)
    assert trust.level == "risky"
    assert ("sender_warnings", "warning", "1 mail with a sender warning") in [
        (r.code, r.sign, r.text) for r in trust.reasons
    ]


def test_co_trust_01_your_own_history_makes_the_vendor_known() -> None:
    trust = judge(facts(rtrs=2, submissions=3, replies=1), None, TODAY)
    assert trust.level == "known"
    assert [(r.code, r.sign, r.text) for r in trust.reasons] == [
        ("rtrs", "good", "you gave them 2 RTRs"),
        ("answers", "good", "answered 1 of 3 submissions"),
        ("domain_age_unknown", "fact", "domain age unknown"),
    ]


def test_co_trust_01_no_answers_yet_is_a_fact_not_a_warning() -> None:
    trust = judge(facts(rtrs=1, submissions=1, replies=0), None, TODAY)
    assert trust.level == "known"
    assert ("answers", "fact", "answered 0 of 1 submission") in [
        (r.code, r.sign, r.text) for r in trust.reasons
    ]


def test_co_trust_01_the_label_puts_warnings_first_and_warnings_win_over_history() -> None:
    trust = judge(
        facts(rtrs=1, scam_posts=2, domain="apex.example"), TODAY - timedelta(days=21), TODAY
    )
    assert trust.level == "risky"
    assert trust.summary == (
        "Trust: risky — domain 3 weeks old; 2 scam-shield warnings; you gave them 1 RTR"
    )


@pytest.mark.parametrize(
    ("days", "words"),
    [(1, "1 day"), (13, "13 days"), (59, "8 weeks"), (120, "4 months"), (729, "24 months")],
)
def test_co_trust_01_domain_age_in_plain_words(days: int, words: str) -> None:
    trust = judge(facts(domain="apex.example"), TODAY - timedelta(days=days), TODAY)
    assert trust.reasons[0].text == f"domain {words} old"


def test_co_trust_01_the_vendor_domain_is_the_one_with_most_mail_and_ties_never_flip() -> None:
    assert main_domain({"apex.example": 1, "apex-co.example": 3}) == "apex-co.example"
    # A tie gives the same answer whatever order the database returned the rows in.
    assert main_domain({"apex.example": 2, "apex-co.example": 2}) == "apex-co.example"
    assert main_domain({"apex-co.example": 2, "apex.example": 2}) == "apex-co.example"
    assert main_domain({}) is None


# RDAP: the public registration record of a domain (the modern WHOIS).

BOOTSTRAP = {
    "services": [
        [["example", "test"], ["http://rdap.registry.example/", "https://rdap.registry.example/"]]
    ]
}


def rdap_reply(registered: str = "2026-11-18T10:00:00Z") -> dict[str, object]:
    return {
        "ldhName": "apexstaffing.example",
        "events": [
            {"eventAction": "last changed", "eventDate": "2026-12-01T00:00:00Z"},
            {"eventAction": "registration", "eventDate": registered},
        ],
    }


@dataclass
class FakeRdap:
    """Answers the bootstrap file and one domain; records every request in full."""

    domain_reply: httpx2.Response
    sent: list[httpx2.Request] = field(default_factory=list)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.sent.append(request)
        if request.headers["host"] == "data.iana.org":
            return httpx2.Response(200, json=BOOTSTRAP)
        return self.domain_reply

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle))


async def public_dns(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


def rdap_json(body: object) -> httpx2.Response:
    return httpx2.Response(
        200, content=json.dumps(body).encode(), headers={"content-type": "application/rdap+json"}
    )


@pytest.fixture(autouse=True)
def fresh_cache() -> Iterator[None]:
    rdap.forget()
    yield
    rdap.forget()


@pytest.mark.anyio
async def test_co_trust_01_rdap_gives_the_registration_date() -> None:
    web = FakeRdap(rdap_json(rdap_reply()))
    found = await rdap.registered_on(
        "apexstaffing.example", client=web.client(), resolver=public_dns
    )
    assert found == date(2026, 11, 18)


@pytest.mark.anyio
async def test_co_trust_01_rdap_requests_carry_only_the_domain() -> None:
    web = FakeRdap(rdap_json(rdap_reply()))
    await rdap.registered_on("apexstaffing.example", client=web.client(), resolver=public_dns)
    asked = [(r.method, r.headers["host"], r.url.path, r.url.query, r.content) for r in web.sent]
    assert asked == [
        ("GET", "data.iana.org", "/rdap/dns.json", b"", b""),
        ("GET", "rdap.registry.example", "/domain/apexstaffing.example", b"", b""),
    ]
    for request in web.sent:  # no cookie, no sign-in, nothing about the person
        assert set(request.headers) <= {
            "host",
            "accept",
            "accept-encoding",
            "connection",
            "user-agent",
        }


@pytest.mark.anyio
@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(404, json={"errorCode": 404}),
        httpx2.Response(500, text="down"),
        rdap_json({"events": [{"eventAction": "registration", "eventDate": "not a date"}]}),
        rdap_json({"events": "nope"}),
        rdap_json({"ldhName": "apexstaffing.example"}),
        httpx2.Response(200, content=b"{", headers={"content-type": "application/rdap+json"}),
        httpx2.Response(200, content=b"<html/>", headers={"content-type": "image/png"}),
    ],
)
async def test_co_trust_01_any_rdap_failure_is_unknown(reply: httpx2.Response) -> None:
    web = FakeRdap(reply)
    found = await rdap.registered_on(
        "apexstaffing.example", client=web.client(), resolver=public_dns
    )
    assert found is None


@pytest.mark.anyio
async def test_co_trust_01_a_network_failure_is_unknown() -> None:
    def broken(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route", request=request)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(broken))
    assert await rdap.registered_on("apex.example", client=client, resolver=public_dns) is None


@pytest.mark.anyio
async def test_co_trust_01_a_domain_is_looked_up_once_and_kept() -> None:
    web = FakeRdap(rdap_json(rdap_reply()))
    for _ in range(3):
        await rdap.registered_on("apexstaffing.example", client=web.client(), resolver=public_dns)
    assert len(web.sent) == 2  # the bootstrap file and the domain, once each


@pytest.mark.anyio
async def test_co_trust_01_a_failed_lookup_is_tried_again_the_next_day() -> None:
    web = FakeRdap(httpx2.Response(500, text="down"))
    now = datetime(2026, 12, 9, 9, tzinfo=UTC)
    for at in (now, now + timedelta(hours=2), now + timedelta(days=1, hours=1)):
        await rdap.registered_on(
            "apexstaffing.example", client=web.client(), resolver=public_dns, now=at
        )
    domain_asks = [r for r in web.sent if r.url.path.startswith("/domain/")]
    assert len(domain_asks) == 2


@pytest.mark.anyio
@pytest.mark.parametrize(
    "domain", ["", "localhost", "a b.example", "x.example/../admin", "x.example?q=1", "-a.example"]
)
async def test_co_trust_01_an_odd_domain_is_never_sent(domain: str) -> None:
    web = FakeRdap(rdap_json(rdap_reply()))
    assert await rdap.registered_on(domain, client=web.client(), resolver=public_dns) is None
    assert web.sent == []


@pytest.mark.anyio
async def test_co_trust_01_a_top_level_domain_without_rdap_is_unknown() -> None:
    web = FakeRdap(rdap_json(rdap_reply()))
    assert await rdap.registered_on("apex.nordap", client=web.client(), resolver=public_dns) is None
    assert len(web.sent) == 1  # only the bootstrap file
